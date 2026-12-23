"""The web interface. It holds no business logic and only calls the API."""

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui.client import ApiClient, ApiError, LoggedOut  # noqa: E402

API_URL = os.environ.get("LEGALMIND_API_URL", "http://127.0.0.1:8000")
FILE_TYPES = ["pdf", "docx", "txt", "png", "jpg", "jpeg", "tif", "tiff", "webp", "bmp"]
STATUS = {"ready": "✅ Ready", "processing": "⏳ Processing", "failed": "⚠️ Failed"}
MODES = {
    "Hybrid with reranking": "hybrid_rrf_rerank",
    "Hybrid (RRF)": "hybrid_rrf",
    "Hybrid (weighted)": "hybrid_weighted",
    "Meaning only (vectors)": "dense",
    "Keywords only (BM25)": "bm25",
}


KINDS = {"PDF": "pdf", "Word": "docx", "Image": "image", "Text": "text"}


def api() -> ApiClient:
    if "api" not in st.session_state:
        st.session_state.api = ApiClient(API_URL)
    return st.session_state.api


def safe(text: str) -> str:
    """Model text as Markdown, without images (they can leak data) or accidental formulas."""
    return re.sub(r"!\s*\[", "[", text).replace("$", "\\$")


def read_aloud(text: str) -> None:
    """The browser's own voice reads the answer, so no text is sent to another service."""
    plain = re.sub(r"\[S\d+\]|https?://\S+|[*#`>|]|-{3,}", " ", text)
    # "<" is escaped, so the text can never close the script.
    spoken = json.dumps(re.sub(r"\s+", " ", plain).strip()).replace("<", "\\u003c")
    components.html(
        f"""<button id="b" style="font:14px sans-serif;padding:4px 10px;border-radius:8px;
        border:1px solid #8888;background:transparent;color:#888;cursor:pointer">Read aloud</button>
        <script>
        const button = document.getElementById("b"), voice = window.speechSynthesis;
        const reset = () => button.textContent = "Read aloud";
        button.onclick = () => {{
          if (voice.speaking) {{ voice.cancel(); reset(); return; }}
          // Short parts, because some browsers stop in the middle of a long text.
          const parts = {spoken}.split(/(?<=[.!?])\\s+/);
          parts.forEach((part, i) => {{
            const speech = new SpeechSynthesisUtterance(part);
            if (i === parts.length - 1) speech.onend = reset;
            voice.speak(speech);
          }});
          button.textContent = "Stop";
        }};
        window.addEventListener("pagehide", () => voice.cancel());
        </script>""",
        height=36,
    )


def pages(item: dict[str, Any]) -> str:
    start, end = item["page_start"], item["page_end"]
    return f"page {start}" if start == end else f"pages {start}–{end}"


def show_error(error: ApiError) -> None:
    reference = f"\n\nReference: `{error.request_id}`" if error.request_id else ""
    st.error(f"{error}{reference}")


def show_answer(answer: dict[str, Any]) -> None:
    st.markdown(safe(answer["content"]))
    show_details(answer)


def show_details(answer: dict[str, Any]) -> None:
    for note in answer.get("notes", []):
        st.caption(f"ℹ️ {safe(note)}")
    if answer.get("used_fallback"):
        st.caption(f"The main model was unavailable, so {answer['model']} answered.")
    if answer.get("citations"):
        with st.expander(f"Sources ({len(answer['citations'])})"):
            for source in answer["citations"]:
                if source.get("url"):
                    st.markdown(f"**{source['marker']}** · Web page")
                    st.link_button(source["filename"], source["url"])
                else:
                    st.markdown(
                        f"**{source['marker']}** · {safe(source['filename'])}, {pages(source)}"
                    )
                st.text(source["text"])


# Log in


def login_page() -> None:
    _, middle, _ = st.columns([1, 2, 1])
    with middle:
        st.title("LegalMind AI")
        st.write("Ask questions about your legal documents and see the page behind every answer.")
        choice = st.segmented_control(
            "Account", ["Log in", "Create account"], default="Log in", label_visibility="collapsed"
        )
        creating = choice == "Create account"
        with st.form("login"):
            email = st.text_input("Email", autocomplete="email")
            password = st.text_input(
                "Password",
                type="password",
                help="At least 10 characters." if creating else None,
                autocomplete="new-password" if creating else "current-password",
            )
            if st.form_submit_button(choice or "Log in", type="primary", width="stretch"):
                try:
                    if creating:
                        api().register(email, password)
                    else:
                        api().login(email, password)
                except ApiError as error:
                    show_error(error)
                    return
                st.session_state.email = email.strip().lower()
                st.rerun()


# Chat


def open_conversation(conversation_id: str | None) -> None:
    st.session_state.conversation = conversation_id
    st.session_state.messages = (
        api().call("GET", f"/conversations/{conversation_id}") if conversation_id else []
    )
    st.session_state.approval = None


