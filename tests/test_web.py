"""The web app in a real browser, against the real API with stand-ins for paid services.

    npm --prefix web run build
    python -m pytest -m browser

Uses the Edge or Chrome that is already installed (BROWSER=msedge or chrome). Set SHOTS to a
folder to keep pictures of every page.
"""

import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from legalmind.api.web import DIST
from tests import demo_server
from tests.conftest import PASSWORD
from tests.fakes import make_pdf

pytestmark = pytest.mark.browser
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect
expect.set_options(timeout=15_000)  # build servers are slower than a desk computer

SHOTS = os.environ.get("SHOTS")
SIZES = {"desktop": (1440, 900), "laptop": (1280, 720), "tablet": (820, 1180), "phone": (375, 812)}
LEASE = make_pdf(
    "RESIDENTIAL LEASE\n1. Parties\nThis lease is between Asha Mehta (landlord) and Ravi Kumar (tenant).\n"
    "2. Rent\nThe tenant pays rent of 1200 dollars on the first day of each month.",
    "3. Termination\nEither party may end this lease with 60 days written notice.\n"
    "Notice is given when it is delivered to the address in clause 1.",
    "4. Governing Law\nThis lease is governed by the laws of Gujarat.",
)
NDA = make_pdf(
    "CONFIDENTIALITY AGREEMENT\n1. Confidentiality\nThe recipient keeps all information secret for five years.\n"
    "2. Termination\nEither party may end this agreement with 30 days written notice."
)


@pytest.fixture(scope="module")
def browser():
    if not (DIST / "index.html").is_file():
        pytest.fail("Build the web app first: npm --prefix web run build")
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get("BROWSER", "msedge"))
        yield browser
        browser.close()


@pytest.fixture
def address(app, ai, monkeypatch):
    monkeypatch.setattr(demo_server, "DELAY", 0.2)
    ai.replies = dict(demo_server.REPLIES)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def page(browser, address, request):
    context = browser.new_context(
        base_url=address, viewport={"width": 1440, "height": 900}, reduced_motion="reduce"
    )
    page = context.new_page()
    page.set_default_timeout(20_000)
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on(
        "console",
        # The browser itself reports refused requests, such as a wrong password.
        lambda line: (
            line.type == "error"
            and "Failed to load resource" not in line.text
            and problems.append(line.text)
        ),
    )
    yield page
    shot(page, "last-" + re.sub(r"\W+", "-", request.node.name))
    context.close()
    assert problems == []


def shot(page, name):
    if SHOTS:
        page.wait_for_timeout(150)
        page.screenshot(path=Path(SHOTS) / f"{name}.png")


def register(page, email="asha@example.com", role="Lawyer", name="Asha Mehta"):
    page.goto("/register")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    page.get_by_label(re.compile(role)).check()
    page.get_by_label("What should we call you?").fill(name)
    shot(page, "welcome")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name=re.compile("Good .*"))).to_be_visible()


def upload(page, *files):
    page.goto("/documents")
    page.locator("input[type=file]").set_input_files(
        [{"name": n, "mimeType": "application/pdf", "buffer": content} for n, content in files]
    )
    expect(page.get_by_role("cell", name="Ready", exact=True)).to_have_count(
        len(files), timeout=20000
    )


def ask(page, question):
    page.get_by_label("Your question").fill(question)
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_role("status")).to_have_count(0)


