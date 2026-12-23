"""Web search through a hosted model with a browser tool. Optional, and off unless a chat asks for it.

Only pages that were really opened are returned, so an answer can cite text that exists.
"""

import logging
import re
from typing import Any
from urllib.parse import urlsplit

from legalmind.config import Settings
from legalmind.errors import ConfigurationError, NotFoundError
from legalmind.llm import parse_route
from legalmind.llm.openai_compatible import OpenAICompatibleProvider
from legalmind.retrieval.models import Reranker
from legalmind.retrieval.retrievers import tokenize

logger = logging.getLogger(__name__)

MAX_PAGES = 2
PART_SIZE = 1200
PART_OVERLAP = 200  # so a clause is not cut in half
PARTS_PER_PAGE = 6
MAX_RERANKED = 20  # parts per page, because the reranker is slow
INSTRUCTIONS = (
    "Search the web for the question below. Open the one or two best pages, official ones first, "
    "then answer in one sentence.\n\nQuestion: "
)


class WebSearch:
    def __init__(self, settings: Settings, reranker: Reranker):
        self._settings = settings
        self._reranker = reranker

    @property
    def available(self) -> bool:
        route = self._settings.web_search_route
        return bool(route and parse_route(self._settings, route, "WEB_SEARCH_ROUTE")[2])

    def search(self, query: str) -> list[dict[str, Any]]:
        if not self.available:
            raise ConfigurationError("Web search is turned off.")
        name, model, key, url = parse_route(
            self._settings, self._settings.web_search_route, "WEB_SEARCH_ROUTE"
        )
        provider = OpenAICompatibleProvider(name, key, url, self._settings.llm_timeout_seconds)
        opened = provider.browse(model, INSTRUCTIONS + query)
        sources: dict[str, dict[str, Any]] = {}
        for page in opened:
            address, text = page["url"], _clean(page["content"], page["url"])
            if urlsplit(address).scheme in ("http", "https") and len(text) > 100:
                sources.setdefault(address, _source(address, text, self._best(text, query)))
        if not sources:
            raise NotFoundError("The web search opened no readable page. Try other words.")
        return list(sources.values())[:MAX_PAGES]

    def _best(self, text: str, query: str) -> str:
        """The parts of a page that answer the query best, in page order."""
        step = PART_SIZE - PART_OVERLAP
        parts = [text[start : start + PART_SIZE] for start in range(0, len(text), step)]
        wanted = set(tokenize(query))
        likely = sorted(range(len(parts)), key=lambda i: -len(wanted & set(tokenize(parts[i]))))
        likely = likely[:MAX_RERANKED]
        try:
            # Taking turns between both orders found more marked answers in long contracts than
            # either one alone. Shared words can prefer a table of contents to the text itself.
            scores = dict(
                zip(likely, self._reranker.score(query, [parts[i] for i in likely]), strict=True)
            )
            reranked = sorted(likely, key=lambda i: -scores[i])
            pairs = zip(likely, reranked, strict=True)
            likely = list(dict.fromkeys(i for pair in pairs for i in pair))
        except Exception:
            logger.warning("Reranker failed, choosing web text by shared words", exc_info=True)
        return "\n[...]\n".join(parts[i] for i in sorted(likely[:PARTS_PER_PAGE]))


def _clean(content: str, address: str) -> str:
    """Drop the browser tool's line numbers, and the address it repeats above the page."""
    lines = [re.sub(r"^L\d+: ?", "", line) for line in content.splitlines()]
    text = "\n".join(lines).strip()
    # A long address is wrapped, so spaces and line breaks inside it are ignored.
    header = r"\s*".join(map(re.escape, f"URL:{address}"))
    return re.sub(rf"^{header}", "", text).strip()


def _source(address: str, text: str, chosen: str) -> dict[str, Any]:
    title = next((line.strip("# ") for line in text.splitlines() if re.search(r"\w", line)), "")
    return {
        "parent_id": address,
        "document_id": "",
        "filename": f"{title[:100]} ({urlsplit(address).hostname})",
        "page_start": 0,
        "page_end": 0,
        "text": chosen,
        "url": address,
    }