def answer_question(question: str, document_ids: list[str], web: bool) -> None:
    """Show the answer while it is written, then keep the checked version."""
    body: dict[str, Any] = {"question": question, "document_ids": document_ids, "web": web}
    if st.session_state.conversation:
        body["conversation_id"] = st.session_state.conversation
    with st.chat_message("user"):
        st.markdown(safe(question))
    with st.chat_message("assistant"):
        status, place, text = st.status("Thinking"), st.empty(), ""
        try:
            for event, data in api().stream("/chat/stream", body):
                if event == "status":
                    status.update(label=data["text"])
                elif event == "token":
                    text += data["text"]
                    place.markdown(safe(text))
                elif event == "done":
                    st.session_state.conversation = data["conversation_id"]
                    st.session_state.approval = data["approval_id"]
                    st.session_state.messages += [
                        {"role": "user", "content": question},
                        {"role": "assistant", **data},
                    ]
        except ApiError as error:
            status.update(label="Not finished", state="error")
            show_error(error)
            return
    st.rerun()


def decide(approved: bool) -> None:
    try:
        path = f"/chat/approvals/{st.session_state.approval}"
        result = api().call("POST", path, json={"approved": approved})
        st.session_state.messages.append({"role": "assistant", **result})
    finally:
        st.session_state.approval = None


def ask_by_voice() -> str | None:
    """Returns a question once the user has checked what was heard."""
    with st.expander("Ask by voice"):
        audio = st.audio_input("Record your question", label_visibility="collapsed")
        if audio is None:
            return None
        if st.session_state.get("heard_id") != audio.file_id:
            try:
                files = {"file": ("question.wav", audio.getvalue())}
                heard = api().call("POST", "/transcriptions", files=files)["text"]
            except LoggedOut:
                raise
            except ApiError as error:
                show_error(error)
                return None
            st.session_state.heard_id, st.session_state.heard = audio.file_id, heard
        with st.form("voice", clear_on_submit=True):
            text = st.text_area("Check the text, then send it", key="heard", max_chars=4000)
            return text.strip() or None if st.form_submit_button("Send") else None


def chat_page(ready: list[dict[str, Any]]) -> None:
    names = {document["id"]: document["filename"] for document in ready}
    chosen = st.multiselect(
        "Documents to use",
        list(names),
        format_func=lambda key: names.get(key, "Deleted"),
        placeholder="All documents",
        key="chosen",
    )
    web = st.toggle(
        "Search the web too",
        key="web",
        help="For public information such as current law. Your documents are not sent, but the "
        "search words are. They are shown under the answer.",
    )
    if not ready:
        st.info("Add a document in the Library to start asking questions.")
    for number, message in enumerate(st.session_state.messages, 1):
        with st.chat_message(message["role"]):
            show_answer(message)
            if message["role"] == "assistant" and number == len(st.session_state.messages):
                read_aloud(message["content"])
    if st.session_state.approval:
        st.warning("This cannot be undone. Do you want to go ahead?")
        yes, no, _ = st.columns([2, 1, 3])
        if yes.button("Delete permanently", type="primary"):
            decide(True)
            st.rerun()
        if no.button("Cancel"):
            decide(False)
            st.rerun()
    spoken = ask_by_voice()
    question = st.chat_input(
        "Ask about your documents, or say: compare a.pdf and b.pdf",
        disabled=bool(st.session_state.approval),
        max_chars=4000,
    )
    if question or spoken:
        answer_question(question or spoken or "", chosen, web)


# Library


def upload() -> None:
    files = st.file_uploader(
        "Add documents", type=FILE_TYPES, accept_multiple_files=True, key="uploads"
    )
    # Streamlit runs this again on every click, so each file is sent once.
    sent = st.session_state.setdefault("sent", set())
    for file in files or []:
        if file.file_id in sent:
            continue
        sent.add(file.file_id)
        try:
            api().call("POST", "/documents", files={"file": (file.name, file.getvalue())})
        except LoggedOut:
            raise
        except ApiError as error:
            st.error(f"{file.name}: {error}")


@st.fragment(run_every=3)
def wait_for_processing() -> None:
    """Checks in the background and refreshes the page once something has finished."""
    st.caption("Processing. This page updates by itself.")
    rows = api().call("GET", "/documents")
    if not any(row["status"] == "processing" for row in rows):
        st.rerun(scope="app")


@st.dialog("Delete document")
def confirm_delete(document: dict[str, Any]) -> None:
    st.write(f"Permanently delete **{safe(document['filename'])}**? This cannot be undone.")
    if st.button("Delete permanently", type="primary"):
        api().call("DELETE", f"/documents/{document['id']}")
        st.rerun()


