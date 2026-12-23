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


def test_answer_benchmark_separates_code_checks_from_the_judge(services, ai):
    from evaluation.answer_benchmark import report, run
    from evaluation.dataset import Contract, Question

    text = "1. Rent\nThe rent is 900 dollars. " + "Filler words here. " * 20
    present = Question("Rent", "What is the rent?", [(8, 33)])
    absent = Question("Rent", "What about parking rent?", [])
    contract = Contract("lease", text, [present], [absent])
    ai.replies["text"] = "It is 900 dollars [S1]."
    ai.replies["Verdict"] = {
        "says_present": True,
        "correctness": "yes",
        "claims": 1,
        "supported_claims": 1,
    }
    rows = run(services, services.llm, [(contract, present), (contract, absent)])
    assert [(r["answerable"], r["right_citations"], r["citations"]) for r in rows] == [
        (True, 1, 1),
        (False, 0, 1),
    ]
    assert "Nothing. The contract has no answer." in ai.prompts("Verdict")[1]
    summary = report([*rows, {"answerable": True, "error": "LLMTemporaryError"}], "judge")
    assert "Correct | 100% (1 of 1)" in summary
    assert "marked nothing | 100% (1 of 1)" in summary
    assert "1 did not finish" in summary


def test_answer_benchmark_waits_for_the_rate_limit(monkeypatch):
    import pytest

    from evaluation import answer_benchmark
    from legalmind.errors import LLMRateLimitError

    waits, results = [], [LLMRateLimitError("busy"), "answer"]
    monkeypatch.setattr(answer_benchmark.time, "sleep", waits.append)

    def call():
        result = results.pop(0) if results else LLMRateLimitError("busy")
        if isinstance(result, Exception):
            raise result
        return result

    assert answer_benchmark.patiently(call) == "answer" and waits == [65]
    with pytest.raises(LLMRateLimitError):
        answer_benchmark.patiently(call)


def test_answer_benchmark_stops_at_a_daily_limit_and_resumes(services, ai, monkeypatch):
    from evaluation import answer_benchmark
    from evaluation.dataset import Contract, Question

    monkeypatch.setattr(answer_benchmark.time, "sleep", lambda seconds: None)
    text = "1. Rent\nThe rent is 900 dollars. " + "Filler words here. " * 20
    questions = [Question(f"Topic {n}", "What is the rent?", [(8, 33)]) for n in range(5)]
    chosen = [(Contract("lease", text, questions, []), question) for question in questions]
    ai.replies["Verdict"] = {
        "says_present": True,
        "correctness": "yes",
        "claims": 1,
        "supported_claims": 1,
    }
    saved = []

    def save(rows):
        saved.append([row.get("error") for row in rows])
        if len(rows) == 1:
            ai.error = (429, "rate_limit_exceeded")

    first = answer_benchmark.run(services, services.llm, chosen, save=save)
    limited = "LLMRateLimitError"
    assert saved[-1] == [None, limited, limited, "NotTried", "NotTried"]

    ai.error = None
    services.db.documents.delete_many({})
    services.db.parents.delete_many({})
    services.db.chunks.delete_many({})
    before = len(ai.prompts())
    second = answer_benchmark.run(services, services.llm, chosen, first)
    assert second[0] == first[0] and not any("error" in row for row in second)
    assert len(ai.prompts()) - before == 4  # the finished answer was not asked again
