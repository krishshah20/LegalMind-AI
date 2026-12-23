"""Optional parts: web search, photo descriptions, and filters by type and date."""

import io

import pytest
from PIL import Image

from legalmind.ingestion.extract import extract

PAGE = {
    "url": "https://law.example.gov/act",
    "content": "L0: \nL1: URL:\nL2: https://law.example.gov/act\nL3: ```\nL3: # Tenancy Act\n"
    + "L4: The deposit limit is two months of rent. "
    + "Other words follow here. " * 10,
}


def photo():
    buffer = io.BytesIO()
    Image.new("RGB", (2000, 1000), "white").save(buffer, "PNG")
    return buffer.getvalue()


def test_web_search_needs_permission(alice, lease, ai):
    alice.upload("lease.pdf", lease)
    ai.plan({"tool": "web_search", "query": "deposit limit"})
    answer = alice.post("/chat", {"question": "What does the law say?"}).json()
    assert "web_search:" not in ai.prompts("Plan")[0]
    assert "web_search is not available" in ai.prompts("Plan")[1]
    assert answer["citations"] == []
    assert not any(request.get("tools") for request in ai.requests)


def test_web_answers_cite_the_page_that_was_opened(alice, ai):
    ai.web_pages = [PAGE, {"url": "javascript:alert(1)", "content": "x" * 200}]
    ai.plan({"tool": "web_search", "query": "deposit limit for homes"})
    ai.replies["text"] = "Two months of rent [S1]. More [S2]."
    answer = alice.post("/chat", {"question": "What is the limit?", "web": True}).json()
    assert "web_search:" in ai.prompts("Plan")[0]
    assert answer["content"] == "Two months of rent [S1]. More ."
    assert "which facts come from a web page" in ai.prompts()[-1]
    [source] = answer["citations"]
    assert source["url"] == PAGE["url"] and source["filename"] == "Tenancy Act (law.example.gov)"
    assert source["text"].startswith("```\n# Tenancy Act\nThe deposit limit")
    assert answer["notes"] == ["Searched the web for: deposit limit for homes"]
    saved = alice.get(f"/conversations/{answer['conversation_id']}").json()
    assert saved[1]["citations"][0]["url"] == PAGE["url"]


def test_web_search_without_a_readable_page_is_an_error(alice, ai):
    ai.plan({"tool": "web_search", "query": "deposit limit"})
    response = alice.post("/chat", {"question": "What is the limit?", "web": True})
    assert response.status_code == 404
    assert "no readable page" in response.json()["error"]["message"]


def test_photo_without_text_is_described(settings, ai):
    from legalmind.vision import Vision

    vision = Vision(settings.model_copy(update={"vision_route": "groq:a-vision-model"}))
    ai.replies["text"] = "A cracked wall."
    found = extract(photo(), settings, lambda image: "", vision.describe)
    assert found.pages[0].text.endswith("A cracked wall.") and "written by an AI" in str(
        found.pages
    )
    sent = ai.requests[0]["messages"][0]["content"][1]["image_url"]["url"]
    assert sent.startswith("data:image/jpeg;base64,")


def test_photo_of_a_contract_is_not_sent_away(settings):
    found = extract(photo(), settings, lambda image: "clause " * 50, lambda image: 1 / 0)
    assert "Description" not in found.pages[0].text


def test_failed_description_keeps_the_text(settings, ai):
    from legalmind.vision import Vision

    ai.error = (500, "server_error")
    vision = Vision(settings.model_copy(update={"vision_route": "groq:a-vision-model"}))
    found = extract(photo(), settings, lambda image: "Unit 4", vision.describe)
    assert found.pages[0].text == "Unit 4" and "could not be described" in found.warnings[0]


@pytest.mark.parametrize(
    ("filters", "names"),
    [
        ({"file_types": ["text"]}, {"notes.txt"}),
        ({"file_types": ["pdf", "text"]}, {"lease.pdf", "notes.txt"}),
        ({"uploaded_after": "2020-01-01T00:00:00Z"}, {"lease.pdf", "notes.txt"}),
        ({"uploaded_after": "2020-01-01T00:00:00"}, {"lease.pdf", "notes.txt"}),
    ],
)
def test_filters_narrow_the_search(alice, lease, filters, names):
    alice.upload("lease.pdf", lease)
    alice.upload("notes.txt", b"Notes about the rent and the termination of the lease.")
    found = alice.post("/retrieval/diagnose", {"query": "rent termination", "top_k": 20, **filters})
    assert {chunk["filename"] for chunk in found.json()["chunks"]} == names


def test_filters_that_match_nothing_do_not_search_everything(alice, bob, lease):
    alice.upload("lease.pdf", lease)
    for filters in ({"file_types": ["docx"]}, {"uploaded_before": "2020-01-01T00:00:00Z"}):
        assert alice.post("/search", {"query": "rent", **filters}).status_code == 404
        assert alice.post("/chat", {"question": "rent", **filters}).status_code == 404
    assert bob.post("/search", {"query": "rent", "file_types": ["pdf"]}).status_code == 404


def test_web_text_is_chosen_by_meaning_and_survives_a_broken_reranker(settings):
    from legalmind.websearch import WebSearch

    contents = "Contents: security deposit limit home " + "x " * 700
    page = contents + "y " * 5000 + "A tenant pays at most two months. " + "z " * 5000

    class ByMeaning:
        def score(self, query, texts):
            return [float("two months" in text) for text in texts]

    class Broken:
        def score(self, query, texts):
            raise RuntimeError

    query = "security deposit limit for a home"
    assert "two months" in WebSearch(settings, ByMeaning())._best(page, query)
    assert "Contents" in WebSearch(settings, Broken())._best(page, query)
    assert len(WebSearch(settings, ByMeaning())._best(page, query)) < 6 * 1200 + 100
