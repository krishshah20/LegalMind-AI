"""Questions about Indian law in general, answered from short summaries."""

import re

import pytest

from legalmind.law.book import LawBook


class NoEmbedder:
    def embed(self, texts):
        raise RuntimeError("no model")


@pytest.fixture(scope="module")
def book():
    return LawBook(NoEmbedder())


def test_every_section_has_a_text_and_a_page(book):
    names = [(row["act"], row["section"]) for row in book.rows]
    assert len(names) == len(set(names)) > 60
    for row in book.rows:
        assert row["title"] and row["words"] and len(row["text"]) > 20
        assert re.match(r"https://[\w.-]+/", row["url"])


@pytest.mark.parametrize(
    ("query", "section"),
    [
        ("punishment for theft", "303"),
        ("cheque bounce notice period", "138"),
        ("anticipatory bail", "482"),
        ("free legal aid", "12"),
        ("zero FIR", "173"),
    ],
)
def test_sections_are_found_by_words_alone(book, query, section):
    names = [source["filename"] for source in book.search(query)[:3]]
    assert any(f", {section}: " in name for name in names)


def test_law_question_without_documents(alice, ai):
    ai.plan({"tool": "indian_law", "query": "punishment for theft"})
    ai.replies["text"] = "Up to 3 years [S1]. Invented [S99]."
    answer = alice.post("/chat", {"question": "I am accused of theft in Valsad"}).json()
    assert answer["content"] == "Up to 3 years [S1]. Invented ."
    [source] = answer["citations"]
    assert "303: Theft" in source["filename"] and source["url"].startswith("https://")
    assert "General information, not legal advice" in answer["notes"][0]
    assert "The user did not upload them" in ai.prompts()[-1]


def test_law_and_document_together(alice, lease, ai):
    alice.upload("lease.pdf", lease)
    ai.plan(
        {"tool": "legal_qa", "query": "notice period"},
        {"tool": "indian_law", "query": "notice to end a lease"},
    )
    ai.replies["text"] = "The lease says 60 days [S1]."
    assert alice.post("/chat", {"question": "Is my notice period legal?"}).status_code == 200
    prompt = ai.prompts()[-1]
    assert "come from the document and which from the law" in prompt
    assert 'type="summary of Indian law"' in prompt and "lease.pdf" in prompt


def test_a_planner_that_answers_by_itself_is_sent_to_the_law(alice, ai):
    ai.plan(reply="Theft means 3 years in prison.")
    ai.replies["text"] = "Up to 3 years [S1]."
    answer = alice.post("/chat", {"question": "What is the punishment for theft?"}).json()
    assert answer["content"] == "Up to 3 years [S1]."


def test_the_note_is_translated():
    from legalmind.agent.tools import LAW_NOTE
    from legalmind.languages import say

    assert say(LAW_NOTE, "hi") != LAW_NOTE != say(LAW_NOTE, "gu")
