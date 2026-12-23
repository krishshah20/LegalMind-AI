import pytest

from legalmind.agent.prompts import AUDIENCES
from legalmind.languages import WORDS, instruction, language_of, say


@pytest.mark.parametrize(
    ("text", "preferred", "language"),
    [
        ("How much notice?", "en", "en"),
        ("kitne din ka notice?", "hi", "hi"),
        ("lease.pdf में कितना किराया है?", "en", "hi"),
        ("ભાડું કેટલું છે?", "hi", "gu"),
    ],
)
def test_letters_decide_then_the_choice(text, preferred, language):
    assert language_of(text, preferred) == language


def test_every_language_has_the_same_words():
    assert set(WORDS["hi"]) == set(WORDS["gu"])
    assert say("Risks", "en") == "Risks"


@pytest.mark.parametrize("language", ["en", "hi", "gu"])
def test_chosen_language_reaches_every_answer(alice, lease, ai, language):
    document = alice.upload("lease.pdf", lease)
    saved = alice.request("PATCH", "/auth/me", json={"language": language, "role": "student"})
    assert saved.json()["language"] == language
    ai.plan({"tool": "legal_qa"})
    alice.post("/chat", {"question": "What is the rent?"})
    alice.post("/summaries", {"document_id": document["id"]})
    written = ai.prompts()
    assert len(written) == 2
    for text in written:
        assert AUDIENCES["student"] in text
        for other in ("hi", "gu"):
            assert (instruction(other) in text) == (other == language)


def test_unknown_language_is_refused(alice):
    assert alice.request("PATCH", "/auth/me", json={"language": "xx"}).status_code == 422
    assert alice.get("/auth/me").json()["language"] == "en"


def test_weak_model_comes_last_except_for_english():
    from legalmind.config import Settings
    from legalmind.llm import build_gateway

    settings = Settings(
        _env_file=None,
        groq_api_key="x",
        gemini_api_key="x",
        llm_routes="groq:big,groq:small,gemini:lite",
        llm_english_routes="groq:small",
    )
    gateway = build_gateway(settings)
    order = {english: [r.label for r in gateway._order(english)] for english in (True, False)}
    assert order[True] == ["groq:big", "groq:small", "gemini:lite"]
    assert order[False] == ["groq:big", "gemini:lite", "groq:small"]
