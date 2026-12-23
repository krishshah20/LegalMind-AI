import pytest

from legalmind.retrieval.fusion import reciprocal_rank_fusion, weighted_fusion
from legalmind.retrieval.models import ScoredChunk, SearchScope
from legalmind.retrieval.retrievers import AtlasBM25, AtlasDense, tokenize
from tests.fakes import FakeEmbedder


def chunk(name, score=1.0, stage="dense"):
    return ScoredChunk(name, "p" + name, "d", "f", 1, 1, name, score, {stage: score})


@pytest.fixture
def library(services, lease, nda):
    def add(user, name, content):
        row, _ = services.library.add(user, name, content)
        services.library.process(user, row["_id"])
        return row["_id"]

    return {
        "lease": add("alice", "lease.pdf", lease),
        "nda": add("alice", "nda.pdf", nda),
        "bob": add("bob", "bob.pdf", lease),
    }


def test_rrf_matches_a_hand_calculation():
    fused = reciprocal_rank_fusion(
        [[chunk("a"), chunk("b")], [chunk("b", 9, "bm25"), chunk("c", 5, "bm25")]], k=60
    )
    assert [c.chunk_id for c in fused] == ["b", "a", "c"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert set(fused[0].stages) == {"dense", "bm25", "rrf"}


def test_weighted_fusion_matches_a_hand_calculation():
    fused = weighted_fusion(
        [[chunk("a", 0.9), chunk("b", 0.5)], [chunk("b", 8), chunk("c", 4)]], [0.6, 0.4]
    )
    assert {c.chunk_id: round(c.score, 3) for c in fused} == {"a": 0.6, "b": 0.4, "c": 0.0}


def test_fusion_of_nothing():
    assert reciprocal_rank_fusion([[], []]) == [] == weighted_fusion([[], []], [0.5, 0.5])


def test_tokenize_keeps_clause_numbers():
    assert tokenize("What is Clause 12.3 about?") == ["clause", "12.3", "about"]


def test_scope_needs_a_user():
    with pytest.raises(ValueError):
        SearchScope("", ("d",))


@pytest.mark.parametrize(
    "mode", ["dense", "bm25", "hybrid_weighted", "hybrid_rrf", "hybrid_rrf_rerank"]
)
def test_every_mode_finds_the_page_and_stays_inside_the_scope(services, library, mode):
    scope = services.library.scope("alice")
    result = services.retrieval.retrieve("written notice to end the lease", scope, mode=mode)
    top = result.passages[0]
    assert (top.filename, top.page_start <= 2 <= top.page_end) == ("lease.pdf", True)
    assert {p.document_id for p in result.passages} <= {library["lease"], library["nda"]}
    assert all(seconds >= 0 for seconds in result.diagnostics.seconds.values())


def test_another_users_id_in_the_scope_finds_nothing(services, library):
    scope = SearchScope("alice", (library["bob"],))
    for mode in ("dense", "bm25"):
        assert services.retrieval.retrieve("rent", scope, mode=mode).passages == []


def test_search_can_be_limited_to_one_document(services, library):
    scope = services.library.scope("alice", [library["nda"]])
    result = services.retrieval.retrieve("rent notice secret", scope)
    assert {p.document_id for p in result.passages} == {library["nda"]}


def test_failed_stages_are_skipped_and_reported(services, library, monkeypatch):
    def fail(*args):
        raise RuntimeError("down")

    scope = services.library.scope("alice")
    monkeypatch.setattr(services.retrieval._bm25, "retrieve", fail)
    monkeypatch.setattr(services.retrieval._reranker, "score", fail)
    result = services.retrieval.retrieve("rent", scope)
    assert result.passages and result.diagnostics.skipped == ["bm25", "rerank"]
    monkeypatch.setattr(services.retrieval._dense, "retrieve", fail)
    with pytest.raises(RuntimeError):
        services.retrieval.retrieve("rent", scope)


def test_atlas_queries_always_filter_by_user_and_document():
    class Chunks:
        def aggregate(self, pipeline):
            self.pipeline = pipeline
            return []

    class Db:
        chunks = Chunks()

    scope = SearchScope("alice", ("d1", "d2"))
    AtlasDense(Db, FakeEmbedder(), "v").retrieve("rent", scope, 5)
    stage = Db.chunks.pipeline[0]["$vectorSearch"]
    assert stage["filter"] == {"user_id": "alice", "document_id": {"$in": ["d1", "d2"]}}
    assert stage["limit"] <= stage["numCandidates"]
    AtlasBM25(Db, "t").retrieve("rent", scope, 5)
    assert Db.chunks.pipeline[0]["$search"]["compound"]["filter"] == [
        {"equals": {"path": "user_id", "value": "alice"}},
        {"in": {"path": "document_id", "value": ["d1", "d2"]}},
    ]


def test_waits_until_atlas_shows_every_chunk(monkeypatch, settings):
    from types import SimpleNamespace

    from pymongo.errors import AutoReconnect

    from legalmind.retrieval import retrievers

    class Chunks:
        # Each round asks the vector index, then the text index.
        answers = [[], [], AutoReconnect("lost"), [1, 2], [1], [1, 2], [1, 2]]
        stages = []

        def find_one(self, query):
            return {"embedding": [1.0]}

        def count_documents(self, query):
            return 2

        def aggregate(self, pipeline):
            self.stages.append(pipeline[0])
            answer = self.answers.pop(0) if self.answers else []
            if isinstance(answer, Exception):
                raise answer
            return answer

    chunks = Chunks()
    monkeypatch.setattr(retrievers.time, "sleep", lambda seconds: None)
    db = SimpleNamespace(chunks=chunks)
    assert retrievers.wait_for_atlas(db, settings, "alice", "lease")
    assert chunks.answers == []
    assert chunks.stages[0]["$vectorSearch"]["filter"] == {
        "user_id": "alice",
        "document_id": "lease",
    }
    assert not retrievers.wait_for_atlas(db, settings, "alice", "lease", timeout=0)
