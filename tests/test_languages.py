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
