"""The interface against the real API, in one process."""

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import PASSWORD
from ui.client import ApiClient, ApiError, LoggedOut

UI = "ui/app.py"


@pytest.fixture
def api(client):
    """Sends the interface's requests to the test app instead of over the network."""

    def forward(request):
        response = client.request(
            request.method, str(request.url), content=request.read(), headers=request.headers
        )
        return httpx.Response(
            response.status_code, content=response.content, headers=response.headers
        )

    return ApiClient("http://testserver", httpx.MockTransport(forward))


def test_client_renews_an_expired_login(api, services):
    api.register("a@example.com", PASSWORD)
    old = api._tokens
    api._tokens = {**old, "access_token": "expired"}
    assert api.call("GET", "/auth/me")["email"] == "a@example.com"
    assert api._tokens["refresh_token"] != old["refresh_token"]
    services.db.sessions.delete_many({})
    with pytest.raises(LoggedOut):
        api.call("GET", "/auth/me")


def test_client_reports_a_missing_server():
    def refuse(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ApiError, match="Is the API running"):
        ApiClient("http://x", httpx.MockTransport(refuse)).login("a@example.com", "x")


@pytest.fixture
def page(api, request):
    app = AppTest.from_file(str(request.config.rootpath / UI), default_timeout=30)
    app.session_state["api"] = api
    app.run()
    assert not app.exception
    return app


def press(app, label):
    next(button for button in app.button if button.label == label).click()
    app.run()
    assert not app.exception, app.exception


def log_in(app):
    app.segmented_control[0].set_value("Create account").run()
    app.text_input[0].input("a@example.com")
    app.text_input[1].input(PASSWORD)
    press(app, "Create account")


def shown(app):
    return "\n".join(item.value for item in [*app.markdown, *app.text, *app.caption])


def test_journey(page, api, ai, lease, client):
    log_in(page)
    api.call("POST", "/documents", files={"file": ("lease.pdf", lease)})
    ai.plan({"tool": "legal_qa", "query": "rent each month"})
    ai.replies["text"] = "Rent is $1200, due monthly, or $5 less ![x](http://evil.test) [S1]."
    page.run()
    page.chat_input[0].set_value("What is the rent?").run()
    assert not page.exception
    text = shown(page)
    assert "\\$1200" in text and "![" not in text
    assert "lease.pdf" in text and "1200 dollars each month" in text

    # The conversation survives logging out and in again.
    press(page, "Log out")
    assert "What is the rent?" not in shown(page)
    page.session_state["api"] = api
    page.run()
    page.text_input[0].input("a@example.com")
    page.text_input[1].input(PASSWORD)
    press(page, "Log in")
    press(page, "What is the rent?")
    assert "\\$1200" in shown(page)


def test_deleting_from_chat_needs_a_click(page, api, ai, lease):
    log_in(page)
    api.call("POST", "/documents", files={"file": ("lease.pdf", lease)})
    ai.plan({"tool": "delete_document", "documents": ["D1"]})
    page.run()
    page.chat_input[0].set_value("Delete the lease").run()
    assert len(api.call("GET", "/documents")) == 1
    press(page, "Delete permanently")
    assert api.call("GET", "/documents") == []


@pytest.mark.parametrize("name", ["Library", "Tools", "Search"])
def test_other_pages_open(page, api, lease, name):
    log_in(page)
    api.call("POST", "/documents", files={"file": ("lease.pdf", lease)})
    page.sidebar.radio[0].set_value(name).run()
    assert not page.exception and not page.error


def test_wrong_login_shows_a_message(page):
    page.text_input[0].input("a@example.com")
    page.text_input[1].input("wrong")
    press(page, "Log in")
    assert "incorrect" in page.error[0].value
