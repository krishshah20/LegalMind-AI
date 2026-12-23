"""The whole journey on the real AI provider and database. Run with: pytest -m live

Uses `.env`. It creates two temporary users and removes them and their data afterwards.
"""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from legalmind.api.app import create_app
from legalmind.config import Settings
from legalmind.services import Services
from tests.conftest import Account
from tests.fakes import make_pdf

pytestmark = pytest.mark.live

LEASE = make_pdf(
    "LEASE AGREEMENT\n1. Parties\nThis lease is between Asha Mehta (landlord) and Ravi Kumar (tenant).\n"
    "2. Rent\nThe tenant pays rent of 1200 dollars on the first day of each month.",
    "3. Termination\nEither party may end this lease with 60 days written notice.\n"
    "4. Governing Law\nThis lease is governed by the laws of Gujarat.",
)
NDA = make_pdf(
    "CONFIDENTIALITY AGREEMENT\n1. Confidentiality\nThe recipient keeps all information secret for five years.\n"
    "2. Termination\nEither party may end this agreement with 30 days written notice.\n"
    "3. Governing Law\nThis agreement is governed by the laws of Maharashtra.",
)


@pytest.fixture(scope="module")
def live():
    settings = Settings()
    services = Services(settings)
    with TestClient(create_app(services=services)) as client:
        users = [Account(client, f"live-{uuid.uuid4().hex}@example.com") for _ in range(2)]
        ids = [user.get("/auth/me").json()["id"] for user in users]
        try:
            yield users
        finally:
            for user in users:
                for row in user.get("/conversations").json():
                    user.delete(f"/conversations/{row['id']}")
                for row in user.get("/documents").json():
                    user.delete(f"/documents/{row['id']}")
            services.db.sessions.delete_many({"user_id": {"$in": ids}})
            services.db.users.delete_many({"_id": {"$in": ids}})


@pytest.fixture(scope="module")
def documents(live):
    alice = live[0]
    rows = [alice.upload("lease.pdf", LEASE), alice.upload("nda.pdf", NDA)]
    assert [row["status"] for row in rows] == ["ready", "ready"], rows
    deadline = time.monotonic() + 240  # new Atlas indexes need a few minutes
    while time.monotonic() < deadline:
        found = alice.post("/retrieval/diagnose", {"query": "termination notice"}).json()
        stages = {stage for chunk in found["chunks"] for stage in chunk["stages"]}
        if not found["skipped"] and {"dense", "bm25"} <= stages:
            return [row["id"] for row in rows]
        time.sleep(3)
    pytest.fail(f"The search indexes did not become ready: {found}")


def ask(user, question, **extra):
    response = user.post("/chat", {"question": question, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_question_follow_up_and_citation(live, documents):
    first = ask(live[0], "What is the monthly rent in the lease?")
    assert "1200" in first["content"].replace(",", "")
    assert first["citations"][0]["filename"] == "lease.pdf"
    second = ask(live[0], "And how much notice ends it?", conversation_id=first["conversation_id"])
    assert "60" in second["content"]


def test_missing_information_is_not_invented(live, documents):
    answer = ask(live[0], "What is the parking fee in the lease?")
    assert not answer["citations"] or "not" in answer["content"].lower()


def test_compare_summarise_extract(live, documents):
    lease, nda = documents
    compared = live[0].post("/comparisons", {"document_ids": [lease, nda]}).json()
    assert "Gujarat" in compared["content"] and "Maharashtra" in compared["content"]
    assert "rent" in live[0].post("/summaries", {"document_id": lease}).json()["content"].lower()
    facts = {"document_id": lease, "query": "names of the parties"}
    assert "Asha Mehta" in live[0].post("/extractions", facts).json()["content"]


def test_search_across_documents(live, documents):
    answer = ask(live[0], "Which of my documents is governed by the laws of Maharashtra?")
    assert "nda.pdf" in {citation["filename"] for citation in answer["citations"]}


def test_other_user_sees_nothing(live, documents):
    assert live[1].get(f"/documents/{documents[0]}").status_code == 404
    found = live[1].post("/retrieval/diagnose", {"query": "rent"}).json()
    assert found["chunks"] == []


def test_deletion_waits_for_approval(live, documents):
    answer = ask(live[0], "Delete nda.pdf")
    assert answer["approval_id"], answer
    assert live[0].get(f"/documents/{documents[1]}").status_code == 200
    live[0].post(f"/chat/approvals/{answer['approval_id']}", {"approved": True})
    assert live[0].get(f"/documents/{documents[1]}").status_code == 404
