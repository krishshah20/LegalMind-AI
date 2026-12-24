"""Finds the sections of Indian law that fit a question.

The summaries are in our own words, prepared on PREPARED from the linked pages, or from a search
engine's summary of them. Most pages are not official, and no lawyer has reviewed the summaries.
A section without any source is left out.
"""

import csv
import logging
import math
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from legalmind.retrieval.models import Embedder
from legalmind.retrieval.retrievers import tokenize

logger = logging.getLogger(__name__)

FILE = Path(__file__).with_name("sections.csv")
PREPARED = "24 December 2026"
FOUND = 8
RANK_CONSTANT = 20


class LawBook:
    def __init__(self, embedder: Embedder):
        with FILE.open(encoding="utf-8", newline="") as file:
            self.rows = list(csv.DictReader(file))
        self._embedder = embedder
        self._words = [
            set(tokenize(f"{row['act']} {row['section']} {row['title']} {row['words']}"))
            for row in self.rows
        ]
        # Rare words say more than common ones, such as "punishment".
        counts = Counter(word for words in self._words for word in words)
        self._weight = {word: math.log(1 + len(self.rows) / n) for word, n in counts.items()}
        self._titles = [set(tokenize(row["title"])) for row in self.rows]
        self._vectors: list[list[float]] | None = None
        self._lock = threading.Lock()

    def search(self, query: str) -> list[dict[str, Any]]:
        """The best matches by meaning and by shared words, merged by rank."""
        wanted = set(tokenize(query))
        shared = [
            sum(self._weight[word] * (2 if word in title else 1) for word in wanted & words)
            for words, title in zip(self._words, self._titles, strict=True)
        ]
        orders = [sorted((i for i, n in enumerate(shared) if n), key=lambda i: -shared[i])]
        try:
            orders.append(self._by_meaning(query))
        except Exception:
            logger.warning("Embedding failed, finding laws by shared words", exc_info=True)
        scores: dict[int, float] = {}
        for order in orders:
            for rank, i in enumerate(order[: FOUND * 2]):
                scores[i] = scores.get(i, 0) + 1 / (RANK_CONSTANT + rank)
        best = sorted(scores, key=lambda i: -scores[i])[:FOUND]
        return [_source(self.rows[i]) for i in best]

    def _by_meaning(self, query: str) -> list[int]:
        with self._lock:
            if self._vectors is None:
                texts = [f"{row['title']}. {row['words']}. {row['text']}" for row in self.rows]
                self._vectors = self._embedder.embed(texts)
        asked = self._embedder.embed([query])[0]
        closeness = [sum(a * b for a, b in zip(asked, one, strict=True)) for one in self._vectors]
        return sorted(range(len(closeness)), key=lambda i: -closeness[i])


def _source(row: dict[str, str]) -> dict[str, Any]:
    name = f"{row['act']}, {row['section']}: {row['title']}"
    return {
        "parent_id": f"law:{row['act']}:{row['section']}",
        "document_id": "",
        "filename": name,
        "page_start": 0,
        "page_end": 0,
        "text": f"{name}. {row['text']}",
        "url": row["url"],
        "law": True,
    }
