"""Ways to merge ranked lists from different retrievers."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace

from legalmind.retrieval.models import ScoredChunk

Ranking = Sequence[ScoredChunk]


def reciprocal_rank_fusion(rankings: Sequence[Ranking], k: int = 60) -> list[ScoredChunk]:
    """Uses positions only, so scores on different scales need no calibration."""
    return _merge(
        rankings, [{c.chunk_id: 1 / (k + r) for r, c in enumerate(x, 1)} for x in rankings], "rrf"
    )


def weighted_fusion(rankings: Sequence[Ranking], weights: Sequence[float]) -> list[ScoredChunk]:
    """Scales each list to 0..1 and adds them by weight."""
    points = []
    for ranking, weight in zip(rankings, weights, strict=True):
        scores = [chunk.score for chunk in ranking]
        low, high = min(scores, default=0), max(scores, default=0)
        spread = high - low
        points.append(
            {c.chunk_id: weight * ((c.score - low) / spread if spread else 1.0) for c in ranking}
        )
    return _merge(rankings, points, "weighted")


def _merge(
    rankings: Sequence[Ranking], points: Sequence[dict[str, float]], stage: str
) -> list[ScoredChunk]:
    chunks: dict[str, ScoredChunk] = {}
    totals: dict[str, float] = defaultdict(float)
    for ranking, scores in zip(rankings, points, strict=True):
        for chunk in ranking:
            known = chunks.get(chunk.chunk_id)
            stages = {**(known.stages if known else {}), **chunk.stages}
            chunks[chunk.chunk_id] = replace(chunk, stages=stages)
            totals[chunk.chunk_id] += scores[chunk.chunk_id]
    merged = [
        replace(chunk, score=totals[key], stages={**chunk.stages, stage: totals[key]})
        for key, chunk in chunks.items()
    ]
    return sorted(merged, key=lambda chunk: -chunk.score)
