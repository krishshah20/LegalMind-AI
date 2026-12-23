"""The API over HTTP: accounts, isolation, documents, limits and failures."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from legalmind.api.app import create_app
from legalmind.api.limits import RateLimiter
from legalmind.config import Settings
from legalmind.db import now
from legalmind.errors import TooManyRequestsError
from tests.conftest import PASSWORD, Account
from tests.fakes import make_pdf


def error(response):
    return response.status_code, response.json()["error"]["code"]


# Accounts


def test_register_login_logout(client, alice):
    assert alice.get("/auth/me").json()["email"] == "alice@example.com"
    again = {"email": "ALICE@example.com", "password": PASSWORD}
    assert error(client.post("/api/v1/auth/register", json=again)) == (409, "conflict")

    assert alice.post("/auth/logout").status_code == 204
    assert error(alice.get("/auth/me")) == (401, "unauthorized")  # at once, not at expiry
    refresh = {"refresh_token": alice.tokens["refresh_token"]}
    assert error(client.post("/api/v1/auth/refresh", json=refresh)) == (401, "unauthorized")

    alice.use(client.post("/api/v1/auth/login", json=again))
    assert alice.get("/auth/me").status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(client, alice):
    replies = [
        client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"}).json()[
            "error"
        ]
        for email in ("alice@example.com", "nobody@example.com")
    ]
    assert replies[0]["message"] == replies[1]["message"]


def test_passwords_and_tokens_are_not_stored_or_echoed(client, services, alice):
    stored = json.dumps(
        [list(services.db.users.find()), list(services.db.sessions.find())], default=str
    )
    assert "$argon2id$" in stored
    assert PASSWORD not in stored
    assert alice.tokens["refresh_token"].split(".")[1] not in stored
    short = client.post(
        "/api/v1/auth/register", json={"email": "x@example.com", "password": "hunter2"}
    )
    assert short.status_code == 422 and "hunter2" not in short.text


def test_refresh_rotates_and_reuse_ends_the_session(client, alice):
    old = {"refresh_token": alice.tokens["refresh_token"]}
    alice.use(client.post("/api/v1/auth/refresh", json=old))
    assert alice.get("/auth/me").status_code == 200
    assert error(client.post("/api/v1/auth/refresh", json=old)) == (401, "unauthorized")
    assert error(alice.get("/auth/me")) == (401, "unauthorized")


def test_forged_and_expired_tokens(client, services, alice):
    import jwt

    claims = jwt.decode(alice.tokens["access_token"], options={"verify_signature": False})
    secret = services.settings.jwt_secret.get_secret_value()
    bad = [
        "garbage",
        jwt.encode(claims, "another-secret-that-is-long-enough!!", "HS256"),
        jwt.encode(claims, "", "none"),
        jwt.encode({**claims, "exp": now() - timedelta(minutes=1)}, secret, "HS256"),
    ]
    for token in bad:
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert error(response) == (401, "unauthorized")


def test_every_route_needs_a_login(app, client):
    public = {
        f"/api/v1/auth/{name}"
        for name in ("register", "login", "refresh", "options", "password/forgot")
        + ("password/reset", "browser/register", "browser/login")
    }
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith("/api/v1") or path in public:
            continue
        for method in methods:
            url = path.replace("{", "").replace("}", "")
            response = client.request(method, url)
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked >= 18


# Documents


def test_upload_list_delete(alice, services, lease):
    document = alice.upload("../../evil\\lease.pdf", lease)
    assert (document["filename"], document["status"], document["pages"]) == (
        "lease.pdf",
        "ready",
        2,
    )
    assert [d["id"] for d in alice.get("/documents").json()] == [document["id"]]
    stored = list(services.library._path(document_user(services), document["id"]).parent.iterdir())
    assert [path.name for path in stored] == [document["id"]]

    assert alice.delete(f"/documents/{document['id']}").status_code == 204
    assert alice.get("/documents").json() == []
    assert services.db.chunks.count_documents({}) == services.db.parents.count_documents({}) == 0
    assert not stored[0].exists()


def document_user(services):
    return services.db.documents.find_one()["user_id"]


def test_duplicates_and_same_names(alice, lease, nda):
    first = alice.upload("contract.pdf", lease)
    assert alice.upload("renamed.pdf", lease)["id"] == first["id"]
    assert alice.upload("contract.pdf", nda)["filename"] == "contract (2).pdf"
    assert len(alice.get("/documents").json()) == 2


@pytest.mark.parametrize(
    "content, code",
    [(b"", "invalid_document"), (b"MZ\x00\x01", "invalid_document")],
)
def test_wrong_files_are_refused_at_once(alice, content, code):
    response = alice.post("/documents", files={"file": ("x.pdf", content)})
    assert error(response) == (422, code)
    assert alice.get("/documents").json() == []


def test_damaged_pdf_is_marked_failed_and_can_be_retried(alice, services):
    broken = alice.upload("broken.pdf", b"%PDF-1.7 nonsense")
    assert broken["status"] == "failed" and "damaged" in broken["error"]
    retried = alice.upload("broken.pdf", b"%PDF-1.7 nonsense")
    assert retried["id"] != broken["id"]
    assert len(alice.get("/documents").json()) == 1


def test_failed_embedding_leaves_nothing_behind(alice, services, lease, monkeypatch):
    def fail(texts):
        raise RuntimeError("model crashed at C:/secret/path")

    monkeypatch.setattr(services.library._embedder, "embed", fail)
    document = alice.upload("lease.pdf", lease)
    assert document["status"] == "failed" and "secret" not in document["error"]
    assert services.db.chunks.count_documents({}) == services.db.parents.count_documents({}) == 0


def test_scanned_pdf_uses_ocr(alice):
    document = alice.upload("scan.pdf", make_pdf(""))
    assert (document["status"], document["ocr_pages"]) == ("ready", 1)


def test_large_uploads_are_stopped(services, settings, tmp_path):
    services.settings.max_upload_mb = 1
    with TestClient(create_app(services=services)) as client:
        user = Account(client, "big@example.com")
        response = user.post("/documents", files={"file": ("a.txt", b"a" * (1024 * 1024 + 10))})
        assert error(response) == (413, "file_too_large")
        response = user.post("/documents", files={"file": ("a.txt", b"a" * (3 * 1024 * 1024))})
        assert error(response) == (413, "file_too_large")
        assert user.get("/documents").json() == []


# Isolation


def test_other_users_get_404_everywhere(alice, bob, ai, lease, nda):
    first, second = alice.upload("lease.pdf", lease)["id"], alice.upload("nda.pdf", nda)["id"]
    ai.plan({"tool": "legal_qa"})
    conversation = alice.post("/chat", {"question": "What is the rent?"}).json()["conversation_id"]
    asked = len(ai.requests)

    attempts = [
        bob.get(f"/documents/{first}"),
        bob.delete(f"/documents/{first}"),
        bob.get(f"/documents/{first}/sections"),
        bob.get(f"/conversations/{conversation}"),
        bob.delete(f"/conversations/{conversation}"),
        bob.post("/chat", {"question": "rent?", "document_ids": [first]}),
        bob.post("/chat", {"question": "rent?", "conversation_id": conversation}),
        bob.post("/questions", {"query": "rent?", "document_ids": [first]}),
        bob.post("/summaries", {"document_id": first}),
        bob.post("/contract-reviews", {"document_id": first}),
        bob.post("/extractions", {"document_id": first, "query": "dates"}),
        bob.post("/comparisons", {"document_ids": [first, second]}),
        bob.post("/search", {"query": "rent", "document_ids": [first]}),
        bob.post("/retrieval/diagnose", {"query": "rent", "document_ids": [first]}),
    ]
    assert [error(response) for response in attempts] == [(404, "not_found")] * len(attempts)
    assert len(ai.requests) == asked  # nothing reached the model
    assert bob.get("/documents").json() == bob.get("/conversations").json() == []
    assert bob.post("/retrieval/diagnose", {"query": "rent"}).json()["chunks"] == []
    assert alice.get(f"/documents/{first}").status_code == 200


# Limits, failures and operations


def test_rate_limits(services):
    services.settings.auth_requests_per_minute = 2
    services.settings.ai_requests_per_minute = 1
    with TestClient(create_app(services=services)) as client:
        user = Account(client, "a@example.com")
        login = {"email": "a@example.com", "password": "wrong"}
        assert client.post("/api/v1/auth/login", json=login).status_code == 401
        assert error(client.post("/api/v1/auth/login", json=login)) == (429, "rate_limited")
        user.post("/questions", {"query": "x"})
        assert error(user.post("/questions", {"query": "x"})) == (429, "rate_limited")
        assert user.get("/documents").status_code == 200


def test_rate_limit_window_slides():
    clock = [0.0]
    limiter = RateLimiter(lambda: clock[0])
    limiter.check("a", 1)
    limiter.check("b", 1)
    with pytest.raises(TooManyRequestsError):
        limiter.check("a", 1)
    clock[0] = 61
    limiter.check("a", 1)
    assert set(limiter._hits) == {"a"}


def test_database_outage_is_a_503_and_recovers(client, alice, services, monkeypatch):
    def down(*args, **kwargs):
        raise ServerSelectionTimeoutError("cluster0.secret-host.mongodb.net:27017 refused")

    with monkeypatch.context() as patch:
        patch.setattr(services.library, "list_all", down)
        response = alice.get("/documents")
        assert error(response) == (503, "database_unavailable")
        assert "secret-host" not in response.text
    assert alice.get("/documents").status_code == 200


def test_unexpected_errors_hide_details(client, alice, services, monkeypatch):
    def fail(user_id):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(services.library, "list_all", fail)
    response = alice.get("/documents")
    assert error(response) == (500, "internal_error") and "secret" not in response.text
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


def test_health_and_metrics(client, ai, services, monkeypatch):
    assert client.get("/health/live").json() == {"status": "ok"}
    monkeypatch.setattr(services.db.client.admin, "command", lambda name: {"ok": 1}, raising=False)
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and all(ready.json()["models"].values())
    services._readiness = services.llm._availability = None
    ai.error, ai.models = (401, "bad"), []
    assert client.get("/health/ready").status_code == 503
    assert "legalmind_request_seconds" in client.get("/metrics").text


def test_production_needs_a_strong_secret():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(_env_file=None, app_env="production", jwt_secret="short")
