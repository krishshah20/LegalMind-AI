"""CUAD: real contracts in which lawyers marked the answer to each question.

Hendrycks et al., 2021, https://www.atticusprojectai.org/cuad, licensed CC BY 4.0.
It is downloaded when needed and not stored in this repository.
"""

import io
import json
import random
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

URL = "https://github.com/TheAtticusProject/cuad/raw/main/data.zip"
FOLDER = Path("data/cuad")


@dataclass(frozen=True)
class Question:
    topic: str
    text: str
    spans: list[tuple[int, int]]  # positions of the marked answers


@dataclass(frozen=True)
class Contract:
    name: str
    text: str
    questions: list[Question]
    unanswered: list[Question]  # lawyers found no answer in this contract


def load(contracts: int, max_characters: int = 60_000, seed: int = 7) -> list[Contract]:
    """A fixed random sample of the test set. Questions without an answer are kept apart."""
    path = FOLDER / "test.json"
    if not path.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=60) as response:  # noqa: S310
            archive = zipfile.ZipFile(io.BytesIO(response.read()))
        path.write_bytes(archive.read("test.json"))
    rows = json.loads(path.read_text(encoding="utf-8"))["data"]
    usable = [row for row in rows if len(row["paragraphs"][0]["context"]) <= max_characters]
    sample = random.Random(seed).sample(usable, min(contracts, len(usable)))
    return [_contract(row) for row in sample]


def _contract(row: dict) -> Contract:
    paragraph = row["paragraphs"][0]
    questions, unanswered = [], []
    for item in paragraph["qas"]:
        spans = {(a["answer_start"], a["answer_start"] + len(a["text"])) for a in item["answers"]}
        topic = item["id"].rsplit("__", 1)[-1]
        # CUAD's wording is an instruction to annotators followed by the actual question.
        details = item["question"].split("Details:", 1)[-1].strip()
        question = Question(topic, f"{topic}: {details}", sorted(spans))
        (questions if spans else unanswered).append(question)
    return Contract(row["title"], paragraph["context"], questions, unanswered)
