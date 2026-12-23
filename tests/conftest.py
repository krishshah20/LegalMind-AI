import mongomock
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from legalmind.api.app import create_app
from legalmind.config import Settings
from legalmind.services import Services
from tests.fakes import FakeAI, FakeEmbedder, FakeOcr, FakeReranker, make_pdf

PASSWORD = "correct horse battery"


@pytest.fixture
def ai():
    server = FakeAI()
    yield server
    server.close()


@pytest.fixture
def settings(ai, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # so a real .env can never leak into a test
    return Settings(
        _env_file=None,
        groq_api_key="test-key",
        gemini_api_key="",
        openai_api_key="",
        groq_base_url=ai.url,
        llm_routes="groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b",
        speech_first_routes="",
        voice_routes="",
        llm_max_retries=0,
        llm_backoff_seconds=0,
        jwt_secret="test-secret-that-is-long-enough-for-hs256",
        search_backend="local",
        upload_dir=str(tmp_path / "uploads"),
        auth_requests_per_minute=1000,
        requests_per_minute=1000,
        ai_requests_per_minute=1000,
    )


@pytest.fixture
def services(settings):
    services = Services(
        settings,
        db=mongomock.MongoClient(tz_aware=True)["test"],
        embedder=FakeEmbedder(),
        reranker=FakeReranker(),
        ocr=FakeOcr(),
        checkpointer=InMemorySaver(),
    )
    services.prepare()
    return services


@pytest.fixture
def app(services):
    return create_app(services=services)


class Account:
    """An API client logged in as one user."""

    def __init__(self, client: TestClient, email: str):
        self.client = client
        self.email = email
        self.use(client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD}))

    def use(self, response):
        assert response.status_code in (200, 201), response.text
        self.tokens = response.json()

    def request(self, method, path, **kwargs):
        headers = {"Authorization": f"Bearer {self.tokens['access_token']}"}
        return self.client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, json=None, **kwargs):
        return self.request("POST", path, json=json, **kwargs)

    def delete(self, path):
        return self.request("DELETE", path)

    def upload(self, name, content):
        """Background work finishes before the test client returns."""
        response = self.post("/documents", files={"file": (name, content)})
        assert response.status_code == 202, response.text
        return self.get(f"/documents/{response.json()['id']}").json()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def alice(client):
    return Account(client, "alice@example.com")


@pytest.fixture
def bob(client):
    return Account(client, "bob@example.com")


@pytest.fixture
def lease():
    return make_pdf(
        "1. Rent\nThe tenant pays rent of 1200 dollars each month.",
        "2. Termination\nEither party may end this lease with 60 days written notice.",
    )


@pytest.fixture
def nda():
    return make_pdf(
        "1. Confidentiality\nThe recipient keeps all information secret for five years.",
        "2. Governing Law\nThis agreement is governed by the laws of Gujarat.",
    )