def test_account_role_and_logout(page):
    page.goto("/documents")
    expect(page).to_have_url(re.compile("/login$"))
    shot(page, "login")
    page.get_by_role("link", name="Create an account").click()
    expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
    page.get_by_label("Email").fill("asha")
    page.get_by_label("Password", exact=True).fill("short")
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_text("Enter an email address")).to_be_visible()
    expect(page.get_by_text("Use at least 10 characters. This has 5.")).to_be_visible()
    expect(page.get_by_label("Email")).to_be_focused()
    shot(page, "register-errors")

    register(page)
    shot(page, "home-empty")
    page.reload()
    expect(page.get_by_role("heading", name=re.compile("Good .*, Asha"))).to_be_visible()
    expect(page.get_by_role("link", name="Review a contract")).to_be_visible()

    page.get_by_role("link", name="Change").click()
    page.get_by_label(re.compile("Law student")).check()
    page.get_by_role("button", name="Save profile").click()
    expect(page.get_by_text("Profile saved")).to_be_visible()
    shot(page, "settings")
    page.get_by_role("button", name="Log out").click()
    expect(page).to_have_url(re.compile("/login$"))
    page.go_back()
    # Only the public front page, with nothing from the account.
    expect(page.get_by_role("heading", name=re.compile("Understand the paper"))).to_be_visible()
    expect(page.get_by_text("Asha")).to_have_count(0)
    page.get_by_role("link", name="Log in").click()

    page.get_by_label("Email").fill("asha@example.com")
    page.get_by_label("Password", exact=True).fill("not the password")
    page.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("alert")).to_contain_text("The email or password is incorrect.")
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.get_by_role("link", name="Home").first.click()
    expect(page.get_by_text("Answers are written for: law student")).to_be_visible()
    expect(page.get_by_role("link", name="Review a contract")).to_have_count(0)


def test_forgotten_and_changed_password(page, services):
    register(page)
    page.goto("/settings")
    page.get_by_label("Current password").fill("wrong one here")
    page.get_by_label("New password").fill("another good password")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_role("alert")).to_contain_text("current password is incorrect")
    page.get_by_label("Current password").fill(PASSWORD)
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("Password changed")).to_be_visible()
    page.get_by_role("button", name="Log out").click()
    page.get_by_role("link", name="Forgot password?").click()
    expect(page.get_by_role("heading", name="Reset your password")).to_be_visible()
    page.get_by_label("Email").fill("asha@example.com")
    shot(page, "forgot")
    page.get_by_role("button", name="Get a reset link").click()
    expect(page.get_by_text("no message was sent")).to_be_visible()
    shot(page, "forgot-no-email")

    token = services.accounts.create_reset("asha@example.com")
    page.goto(f"/reset-password#{token}")
    expect(page).to_have_url(re.compile("/reset-password$"))
    page.get_by_label("New password", exact=True).fill("the third password")
    page.get_by_label("New password again").fill("something different")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("The two passwords are different.")).to_be_visible()
    shot(page, "reset")
    page.get_by_label("New password again").fill("the third password")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_role("heading", name="Log in")).to_be_visible()
    page.get_by_label("Email").fill("asha@example.com")
    page.get_by_label("Password", exact=True).fill("the third password")
    page.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("heading", name=re.compile("Good .*"))).to_be_visible()


def test_ask_cite_and_continue(page, ai):
    register(page)
    upload(page, ("lease.pdf", LEASE), ("nda.pdf", NDA))
    shot(page, "documents")
    page.get_by_role("link", name="Home").first.click()
    shot(page, "home")
    page.get_by_role("button", name=re.compile("What notice is needed")).click()
    expect(page).to_have_url(re.compile("/ask/"))
    expect(page.get_by_role("heading", name="Short answer")).to_be_visible()
    shot(page, "answer")

    page.get_by_role("button", name=re.compile("^Source 1:")).first.click()
    panel = page.get_by_role("complementary", name="Source")
    expect(panel.locator("mark")).to_be_visible()
    shot(page, "answer-source")
    panel.get_by_role("button", name="Next source").click()
    expect(panel.get_by_role("heading", name="Source 2")).to_be_visible()
    panel.get_by_role("link", name="Read the whole document").click()
    expect(page.get_by_role("region", name="Document text")).to_be_visible()
    shot(page, "document")
    page.go_back()

    page.get_by_role("button", name="All documents").click()
    page.get_by_role("checkbox", name="nda.pdf").check()
    shot(page, "picker")
    page.get_by_role("button", name="Use 1 document").click()
    ask(page, "And in the other one?")
    expect(page.get_by_role("heading", name="Short answer")).to_have_count(2)
    address = page.url
    page.reload()
    expect(page.get_by_role("heading", name="And in the other one?")).to_be_visible()

    ai.error = (500, "server_error")
    ask(page, "Does this fail clearly?")
    expect(page.get_by_text("This question was not answered")).to_be_visible()
    shot(page, "answer-error")
    ai.error = None
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name="Short answer")).to_have_count(3)

    page.get_by_role("link", name="New", exact=True).click()
    expect(page.get_by_role("heading", name="What do you want to know?")).to_be_visible()
    page.get_by_role("link", name=re.compile("What notice is needed")).click()
    expect(page).to_have_url(address)
    page.get_by_role("button", name="Delete this conversation").click()
    page.get_by_role("button", name="Delete permanently").click()
    expect(page.get_by_text("Conversation deleted")).to_be_visible()
    expect(page.get_by_text("Your questions are kept here.")).to_be_visible()


