"""The real API with an in-memory database and a scripted AI, for trying the interface.

    python -m tests.demo_server

Search, reranking and OCR are real. Answers are canned, so they say nothing about quality.
"""

import re
import tempfile

import mongomock
import uvicorn
from langgraph.checkpoint.memory import InMemorySaver

from legalmind.api.app import create_app
from legalmind.config import Settings
from legalmind.services import Services
from tests.fakes import FakeAI


def plan(prompt: str) -> dict:
    question = prompt.rsplit("\n", 1)[-1]
    labels = re.findall(r"^- (D\d+): (.+)$", prompt, re.MULTILINE)
    named = [label for label, name in labels if name.lower() in question.lower()]
    tool = "legal_qa"
    for word, candidate in (
        ("delete", "delete_document"),
        ("compare", "compare"),
        ("summar", "summarise"),
    ):
        if word in question.lower():
            tool = candidate
    step = {"tool": tool, "query": question, "documents": named, "depends_on": []}
    return {"standalone_question": question, "reply": "", "steps": [step]}


def main(port: int = 8000) -> None:
    ai = FakeAI()
    ai.replies = {
        "Plan": plan,
        "Clauses": {"clauses": []},
        "Risks": {"risks": []},
        "ExtractedFields": {"fields": []},
        "text": "This is a canned demo answer that costs $5 or $6 [S1].",
    }
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(
            _env_file=None,
            groq_api_key="demo",
            groq_base_url=ai.url,
            jwt_secret="demo-secret-only-for-this-local-process",
            search_backend="local",
            upload_dir=folder,
        )
        services = Services(
            settings,
            db=mongomock.MongoClient(tz_aware=True)["demo"],
            checkpointer=InMemorySaver(),
        )
        uvicorn.run(create_app(services=services), host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    main()