def library_page() -> None:
    upload()
    documents = api().call("GET", "/documents")
    if any(document["status"] == "processing" for document in documents):
        wait_for_processing()
    if not documents:
        st.info("Your library is empty. Add a PDF, DOCX, TXT or image above.")
    for document in documents:
        with st.container(border=True):
            name, status, action = st.columns([4, 2, 2], vertical_alignment="center")
            details = [f"{max(1, document['size'] // 1024):,} KB"]
            if document["pages"]:
                details.append(f"{document['pages']} page{'s' if document['pages'] > 1 else ''}")
            if document["ocr_pages"]:
                details.append(f"{document['ocr_pages']} read by text recognition")
            name.markdown(f"**{safe(document['filename'])}**")
            name.caption(" · ".join(details))
            status.write(STATUS[document["status"]])
            if action.button("Delete", key=f"delete-{document['id']}"):
                confirm_delete(document)
            for note in [document["error"], *document["warnings"]]:
                if note:
                    st.caption(f"⚠️ {safe(note)}")


# Tools


def tools_page(ready: list[dict[str, Any]]) -> None:
    if not ready:
        st.info("Add a document in the Library first.")
        return
    names = {document["id"]: document["filename"] for document in ready}
    task = st.selectbox("Task", ["Summarise", "Contract review", "Extract facts", "Compare two"])
    with st.form("tool"):
        first = st.selectbox("Document", list(names), format_func=names.get)
        second = query = None
        if task == "Compare two":
            second = st.selectbox(
                "Compare with", list(names), index=min(1, len(names) - 1), format_func=names.get
            )
        if task == "Extract facts":
            query = st.text_input("What to extract", "Dates, parties and amounts")
        run = st.form_submit_button("Run", type="primary")
    if not run:
        return
    if task == "Compare two" and first == second:
        st.warning("Choose two different documents.")
        return
    requests = {
        "Summarise": ("/summaries", {"document_id": first}),
        "Contract review": ("/contract-reviews", {"document_id": first}),
        "Extract facts": ("/extractions", {"document_id": first, "query": query}),
        "Compare two": ("/comparisons", {"document_ids": [first, second]}),
    }
    path, body = requests[task]
    with st.spinner("Reading the document"):
        show_answer(api().call("POST", path, json=body))


# Search


def search_page() -> None:
    st.caption("See what each search stage finds. This does not use the AI model.")
    with st.form("search"):
        query = st.text_input("Search")
        mode = st.selectbox("Method", list(MODES))
        types = st.multiselect("File types", list(KINDS), placeholder="All types")
        after = st.date_input("Uploaded on or after", value=None)
        run = st.form_submit_button("Search", type="primary")
    if not run or not query.strip():
        return
    body: dict[str, Any] = {"query": query, "mode": MODES[mode], "top_k": 10}
    body["file_types"] = [KINDS[kind] for kind in types]
    if after:
        body["uploaded_after"] = f"{after}T00:00:00Z"
    result = api().call("POST", "/retrieval/diagnose", json=body)
    if result["skipped"]:
        st.warning(f"These stages failed and were skipped: {', '.join(result['skipped'])}")
    timings = " · ".join(f"{k} {v * 1000:.0f} ms" for k, v in result["seconds"].items())
    st.caption(timings)
    if not result["chunks"]:
        st.info("Nothing was found.")
    for number, chunk in enumerate(result["chunks"], 1):
        with st.container(border=True):
            st.markdown(f"**{number}. {safe(chunk['filename'])}**, {pages(chunk)}")
            st.text(chunk["text"])
            st.caption(" · ".join(f"{k} {v:.3f}" for k, v in chunk["stages"].items()))


# Page frame


def sidebar() -> str:
    with st.sidebar:
        st.header("LegalMind AI")
        page = st.radio(
            "Page", ["Chat", "Library", "Tools", "Search"], label_visibility="collapsed"
        )
        if st.button("New conversation", width="stretch"):
            open_conversation(None)
        for row in api().call("GET", "/conversations"):
            title, remove = st.columns([5, 1])
            current = row["id"] == st.session_state.conversation
            if title.button(
                row["title"],
                key=f"open-{row['id']}",
                type="primary" if current else "tertiary",
                width="stretch",
            ):
                open_conversation(row["id"])
            if remove.button("✕", key=f"remove-{row['id']}", type="tertiary", help="Delete"):
                api().call("DELETE", f"/conversations/{row['id']}")
                if current:
                    open_conversation(None)
                st.rerun()
        st.divider()
        st.text(st.session_state.email)
        if st.button("Log out"):
            api().logout()
            st.session_state.clear()
            st.rerun()
        st.caption("LegalMind explains documents. It is not legal advice.")
    return page


def main() -> None:
    st.set_page_config(page_title="LegalMind AI", page_icon="⚖️", layout="wide")
    if "email" not in st.session_state:
        login_page()
        return
    st.session_state.setdefault("conversation", None)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("approval", None)
    try:
        page = sidebar()
        if page == "Library":
            library_page()
        elif page == "Search":
            search_page()
        else:
            documents = api().call("GET", "/documents")
            ready = [document for document in documents if document["status"] == "ready"]
            if page == "Chat":
                chat_page(ready)
            else:
                tools_page(ready)
    except LoggedOut:
        st.session_state.clear()
        st.rerun()
    except ApiError as error:
        show_error(error)


if __name__ == "__main__":
    main()
