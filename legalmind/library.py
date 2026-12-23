"""A user's documents: upload, processing, listing and deletion."""

import hashlib
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from pymongo.errors import DuplicateKeyError

from legalmind.config import Settings
from legalmind.db import Db, as_utc, now
from legalmind.errors import AppError, FileTooLargeError, NotFoundError
from legalmind.ingestion.chunking import build_chunks
from legalmind.ingestion.extract import Describe, Ocr, detect_type, extract
from legalmind.retrieval.models import Embedder, Passage, SearchScope
from legalmind.retrieval.retrievers import wait_for_atlas

logger = logging.getLogger(__name__)

# A document still processing after this long was interrupted, for example by a restart.
STALE_AFTER = timedelta(minutes=30)

Document = dict[str, Any]


def clean_filename(name: str) -> str:
    """A label for people. It is never used as a path."""
    name = PurePosixPath(name.replace("\\", "/")).name
    name = "".join(c for c in name if c.isprintable()).strip()
    return name[-150:] or "document"


class Library:
    def __init__(
        self,
        db: Db,
        embedder: Embedder,
        ocr: Ocr,
        settings: Settings,
        describe: Describe | None = None,
    ):
        self._db = db
        self._embedder = embedder
        self._ocr = ocr
        self._settings = settings
        self._describe = describe

    # Reading

    def list_all(self, user_id: str) -> list[Document]:
        rows = self._db.documents.find({"user_id": user_id}).sort("created_at", -1)
        return [self._with_stale_status(row) for row in rows]

    def get(self, user_id: str, document_id: str) -> Document:
        row = self._db.documents.find_one({"_id": document_id, "user_id": user_id})
        if row is None:
            raise NotFoundError("This document was not found.")
        return self._with_stale_status(row)

    def matching(
        self,
        user_id: str,
        document_ids: list[str],
        *,
        file_types: Sequence[str] = (),
        uploaded_after: datetime | None = None,
        uploaded_before: datetime | None = None,
    ) -> list[str]:
        """Narrow a choice of documents by type and upload time. Empty still means all."""
        dates = {
            name: as_utc(value)
            for name, value in (("$gte", uploaded_after), ("$lt", uploaded_before))
            if value
        }
        if not file_types and not dates:
            return document_ids
        query: dict[str, Any] = {"user_id": user_id, "status": "ready"}
        query["_id"] = {"$in": list(self.scope(user_id, document_ids).document_ids)}
        if file_types:
            query["file_type"] = {"$in": list(file_types)}
        if dates:
            query["created_at"] = dates
        found = [row["_id"] for row in self._db.documents.find(query, {"_id": 1})]
        if not found:  # an empty list would mean every document
            raise NotFoundError("None of your documents match these filters.")
        return found

    def scope(self, user_id: str, document_ids: list[str] | None = None) -> SearchScope:
        """Ready documents only. Asking for one the user does not own is an error."""
        query: dict[str, Any] = {"user_id": user_id, "status": "ready"}
        if document_ids:
            query["_id"] = {"$in": document_ids}
        found = [row["_id"] for row in self._db.documents.find(query, {"_id": 1})]
        if document_ids and set(document_ids) != set(found):
            raise NotFoundError("One of these documents was not found or is not ready yet.")
        return SearchScope(user_id, tuple(found))

    def sections(self, user_id: str, document_id: str) -> list[Passage]:
        """The whole document in reading order."""
        rows = self._db.parents.find({"user_id": user_id, "document_id": document_id})
        return [
            Passage(
                parent_id=row["_id"],
                document_id=document_id,
                filename=row["filename"],
                page_start=row["page_start"],
                page_end=row["page_end"],
                text=row["text"],
            )
            for row in sorted(rows, key=lambda row: row["order"])
        ]

    # Writing

    def add(self, user_id: str, filename: str, content: bytes) -> tuple[Document, bool]:
        """Record an upload. Returns the document and whether it still needs `process`."""
        limit = self._settings.max_upload_mb
        if len(content) > limit * 1024 * 1024:
            raise FileTooLargeError(f"This file is larger than the {limit} MB limit.")
        file_type = detect_type(content)
        content_hash = hashlib.sha256(content).hexdigest()

        existing = self._db.documents.find_one({"user_id": user_id, "content_hash": content_hash})
        if existing:
            if self._with_stale_status(existing)["status"] != "failed":
                return existing, False
            self.delete(user_id, existing["_id"])

        document: Document = {
            "_id": uuid.uuid4().hex,
            "user_id": user_id,
            "filename": self._free_name(user_id, clean_filename(filename)),
            "file_type": file_type,
            "content_hash": content_hash,
            "size": len(content),
            "status": "processing",
            "error": None,
            "warnings": [],
            "pages": 0,
            "chunks": 0,
            "created_at": now(),
        }
        try:
            self._db.documents.insert_one(document)
        except DuplicateKeyError:  # the same file was uploaded twice at the same moment
            row = self._db.documents.find_one({"user_id": user_id, "content_hash": content_hash})
            if row is None:
                raise
            return row, False
        path = self._path(user_id, document["_id"])
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        except OSError:
            self._db.documents.delete_one({"_id": document["_id"]})
            raise
        return document, True

    def process(self, user_id: str, document_id: str) -> None:
        """Extract, chunk, embed and store. A failure is recorded on the document."""
        document = self.get(user_id, document_id)
        try:
            content = self._path(user_id, document_id).read_bytes()
            extracted = extract(content, self._settings, self._ocr, self._describe)
            count = self._store(
                document,
                build_chunks(
                    extracted.pages,
                    self._settings.parent_size,
                    self._settings.child_size,
                    self._settings.child_overlap,
                ),
            )
            if self._settings.search_backend == "atlas":
                wait_for_atlas(self._db, self._settings, user_id, document_id)
            update = {
                "status": "ready",
                "pages": len(extracted.pages),
                "ocr_pages": sum(page.ocr for page in extracted.pages),
                "chunks": count,
                "warnings": extracted.warnings,
            }
            result = self._db.documents.update_one({"_id": document_id}, {"$set": update})
            if result.matched_count == 0:  # deleted while it was processing
                self._delete_chunks(user_id, document_id)
            logger.info("Document ready", extra={"document_id": document_id, "chunks": count})
        except Exception as error:
            known = isinstance(error, AppError)
            logger.warning(
                "Document failed", extra={"document_id": document_id}, exc_info=not known
            )
            reason = str(error) if known else "Processing failed. Please upload the file again."
            self._delete_chunks(user_id, document_id)
            self._db.documents.update_one(
                {"_id": document_id}, {"$set": {"status": "failed", "error": reason}}
            )

    def delete(self, user_id: str, document_id: str) -> None:
        self.get(user_id, document_id)
        # The record goes first, so a half-finished deletion is never searchable.
        self._db.documents.delete_one({"_id": document_id, "user_id": user_id})
        self._delete_chunks(user_id, document_id)
        self._path(user_id, document_id).unlink(missing_ok=True)

    # Internals

    def _store(self, document: Document, parents: list[Any]) -> int:
        shared = {
            "user_id": document["user_id"],
            "document_id": document["_id"],
            "filename": document["filename"],
        }
        parent_rows, chunk_rows = [], []
        for order, parent in enumerate(parents):
            parent_id = uuid.uuid4().hex
            pages = {"page_start": parent.page_start, "page_end": parent.page_end}
            parent_rows.append(
                {"_id": parent_id, "order": order, "text": parent.text, **pages, **shared}
            )
            for child in parent.children:
                chunk_rows.append(
                    {
                        "_id": uuid.uuid4().hex,
                        "parent_id": parent_id,
                        "text": child.text,
                        "page_start": child.page_start,
                        "page_end": child.page_end,
                        **shared,
                    }
                )
        vectors = self._embedder.embed([row["text"] for row in chunk_rows])
        for row, vector in zip(chunk_rows, vectors, strict=True):
            row["embedding"] = vector
        self._db.parents.insert_many(parent_rows)
        self._db.chunks.insert_many(chunk_rows)
        return len(chunk_rows)

    def _delete_chunks(self, user_id: str, document_id: str) -> None:
        owned = {"user_id": user_id, "document_id": document_id}
        self._db.chunks.delete_many(owned)
        self._db.parents.delete_many(owned)

    def _path(self, user_id: str, document_id: str) -> Path:
        return Path(self._settings.upload_dir) / user_id / document_id

    def _free_name(self, user_id: str, name: str) -> str:
        """Names stay unique per user, because people refer to documents by name."""
        rows = self._db.documents.find({"user_id": user_id}, {"filename": 1})
        taken = {row["filename"] for row in rows}
        path, number, candidate = PurePosixPath(name), 2, name
        while candidate in taken:
            candidate = f"{path.stem} ({number}){path.suffix}"
            number += 1
        return candidate

    @staticmethod
    def _with_stale_status(row: Document) -> Document:
        if row["status"] == "processing" and now() - as_utc(row["created_at"]) > STALE_AFTER:
            return {**row, "status": "failed", "error": "Processing was interrupted. Upload again."}
        return row
