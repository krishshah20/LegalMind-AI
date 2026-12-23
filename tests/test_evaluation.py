import math

import pytest

from evaluation.metrics import difference_interval, ndcg, precision, recall, reciprocal_rank
from evaluation.retrieval_benchmark import covers

# The second and fourth results are right. The fourth holds the last of three gold items.
HITS = [set(), {0, 1}, set(), {1, 2}]


def test_metrics_match_hand_calculations():
    assert precision(HITS, 4) == 0.5
    assert precision(HITS, 5) == 0.4  # missing results count as wrong
    assert recall(HITS, 2, 3) == pytest.approx(2 / 3)
    assert recall(HITS, 4, 3) == 1
    assert reciprocal_rank(HITS) == 0.5
    gain = 1 / math.log2(3) + 1 / math.log2(5)
    assert ndcg(HITS, 4, 2) == pytest.approx(gain / (1 + 1 / math.log2(3)))


def test_metrics_of_nothing():
    assert precision([], 5) == recall([], 5, 2) == reciprocal_rank([]) == ndcg([], 5, 0) == 0


@pytest.mark.parametrize(
    "piece, span, expected",
    [
        ((0, 100), (10, 20), True),
        ((0, 100), (95, 105), True),  # exactly half
        ((0, 100), (96, 106), False),
        ((100, 200), (0, 1000), True),  # inside a long answer
        ((0, 100), (100, 110), False),
    ],
)
def test_covers(piece, span, expected):
    assert covers(*piece, span) is expected


def test_interval_contains_the_mean_and_respects_groups():
    ours, base = [1.0, 1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]
    assert difference_interval(ours, base, ["a", "a", "b", "b"]) == (0, 1)
    assert difference_interval(base, base, ["a", "a", "b", "b"]) == (0, 0)