def test_language_changes_screens_answers_and_reading(page, ai):
    """The voice is replaced, because build servers have none."""
    page.add_init_script(
        """window.spoken = []
        const voice = { lang: 'hi-IN', name: 'Test' }
        Object.defineProperty(speechSynthesis, 'getVoices', { value: () => [voice] })
        Object.defineProperty(speechSynthesis, 'speak', { value: (one) => {
          window.spoken.push([one.lang, one.text]); setTimeout(() => one.onend?.()) } })
        window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text } }"""
    )
    register(page)
    upload(page, ("lease.pdf", LEASE), ("nda.pdf", NDA))
    page.goto("/ask")
    page.get_by_label("Language").select_option("hi")
    expect(page.get_by_role("heading", name="आप क्या जानना चाहते हैं?")).to_be_visible()
    page.reload()
    expect(page.get_by_label("Language")).to_have_value("hi")
    ai.replies["text"] = "60 दिन का लिखित नोटिस देना होगा [S1]। यह लिखित होना चाहिए।"
    page.get_by_label("Your question").fill("कितने दिन का नोटिस देना होगा?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("60 दिन का लिखित नोटिस")).to_be_visible()
    shot(page, "hindi")
    page.get_by_role("button", name="सुनें").click()
    page.wait_for_function("spoken.length === 2")
    assert [lang for lang, _ in page.evaluate("spoken")] == ["hi-IN", "hi-IN"]
    assert "S1" not in str(page.evaluate("spoken"))

    ai.replies["text"] = "60 દિવસની લેખિત નોટિસ આપવી પડે [S1]."
    page.get_by_label("Your question").fill("કેટલા દિવસની નોટિસ આપવી પડે?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("60 દિવસની લેખિત નોટિસ")).to_be_visible()
    page.get_by_role("button", name="सुनें").last.click()
    expect(page.get_by_text("No voice is available right now")).to_be_visible()


def test_find_a_lawyer_and_hire(page, ai):
    page.goto("/")
    expect(page.get_by_role("heading", name=re.compile("Then find the lawyer"))).to_be_visible()
    register(page)
    page.get_by_role("link", name="Lawyers").first.click()
    need = {"intent": "find", "lawyers": [], "area": "tenancy", "city": "Pune"}
    ai.replies["Reading"] = {**need, "language": "", "max_fee": 2500, "in_danger": False}
    page.get_by_role("button", name="My landlord in Pune will not return my deposit").click()
    expect(page.get_by_text("Works in Pune").first).to_be_visible()
    shot(page, "lawyers-found")

    ai.replies["Reading"] = {**ai.replies["Reading"], "intent": "about", "lawyers": ["LAW-056"]}
    ai.replies["text"] = "Two of the listed cases were won [CASE-0444][CASE-0445]."
    box = page.get_by_label("Your question about lawyers")
    box.fill("What has the first one won?")
    box.press("Enter")
    expect(page.get_by_text("The cases in this answer")).to_be_visible()
    expect(page.get_by_text("Threats by loan recovery agents")).to_be_visible()
    shot(page, "lawyers-about")

    page.get_by_role("link", name="Adv. Neha Agarwal").last.click()
    expect(page.get_by_role("heading", name="Past cases")).to_be_visible()
    page.get_by_role("button", name="Ask for a consultation").click()
    page.get_by_label("What do you need help with?").fill("My deposit of 60,000 was not returned.")
    shot(page, "lawyers-hire")
    page.get_by_role("button", name="Send request").click()
    expect(page.get_by_text("My deposit of 60,000 was not returned.")).to_be_visible()
    page.get_by_role("button", name="Withdraw").click()
    expect(page.get_by_role("heading", name="No requests yet")).to_be_visible()

    page.get_by_role("link", name="Lawyer assistant").click()
    expect(page.get_by_text("What has the first one won?")).to_be_visible()
    page.get_by_role("link", name="Browse all").click()
    page.get_by_label("City").select_option("Surat")
    page.get_by_label("Type of case").select_option("tenancy")
    expect(page.get_by_text("Surat, Gujarat").first).to_be_visible()
    page.get_by_label("Name").fill("nobody")
    expect(page.get_by_role("heading", name="No lawyer fits these filters")).to_be_visible()


def test_ask_about_the_law_then_find_a_lawyer(page, ai):
    register(page)
    page.get_by_role("link", name="Ask", exact=True).first.click()
    ai.replies["text"] = "Up to 3 years, or a fine, or both [S1]."
    page.get_by_role("button", name="What is the punishment for theft?").click()
    page.get_by_role("button", name=re.compile("Source 1")).first.click()
    expect(page.get_by_text("BNS").first).to_be_visible()
    shot(page, "law-answer")
    page.keyboard.press("Escape")
    need = {"intent": "find", "lawyers": [], "area": "criminal_defence", "city": ""}
    ai.replies["Reading"] = {**need, "language": "", "max_fee": 0, "in_danger": False}
    page.get_by_role("button", name="Find a lawyer for this").click()
    expect(page.get_by_text("Handles criminal defence").first).to_be_visible()
    shot(page, "law-to-lawyer")


def test_deleting_needs_a_yes_and_survives_a_reload(page):
    register(page)
    upload(page, ("lease.pdf", LEASE), ("nda.pdf", NDA))
    page.goto("/ask")
    ask(page, "Delete nda.pdf")
    expect(page.get_by_label("Your question")).to_be_disabled()
    shot(page, "approval")
    page.reload()
    page.get_by_role("button", name="Keep it").click()
    expect(page.get_by_label("Your question")).to_be_enabled()
    ask(page, "Delete nda.pdf")
    page.get_by_role("button", name="Delete permanently").click()
    expect(page.get_by_text("This cannot be undone")).to_have_count(0)
    page.get_by_role("link", name="Documents").first.click()
    expect(page.get_by_role("link", name="nda.pdf", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Delete lease.pdf").click()
    page.get_by_role("button", name="Delete permanently").click()
    expect(page.get_by_role("heading", name="No documents yet")).to_be_visible()


@pytest.mark.parametrize(
    ("task", "button", "text"),
    [
        ("summary", "Summarise", "A lease of a flat"),
        ("review", "Review contract", "No protection against early termination"),
        ("facts", "Extract facts", "1200 dollars"),
        ("compare", "Compare", "Governing law"),
    ],
)
def test_analysis(page, task, button, text):
    register(page)
    upload(page, ("lease.pdf", LEASE), ("nda.pdf", NDA))
    page.goto(f"/analyse/{task}")
    page.get_by_role("combobox").first.select_option("lease.pdf")
    if task == "compare":
        page.get_by_role("combobox").last.select_option("nda.pdf")
    page.get_by_role("button", name=button, exact=True).click()
    result = page.get_by_role("region", name="Result")
    expect(result.get_by_text(text).first).to_be_visible()
    shot(page, f"analyse-{task}")
    result.get_by_role("button", name=re.compile("^Source 1:")).first.click()
    expect(page.get_by_role("dialog").locator("mark")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_search_and_filters(page):
    register(page)
    upload(page, ("lease.pdf", LEASE))
    page.goto("/search")
    page.get_by_label("Search for").fill("written notice")
    page.get_by_role("button", name="Search").click()
    expect(page.get_by_text("60 days written notice").first).to_be_visible()
    shot(page, "search")
    page.get_by_text("Filters").click()
    page.get_by_label("Word", exact=True).check()
    page.get_by_role("button", name="Search").click()
    expect(page.get_by_text("None of your documents match these filters.")).to_be_visible()


def test_unreadable_file_is_explained(page):
    register(page)
    page.goto("/documents")
    page.locator("input[type=file]").set_input_files(
        [{"name": "broken.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 broken"}]
    )
    expect(page.get_by_text("Not readable")).to_be_visible(timeout=15000)
    shot(page, "documents-failed")
    page.locator("input[type=file]").set_input_files(
        [{"name": "a.exe", "mimeType": "application/x", "buffer": b"MZ\x00\x01\xff"}]
    )
    expect(page.get_by_text(re.compile("^a.exe:"))).to_be_visible()


LAWYER_PAGES = ("/lawyers", "/lawyers/browse", "/lawyers/requests", "/lawyers/LAW-056")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_page_fits_every_screen(page, theme):
    """No page scrolls sideways, and every control has a name."""
    found = []
    for name in ("/", "/login", "/register", "/forgot-password"):
        for size, (width, height) in SIZES.items():
            page.set_viewport_size({"width": width, "height": height})
            page.goto(name)
            page.evaluate("theme => localStorage.setItem('theme', theme)", theme)
            found += layout_problems(page, f"{theme}-{size}{name.replace('/', '-')}")
    register(page)
    upload(page, ("lease.pdf", LEASE), ("a-very-long-name-for-a-legal-document-" * 3 + ".pdf", NDA))
    page.goto("/ask")
    ask(page, "Compare the documents in lease.pdf")
    conversation = page.url.split("/ask/")[1]
    page.goto("/documents")
    page.get_by_role("link", name="lease.pdf", exact=True).click()
    document = re.search("/documents/.+", page.url)[0]
    paths = ["/", "/ask", f"/ask/{conversation}", "/documents", document]
    for path in [*paths, "/analyse", "/search", "/settings", "/nothing-here", *LAWYER_PAGES]:
        for size, (width, height) in SIZES.items():
            page.set_viewport_size({"width": width, "height": height})
            page.goto(path)
            expect(page.locator("main :is(h1, h2)").first).to_be_visible()
            name = "conversation" if conversation in path else path[1:].replace("/", "-") or "home"
            found += layout_problems(
                page, f"{theme}-{size}-{'document' if path == document else name}"
            )
            if conversation in path:
                page.get_by_role("button", name=re.compile("^Source 1:")).first.click()
                expect(page.locator("mark")).to_be_visible()
                found += layout_problems(page, f"{theme}-{size}-source")
    assert found == []


def layout_problems(page, name):
    expect(page.get_by_role("status", name="Loading")).to_have_count(0)
    shot(page, name)
    wide = page.evaluate(
        """() => [document.documentElement, ...document.querySelectorAll('main, main > div')]
            .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className || e.tagName)"""
    )
    nameless = page.evaluate(
        """() => [...document.querySelectorAll('button, a, input, select, textarea')]
            .filter(e => e.checkVisibility({visibilityProperty: true}) && !e.innerText?.trim() && !e.ariaLabel && !e.labels?.length)
            .map(e => e.outerHTML.slice(0, 120))"""
    )
    return [(name, item) for item in wide + nameless]
