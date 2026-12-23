"""What the web app adds: cookie sessions, passwords, profile, document text and page serving."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from legalmind import mail
from legalmind.agent.prompts import AUDIENCES
from legalmind.api.web import add_web_app
from tests.conftest import PASSWORD, Account

BASE = "/api/v1/auth"
NEW = "a-brand-new-password"


def error(response):
    return response.status_code, response.json()["error"]["code"]


def bearer(session):
    return {"Authorization": f"Bearer {session['access_token']}"}


def test_browser_session_keeps_the_long_token_out_of_reach(client):
    body = {"email": "web@example.com", "password": PASSWORD}
    created = client.post(f"{BASE}/browser/register", json=body)
    assert created.status_code == 201 and "refresh_token" not in created.text
    cookie = created.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and f"Path={BASE}" in cookie

    # Two tabs that open at once both stay logged in.
    first, second = (client.post(f"{BASE}/browser/session") for _ in range(2))
    assert first.status_code == second.status_code == 200
    assert first.json()["user"]["role"] is None

    assert client.post(f"{BASE}/browser/logout", headers=bearer(first.json())).status_code == 204
    assert error(client.post(f"{BASE}/browser/session")) == (401, "unauthorized")
    assert error(client.get(f"{BASE}/me", headers=bearer(second.json()))) == (401, "unauthorized")


def test_wrong_cookie_does_not_end_the_real_session(client, alice):
    session_id = alice.tokens["refresh_token"].split(".")[0]
    client.cookies.set("session", f"{session_id}.guess", path=BASE)
    assert error(client.post(f"{BASE}/browser/session")) == (401, "unauthorized")
    assert alice.get("/auth/me").status_code == 200


def test_cookie_is_secure_in_production(services, client):
    services.settings.app_env = "production"
    body = {"email": "web@example.com", "password": PASSWORD}
    assert "Secure" in client.post(f"{BASE}/browser/register", json=body).headers["set-cookie"]


def test_profile_is_saved_per_user(alice, bob):
    changed = alice.request("PATCH", "/auth/me", json={"name": " Asha ", "role": "student"})
    assert (changed.json()["name"], changed.json()["role"]) == ("Asha", "student")
    alice.request("PATCH", "/auth/me", json={"name": "Asha M"})
    assert alice.get("/auth/me").json()["role"] == "student"
    assert bob.get("/auth/me").json()["role"] is None
    for wrong in ({"role": "admin"}, {"email": "x@example.com"}, {"name": "x" * 61}):
        assert alice.request("PATCH", "/auth/me", json=wrong).status_code == 422


@pytest.mark.parametrize("role", [None, "other", *AUDIENCES])
def test_role_changes_how_answers_are_written(alice, lease, ai, role):
    document = alice.upload("lease.pdf", lease)
    if role:
        alice.request("PATCH", "/auth/me", json={"role": role})
    ai.plan({"tool": "legal_qa"})
    alice.post("/chat", {"question": "What is the rent?"})
    alice.post("/summaries", {"document_id": document["id"]})
    written = ai.prompts()
    assert len(written) == 2
    for text in written:
        for name, style in AUDIENCES.items():
            assert (style in text) == (name == role)


def test_change_password_ends_other_sessions(client, alice):
    login = {"email": alice.email, "password": PASSWORD}
    other = Account.__new__(Account)
    other.client, other.email = client, alice.email
    other.use(client.post(f"{BASE}/login", json=login))
    wrong = alice.post("/auth/password", {"current_password": "nope", "new_password": NEW})
    assert error(wrong) == (422, "invalid_request")
    change = {"current_password": PASSWORD, "new_password": NEW}
    assert alice.post("/auth/password", change).status_code == 204
    assert alice.get("/auth/me").status_code == 200
    assert other.get("/auth/me").status_code == 401
    assert client.post(f"{BASE}/login", json=login).status_code == 401


def test_reset_works_once_and_ends_every_session(client, services, alice):
    token = services.accounts.create_reset(alice.email)
    assert token not in str(list(services.db.password_resets.find()))
    body = {"token": token, "password": NEW}
    assert client.post(f"{BASE}/password/reset", json=body).status_code == 204
    assert alice.get("/auth/me").status_code == 401
    assert error(client.post(f"{BASE}/password/reset", json=body)) == (422, "invalid_request")
    login = {"email": alice.email, "password": NEW}
    assert client.post(f"{BASE}/login", json=login).status_code == 200


def test_only_the_newest_unexpired_link_works(client, services, alice):
    old = services.accounts.create_reset(alice.email)
    services.settings.reset_minutes = -1
    expired = services.accounts.create_reset(alice.email)
    for token in (old, expired):
        reply = client.post(f"{BASE}/password/reset", json={"token": token, "password": NEW})
        assert error(reply) == (422, "invalid_request")
    assert alice.get("/auth/me").status_code == 200


def test_forgot_password_does_not_reveal_accounts(client, services, alice, monkeypatch):
    sent = []

    class Server:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, context):
            sent.append("tls")

        def login(self, *args):
            sent.append("login")

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(mail.smtplib, "SMTP", Server)
    known, unknown = {"email": alice.email}, {"email": "nobody@example.com"}
    assert client.post(f"{BASE}/password/forgot", json=known).json()["reset_email"] is False
    assert sent == []

    services.settings.smtp_host = "smtp.example.com"
    services.settings.smtp_from = "app@example.com"
    replies = [client.post(f"{BASE}/password/forgot", json=body) for body in (known, unknown)]
    assert replies[0].status_code == 202 and replies[0].json() == replies[1].json()
    assert sent[0] == "tls" and len(sent) == 2 and sent[1]["To"] == alice.email
    link = next(line for line in sent[1].get_content().splitlines() if "/reset-password#" in line)
    body = {"token": link.split("#")[1], "password": NEW}
    assert client.post(f"{BASE}/password/reset", json=body).status_code == 204


def test_document_text_in_order(alice, lease):
    document = alice.upload("lease.pdf", lease)
    sections = alice.get(f"/documents/{document['id']}/sections").json()
    text = " ".join(section["text"] for section in sections)
    assert text.index("1200 dollars") < text.index("60 days")
    assert sections[0]["page_start"] == 1 and sections[-1]["page_end"] == 2


def test_waiting_approval_survives_a_reload(alice, lease, ai):
    alice.upload("lease.pdf", lease)
    ai.plan({"tool": "delete_document", "documents": ["D1"]})
    asked = alice.post("/chat", {"question": "Delete lease.pdf"}).json()
    path = f"/conversations/{asked['conversation_id']}"
    assert alice.get(path).json()[-1]["approval_id"] == asked["approval_id"]
    alice.post(f"/chat/approvals/{asked['approval_id']}", {"approved": False})
    assert alice.get(path).json()[-1]["approval_id"] is None


def test_web_app_pages_and_files(tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>app</title>")
    (dist / "favicon.svg").write_text("<svg/>")
    app = FastAPI()
    add_web_app(app, dist)
    client = TestClient(app)
    for page in ("/", "/documents", "/reset-password"):
        reply = client.get(page)
        assert "<title>app" in reply.text and "default-src 'self'" in str(reply.headers)
    assert client.get("/favicon.svg").text == "<svg/>"
    assert client.get("/api/v1/unknown").status_code == 404
    assert "secret" not in client.get("/..%2fsecret.txt").text
