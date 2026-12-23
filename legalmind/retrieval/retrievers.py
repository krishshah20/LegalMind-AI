"""Dense and keyword retrievers, for MongoDB Atlas and for any other MongoDB."""

import logging
import re
import time
from collections.abc import Mapping
from typing import Any

import numpy as np
from pymongo.errors import PyMongoError
from rank_bm25 import BM25Plus

from legalmind.config import Settings
from legalmind.db import Db
from legalmind.retrieval.models import Embedder, Retriever, ScoredChunk, SearchScope

logger = logging.getLogger(__name__)

_FIELDS = ("parent_id", "document_id", "filename", "page_start", "page_end", "text")
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "does",
        "do",
        "how",
        "can",
    ]
)


def to_chunk(row: Mapping[str, Any], score: float, stage: str) -> ScoredChunk:
    return ScoredChunk(
        chunk_id=row["_id"],
        score=score,
        stages={stage: score},
        **{name: row[name] for name in _FIELDS},
    )


def tokenize(text: str) -> list[str]:
    """Keeps clause numbers such as 12.3 whole, because lawyers search for them."""
    words = re.findall(r"\d+(?:\.\d+)+|\w+", text.lower())
    return [word for word in words if word not in STOPWORDS]


class AtlasDense:
    name = "dense"

    def __init__(self, db: Db, embedder: Embedder, index: str):
        self._db, self._embedder, self._index = db, embedder, index

    def retrieve(self, query: str, scope: SearchScope, k: int) -> list[ScoredChunk]:
        rows = self._db.chunks.aggregate(
            [
                {
                    "$vectorSearch": {
                        "index": self._index,
                        "path": "embedding",
                        "queryVector": self._embedder.embed([query])[0],
                        "numCandidates": min(max(k * 15, 100), 10_000),
                        "limit": k,
                        "filter": {
                            "user_id": scope.user_id,
                            "document_id": {"$in": list(scope.document_ids)},
                        },
                    }
                },
                {"$project": {"embedding": 0}},
                {"$addFields": {"score": {"$meta": "vectorSearchScore"}}},
            ]
        )
        return [to_chunk(row, row["score"], self.name) for row in rows]


class AtlasBM25:
    name = "bm25"

    def __init__(self, db: Db, index: str):
        self._db, self._index = db, index

    def retrieve(self, query: str, scope: SearchScope, k: int) -> list[ScoredChunk]:
        rows = self._db.chunks.aggregate(
            [
                {
                    "$search": {
                        "index": self._index,
                        "compound": {
                            "must": [{"text": {"query": query, "path": "text"}}],
                            "filter": [
                                {"equals": {"path": "user_id", "value": scope.user_id}},
                                {"in": {"path": "document_id", "value": list(scope.document_ids)}},
                            ],
                        },
                    }
                },
                {"$limit": k},
                {"$project": {"embedding": 0}},
                {"$addFields": {"score": {"$meta": "searchScore"}}},
            ]
        )
        return [to_chunk(row, row["score"], self.name) for row in rows]


def wait_for_atlas(
    db: Db, settings: Settings, user_id: str, document_id: str, *, timeout: float = 60
) -> bool:
    """Atlas indexes new chunks some seconds after they are stored. Wait until both show them all."""
    owned = {"user_id": user_id, "document_id": document_id}
    sample = db.chunks.find_one(owned)
    if sample is None:
        return True
    total = min(db.chunks.count_documents(owned), 10_000)  # the most a vector search returns
    vector = {
        "index": settings.vector_index_name,
        "path": "embedding",
        "queryVector": sample["embedding"],
        "exact": True,
        "limit": total,
        "filter": owned,
    }
    filters = [{"equals": {"path": path, "value": value}} for path, value in owned.items()]
    text = {"index": settings.text_index_name, "compound": {"filter": filters}}
    deadline = time.monotonic() + timeout
    while True:
        try:
            found = [
                len(list(db.chunks.aggregate([stage, {"$limit": total}, {"$project": {"_id": 1}}])))
                for stage in ({"$vectorSearch": vector}, {"$search": text})
            ]
            if min(found) >= total:
                return True
        except PyMongoError as error:  # the document is stored, so a failed check must not lose it
            logger.warning("Index check failed", extra={"error": type(error).__name__})
        if time.monotonic() >= deadline:
            logger.warning("Not searchable yet", extra={"document_id": document_id})
            return False
        time.sleep(1)


def _scoped_rows(db: Db, scope: SearchScope) -> list[dict[str, Any]]:
    return list(
        db.chunks.find({"user_id": scope.user_id, "document_id": {"$in": list(scope.document_ids)}})
    )


class LocalDense:
    """Exact cosine search in memory. Suits one person's library, not a large service."""

    name = "dense"

    def __init__(self, db: Db, embedder: Embedder):
        self._db, self._embedder = db, embedder

    def retrieve(self, query: str, scope: SearchScope, k: int) -> list[ScoredChunk]:
        rows = _scoped_rows(self._db, scope)
        if not rows:
            return []
        matrix = np.array([row["embedding"] for row in rows], dtype=np.float32)
        vector = np.array(self._embedder.embed([query])[0], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(vector)
        scores = matrix @ vector / np.maximum(norms, 1e-9)
        best = np.argsort(-scores, kind="stable")[:k]
        return [to_chunk(rows[i], float(scores[i]), self.name) for i in best]


class LocalBM25:
    name = "bm25"

    def __init__(self, db: Db):
        self._db = db

    def retrieve(self, query: str, scope: SearchScope, k: int) -> list[ScoredChunk]:
        rows = _scoped_rows(self._db, scope)
        words = tokenize(query)
        if not rows or not words:
            return []
        tokens = [tokenize(row["text"]) for row in rows]
        scores = BM25Plus(tokens).get_scores(words)
        # BM25Plus gives every chunk a base score, so chunks sharing no word are removed.
        wanted = set(words)
        matching = [i for i in range(len(rows)) if wanted.intersection(tokens[i])]
        best = sorted(matching, key=lambda i: -scores[i])[:k]
        return [to_chunk(rows[i], float(scores[i]), self.name) for i in best]


def build_retrievers(db: Db, embedder: Embedder, settings: Settings) -> tuple[Retriever, Retriever]:
    if settings.search_backend == "atlas":
        return (
            AtlasDense(db, embedder, settings.vector_index_name),
            AtlasBM25(db, settings.text_index_name),
        )
    return LocalDense(db, embedder), LocalBM25(db)
