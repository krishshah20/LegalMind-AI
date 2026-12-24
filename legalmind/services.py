"""Builds every service once and connects them. Tests pass their own parts."""

import logging
import threading
import time
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from pymongo.errors import PyMongoError

from legalmind.accounts import Accounts
from legalmind.agent.graph import LegalAgent
from legalmind.agent.tools import Toolbox
from legalmind.chat import Chat
from legalmind.config import Settings
from legalmind.db import Db, connect, ensure_indexes, ensure_search_indexes
from legalmind.errors import AppError
from legalmind.ingestion.extract import Ocr
from legalmind.ingestion.ocr import OcrEngine
from legalmind.law.book import LawBook
from legalmind.lawyers.assistant import LawyerAssistant
from legalmind.lawyers.directory import Directory
from legalmind.library import Library
from legalmind.llm import build_gateway
from legalmind.mail import Mailer
from legalmind.retrieval.local_models import CrossEncoderReranker, FastEmbedder
from legalmind.retrieval.models import Embedder, Reranker
from legalmind.retrieval.pipeline import RetrievalPipeline
from legalmind.retrieval.retrievers import build_retrievers
from legalmind.speech import Speech
from legalmind.vision import Vision
from legalmind.websearch import WebSearch

logger = logging.getLogger(__name__)

READINESS_CACHE_SECONDS = 30


class Services:
    def __init__(
        self,
        settings: Settings,
        *,
        db: Db | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        ocr: Ocr | None = None,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ):
        self.settings = settings
        self.db = db if db is not None else connect(settings)
        self.llm = build_gateway(settings)
        self.speech = Speech(settings)
        self.lawyers = Directory(self.db, settings.show_lawyer_fees_and_ratings)
        self.lawyer_assistant = LawyerAssistant(self.lawyers, self.llm)
        embedder = embedder or FastEmbedder(settings.embedding_model, settings.model_dir)
        self.accounts = Accounts(self.db, settings)
        self.mailer = Mailer(settings)
        self.vision = vision = Vision(settings)
        self.library = Library(
            self.db,
            embedder,
            ocr or OcrEngine(),
            settings,
            vision.describe if vision.available else None,
        )
        reranker = reranker or CrossEncoderReranker(settings.reranker_model, settings.model_dir)
        self.retrieval = RetrievalPipeline(
            self.db,
            *build_retrievers(self.db, embedder, settings),
            reranker,
            settings,
        )
        self.web = WebSearch(settings, reranker)
        self._toolbox = Toolbox(
            self.library, self.retrieval, self.llm, self.web, LawBook(embedder), settings
        )
        self._checkpointer = checkpointer
        self._prepared = False
        self._lock = threading.Lock()
        self._readiness: tuple[float, dict[str, Any]] | None = None
        self.agent: LegalAgent
        self.chat: Chat

    def prepare(self) -> None:
        """Create indexes on first use. Retried by the next request if the database was down."""
        if self._prepared:
            return
        with self._lock:
            if self._prepared:
                return
            ensure_indexes(self.db)
            if self.settings.search_backend == "atlas":
                try:
                    created = ensure_search_indexes(self.db, self.settings)
                    if created:
                        logger.info("Creating search indexes", extra={"indexes": created})
                except PyMongoError:
                    # Not every user may create indexes, and accounts still work without them.
                    logger.exception(
                        "Search indexes could not be created. Without Atlas, set SEARCH_BACKEND=local."
                    )
            if self._checkpointer is None:
                from langgraph.checkpoint.mongodb import MongoDBSaver

                self._checkpointer = MongoDBSaver(self.db.client, self.settings.database_name)
            self.agent = LegalAgent(
                self.library, self._toolbox, self.llm, self._checkpointer, self.settings
            )
            self.chat = Chat(self.db, self.agent, self.llm, self.settings)
            self._prepared = True

    def readiness(self) -> dict[str, Any]:
        """Checks the database and models. Cached, so checks do not use up quota."""
        if self._readiness and time.monotonic() - self._readiness[0] < READINESS_CACHE_SECONDS:
            return self._readiness[1]
        result: dict[str, Any] = {"database": False, "models": {}}
        try:
            self.db.client.admin.command("ping")
            result["database"] = True
        except PyMongoError:
            logger.warning("Readiness: the database is not reachable")
        try:
            result["models"] = self.llm.availability()
        except AppError as error:
            logger.warning("Readiness: models", extra={"error": type(error).__name__})
        result["ready"] = result["database"] and any(result["models"].values())
        self._readiness = (time.monotonic(), result)
        return result
