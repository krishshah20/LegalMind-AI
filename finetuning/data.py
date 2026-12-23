"""Builds the clause classification data from CUAD (CC BY 4.0).

CUAD's own split is kept, so no contract is in both training and test data. Validation
contracts are taken from the training side.
"""

import io
import json
import random
import re
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

URL = "https://github.com/TheAtticusProject/cuad/raw/main/data.zip"
FOLDER = Path("finetuning/output/data")
LABELS = {
    "Governing Law": "governing law",
    "Anti-Assignment": "assignment",
    "Cap On Liability": "liability cap",
    "License Grant": "license grant",
    "Audit Rights": "audit rights",
    "Termination For Convenience": "termination for convenience",
    "Renewal Term": "renewal",
    "Exclusivity": "exclusivity",
    "Insurance": "insurance",
    "Minimum Commitment": "minimum commitment",
    "Revenue/Profit Sharing": "revenue sharing",
    "Ip Ownership Assignment": "ownership of intellectual property",
    "Non-Compete": "non-compete",
    "Change Of Control": "change of control",
}
MIN_CHARACTERS, MAX_CHARACTERS = 40, 600
TRAIN_PER_LABEL, TEST_PER_LABEL = 120, 40
SEED = 7

Row = dict[str, str]


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARACTERS]


def topic(question_id: str) -> str:
    """`Contract__Audit Rights_2` becomes `Audit Rights`."""
    return re.sub(r"_\d+$", "", question_id.rsplit("__", 1)[-1])


def read(raw: dict) -> list[Row]:
    """Every marked clause that has exactly one topic among all of CUAD's topics."""
    topics: dict[str, set[str]] = defaultdict(set)
    contracts: dict[str, str] = {}
    for contract in raw["data"]:
        for question in contract["paragraphs"][0]["qas"]:
            for answer in question["answers"]:
                text = clean(answer["text"])
                topics[text].add(topic(question["id"]))
                contracts.setdefault(text, contract["title"])
    rows = []
    for text, names in topics.items():
        name = next(iter(names))
        # A clause with two topics has no single right answer.
        if len(names) == 1 and name in LABELS and len(text) >= MIN_CHARACTERS:
            rows.append({"text": text, "label": LABELS[name], "contract": contracts[text]})
    return rows


def limit(rows: list[Row], per_label: int, rng: random.Random) -> list[Row]:
    rows = sorted(rows, key=lambda row: row["text"])
    rng.shuffle(rows)
    seen: Counter[str] = Counter()
    kept = []
    for row in rows:
        seen[row["label"]] += 1
        if seen[row["label"]] <= per_label:
            kept.append(row)
    return kept


def split(train_raw: dict, test_raw: dict) -> dict[str, list[Row]]:
    rng = random.Random(SEED)
    test = read(test_raw)
    known = {row["text"].lower() for row in test}
    pool = [row for row in read(train_raw) if row["text"].lower() not in known]
    contracts = sorted({row["contract"] for row in pool})
    held_out = set(rng.sample(contracts, len(contracts) // 10))
    return {
        "train": limit([r for r in pool if r["contract"] not in held_out], TRAIN_PER_LABEL, rng),
        "validation": limit([r for r in pool if r["contract"] in held_out], TEST_PER_LABEL, rng),
        "test": limit(test, TEST_PER_LABEL, rng),
    }


def load(name: str) -> list[Row]:
    text = (FOLDER / f"{name}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def main() -> None:
    with urllib.request.urlopen(URL, timeout=60) as response:  # noqa: S310
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    raw = [json.loads(archive.read(n)) for n in ("train_separate_questions.json", "test.json")]
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, rows in split(*raw).items():
        lines = "\n".join(json.dumps(row) for row in rows)
        (FOLDER / f"{name}.jsonl").write_text(lines, encoding="utf-8")
        print(name, len(rows), dict(Counter(row["label"] for row in rows)))


if __name__ == "__main__":
    main()
