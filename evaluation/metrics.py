"""Retrieval metrics. `hits` is a ranked list: for each result, the gold items it contains."""

import math
from collections.abc import Sequence

import numpy as np

Hits = Sequence[set[int]]


def precision(hits: Hits, k: int) -> float:
    return sum(bool(found) for found in hits[:k]) / k


def recall(hits: Hits, k: int, gold: int) -> float:
    return len(set().union(*hits[:k])) / gold


def reciprocal_rank(hits: Hits) -> float:
    return next((1 / rank for rank, found in enumerate(hits, 1) if found), 0.0)


def ndcg(hits: Hits, k: int, relevant: int) -> float:
    """`relevant` is how many chunks in the whole document contain a gold item."""
    gain = sum(1 / math.log2(rank + 1) for rank, found in enumerate(hits[:k], 1) if found)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(k, relevant) + 1))
    return gain / ideal if ideal else 0.0


def difference_interval(
    ours: Sequence[float], base: Sequence[float], groups: Sequence[str], rounds: int = 2000
) -> tuple[float, float]:
    """95% bootstrap interval for the mean difference.

    Whole contracts are resampled, because questions about one contract are not independent.
    """
    difference = np.array(ours) - np.array(base)
    names, index = np.unique(np.array(groups), return_inverse=True)
    sums = np.bincount(index, weights=difference)
    counts = np.bincount(index)
    draws = np.random.default_rng(0).integers(0, len(names), (rounds, len(names)))
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)
