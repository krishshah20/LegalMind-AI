"""Search, fuse, rerank, then widen each match to its full section."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from legalmind.config import RetrievalMode, Settings
from legalmind.db import Db
from legalmind.metrics import RETRIEVAL_SECONDS
from legalmind.retrieval.fusion import reciprocal_rank_fusion, weighted_fusion
from legalmind.retrieval.models import Passage, Reranker, Retriever, ScoredChunk, SearchScope

logger = logging.getLogger(__name__)


@dataclass
class Diagnostics:
    mode: str
    seconds: dict[str, float] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)  # stages that failed and were left out

    @contextmanager
    def timed(self, stage: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            elapsed = time.perf_counter() - started
            self.seconds[stage] = round(elapsed, 4)
            RETRIEVAL_SECONDS.labels(stage).observe(elapsed)


@dataclass(frozen=True)
class RetrievalResult:
    passages: list[Passage]
    chunks: list[ScoredChunk]
    diagnostics: Diagnostics


class RetrievalPipeline:
    def __init__(
        self, db: Db, dense: Retriever, bm25: Retriever, reranker: Reranker, settings: Settings
    ):
        self._db = db
        self._dense = dense
        self._bm25 = bm25
        self._reranker = reranker
        self._settings = settings

    def retrieve(
        self,
        query: str,
        scope: SearchScope,
        top_k: int | None = None,
        mode: RetrievalMode | None = None,
    ) -> RetrievalResult:
        mode = mode or self._settings.retrieval_mode
        top_k = top_k or self._settings.top_k
        diagnostics = Diagnostics(mode)
        if not scope.document_ids or not query.strip():
            return RetrievalResult([], [], diagnostics)

        chunks = self._search(query, scope, mode, diagnostics)
        if mode == "hybrid_rrf_rerank" and chunks:
            chunks = self._rerank(query, chunks[: self._settings.candidate_count], diagnostics)
        with diagnostics.timed("expand"):
            passages = self._expand(chunks, scope, top_k)
        return RetrievalResult(passages, chunks, diagnostics)

    def _search(
        self, query: str, scope: SearchScope, mode: RetrievalMode, diagnostics: Diagnostics
    ) -> list[ScoredChunk]:
        wanted = {"dense": [self._dense], "bm25": [self._bm25]}.get(mode, [self._dense, self._bm25])
        rankings: dict[str, list[ScoredChunk]] = {}
        failure: Exception | None = None
        for retriever in wanted:
            try:
                with diagnostics.timed(retriever.name):
                    rankings[retriever.name] = retriever.retrieve(
                        query, scope, self._settings.candidate_count
                    )
            except Exception as error:
                # The other retriever can still answer, and the caller is told.
                logger.warning("Retriever failed", extra={"stage": retriever.name}, exc_info=True)
                diagnostics.skipped.append(retriever.name)
                failure = error
        if not rankings and failure:
            raise failure
        if len(wanted) == 1 or len(rankings) == 1:
            return next(iter(rankings.values()))
        if mode == "hybrid_weighted":
            weight = self._settings.dense_weight
            return weighted_fusion([rankings["dense"], rankings["bm25"]], [weight, 1 - weight])
        return reciprocal_rank_fusion(list(rankings.values()), self._settings.rrf_k)

    def _rerank(
        self, query: str, chunks: list[ScoredChunk], diagnostics: Diagnostics
    ) -> list[ScoredChunk]:
        try:
            with diagnostics.timed("rerank"):
                scores = self._reranker.score(query, [chunk.text for chunk in chunks])
        except Exception:
            logger.warning("Reranker failed, keeping the fused order", exc_info=True)
            diagnostics.skipped.append("rerank")
            return chunks
        ranked = [
            replace(chunk, score=score, stages={**chunk.stages, "rerank": score})
            for chunk, score in zip(chunks, scores, strict=True)
        ]
        return sorted(ranked, key=lambda chunk: -chunk.score)

    def _expand(self, chunks: list[ScoredChunk], scope: SearchScope, top_k: int) -> list[Passage]:
        best: dict[str, ScoredChunk] = {}
        for chunk in chunks:
            best.setdefault(chunk.parent_id, chunk)
            if len(best) == top_k:
                break
        rows = self._db.parents.find({"_id": {"$in": list(best)}, "user_id": scope.user_id})
        parents = {row["_id"]: row for row in rows}
        return [
            Passage(
                parent_id=key,
                document_id=chunk.document_id,
                filename=chunk.filename,
                page_start=parents[key]["page_start"],
                page_end=parents[key]["page_end"],
                text=parents[key]["text"],
                matched=chunk.text,
                score=chunk.score,
            )
            for key, chunk in best.items()
            if key in parents
        ]
