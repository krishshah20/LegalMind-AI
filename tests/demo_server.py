"""The real API with an in-memory database and a scripted AI, for trying the interface.

    python -m tests.demo_server

Search, reranking and OCR are real. Answers are canned, so they say nothing about quality.
"""

import re
import tempfile
import time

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
    tool = "legal_qa" if labels else "indian_law"
    for word, candidate in (
        ("delete", "delete_document"),
        ("compare", "compare"),
        ("summar", "summarise"),
    ):
        if word in question.lower():
            tool = candidate
    step = {"tool": tool, "query": question, "documents": named, "depends_on": []}
    return {"standalone_question": question, "reply": "", "steps": [step]}


DELAY = 1.5  # seconds, so that loading states can be seen
LONG = """## Short answer
Either party may end the lease with **60 days written notice** [S1]. No reason is needed.

## How notice is given
- It must be in writing and is given when it is delivered [S1].
- Rent stays due for the whole notice period [S2].

## What happens at the end
1. The tenant returns the keys and leaves the premises clean [S1].
2. The landlord returns the deposit, after deductions for damage [S2].

> Either party may end this lease with 60 days written notice.

The documents do not say what happens if a notice is given late."""

TABLE = """| Topic | lease.pdf | nda.pdf | Difference |
|---|---|---|---|
| Notice | 60 days, in writing [S1] | 30 days, in writing [S2] | The lease needs twice as long |
| Governing law | Gujarat [S1] | Maharashtra [S2] | Different states |
| Payment | 1200 dollars each month [S1] | Not found | Only the lease has payments |

**Most important:** the notice periods differ, so ending both on one day needs two dates [S1][S2]."""


def write(prompt: str) -> str:
    time.sleep(DELAY)
    if "Compare two legal documents" in prompt:
        return TABLE
    if "short notes" in prompt:
        return "A lease of a flat for 24 months. The rent is 1200 dollars each month [S1]."
    return LONG


REPLIES = {
    "Plan": plan,
    "Clauses": {
        "clauses": [
            {
                "clause_type": "termination",
                "meaning": "Either side can end the lease with 60 days notice.",
                "quote": "Either party may end this lease with 60 days written notice.",
                "source": 1,
            }
        ]
    },
    "Risks": {
        "risks": [
            {
                "title": "No protection against early termination",
                "severity": "medium",
                "reason": "The tenant can lose the flat with 60 days notice.",
                "suggestion": "Ask for a longer notice period.",
                "quote": "60 days written notice",
                "source": 1,
            }
        ]
    },
    "ExtractedFields": {
        "fields": [{"label": "Rent", "value": "1200 dollars", "quote": "1200 dollars", "source": 1}]
    },
    "text": write,
}


def main(port: int = 8000) -> None:
    ai = FakeAI()
    ai.replies = REPLIES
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
