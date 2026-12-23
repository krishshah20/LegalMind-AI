"""Web search through a hosted model with a browser tool. Optional, and off unless a chat asks for it.

Only pages that were really opened are returned, so an answer can cite text that exists.
"""

import re
from typing import Any
from urllib.parse import urlsplit

from legalmind.config import Settings
from legalmind.errors import ConfigurationError, NotFoundError
from legalmind.llm import parse_route
from legalmind.llm.openai_compatible import OpenAICompatibleProvider
from legalmind.retrieval.retrievers import tokenize

MAX_PAGES = 3
PART_SIZE = 1500
PARTS_PER_PAGE = 2
INSTRUCTIONS = (
    "Search the web for the question below. Open the one or two best pages, official ones first, "
    "then answer in one sentence.\n\nQuestion: "
)


class WebSearch:
    def __init__(self, settings: Settings):
        self._settings = settings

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
                sources.setdefault(address, _source(address, text, query))
        if not sources:
            raise NotFoundError("The web search opened no readable page. Try other words.")
        return list(sources.values())[:MAX_PAGES]


def _clean(content: str, address: str) -> str:
    """Drop the browser tool's line numbers, and the address it repeats above the page."""
    lines = [re.sub(r"^L\d+: ?", "", line) for line in content.splitlines()]
    text = "\n".join(lines).strip()
    # A long address is wrapped, so spaces and line breaks inside it are ignored.
    header = r"\s*".join(map(re.escape, f"URL:{address}"))
    return re.sub(rf"^{header}", "", text).strip()


def _source(address: str, text: str, query: str) -> dict[str, Any]:
    """The parts of the page that share the most words with the query, in page order."""
    title = next((line.strip("# ").strip() for line in text.splitlines() if line.strip("# ")), "")
    parts = [text[start : start + PART_SIZE] for start in range(0, len(text), PART_SIZE)]
    wanted = set(tokenize(query))
    best = sorted(range(len(parts)), key=lambda i: -len(wanted & set(tokenize(parts[i]))))
    chosen = "\n[...]\n".join(parts[i] for i in sorted(best[:PARTS_PER_PAGE]))
    return {
        "parent_id": address,
        "document_id": "",
        "filename": f"{title[:100]} ({urlsplit(address).hostname})",
        "page_start": 0,
        "page_end": 0,
        "text": chosen,
        "url": address,
    }
