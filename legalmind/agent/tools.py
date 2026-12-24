"""The agent's tools. Each one returns text and the passages that support it."""

import logging
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass
from functools import partial
from typing import Any, TypeVar

from pydantic import BaseModel

from legalmind.agent import prompts
from legalmind.agent.schemas import (
    Clause,
    Clauses,
    ExtractedFields,
    Risks,
    SearchQueries,
    ToolName,
    ToolOutput,
)
from legalmind.config import Settings
from legalmind.errors import RequestError
from legalmind.languages import Language, instruction, say
from legalmind.law.book import PREPARED, LawBook
from legalmind.library import Library
from legalmind.llm.base import Message
from legalmind.llm.gateway import LLMGateway, estimate_tokens
from legalmind.retrieval.models import Passage
from legalmind.retrieval.pipeline import RetrievalPipeline
from legalmind.websearch import WebSearch

logger = logging.getLogger(__name__)

M = TypeVar("M", bound=BaseModel)
RESEARCH_QUERIES = 3
LAW_NOTE = f"General information, not legal advice. It comes from short summaries prepared on {PREPARED}, not from the official text."
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class ToolRequest:
    user_id: str
    query: str
    document_ids: list[str]
    style: str = ""  # how to write for this reader
    language: Language = "en"


def ask(system: str, user: str, style: str = "", language: Language = "en") -> list[Message]:
    system = "\n".join(filter(None, [system, style, instruction(language)]))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _table(columns: list[str], rows: list[str], language: Language) -> str:
    names = " | ".join(say(column, language) for column in columns)
    return "\n".join([f"| {names} |", "|" + "---|" * len(columns), *rows])


def format_sources(numbered: Sequence[tuple[int, dict[str, Any]]]) -> str:
    """Delimits document text, and stops it from closing its own delimiter."""
    blocks = []
    for number, source in numbered:
        text = re.sub(r"<(/?source)", r"&lt;\1", source["text"], flags=re.IGNORECASE)
        name = source["filename"].replace('"', "'")
        place = f'pages="{pages(source)}"'
        if source.get("url"):
            place = 'type="summary of Indian law"' if source.get("law") else 'type="web page"'
        blocks.append(f'<source id="S{number}" file="{name}" {place}>\n{text}\n</source>')
    return "\n\n".join(blocks)


def pages(source: dict[str, Any]) -> str:
    start, end = source["page_start"], source["page_end"]
    return str(start) if start == end else f"{start}-{end}"


def as_source(passage: Passage) -> dict[str, Any]:
    return asdict(passage)


def _plain(text: str) -> str:
    text = text.translate(str.maketrans("“”‘’–—", "\"\"''--"))
    return re.sub(r"\s+", " ", text).strip(" .\"'").lower()


def find_quote(quote: str, source: int, numbered: Sequence[tuple[int, dict[str, Any]]]) -> int:
    """The number of the source that really contains the quote, or 0."""
    wanted = _plain(quote)
    if len(wanted) < 3:
        return 0
    for number, candidate in sorted(numbered, key=lambda item: item[0] != source):
        if wanted in _plain(candidate["text"]):
            return number
    return 0


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


class Toolbox:
    def __init__(
        self,
        library: Library,
        retrieval: RetrievalPipeline,
        llm: LLMGateway,
        web: WebSearch,
        law: LawBook,
        settings: Settings,
    ):
        self._library = library
        self._retrieval = retrieval
        self._llm = llm
        self.web = web
        self._law = law
        self._settings = settings
        self._tools: dict[ToolName, Callable[[ToolRequest], ToolOutput]] = {
            "legal_qa": self.legal_qa,
            "cross_document_search": self.cross_document_search,
            "legal_research": self.legal_research,
            "indian_law": self.indian_law,
            "web_search": self.web_search,
            "summarise": self.summarise,
            "compare": self.compare,
            "extract": self.extract,
            "identify_clauses": self.identify_clauses,
            "identify_risks": self.identify_risks,
            "analyse_contract": self.analyse_contract,
            "delete_document": self.delete_document,
        }

    def run(self, tool: ToolName, request: ToolRequest) -> ToolOutput:
        return self._tools[tool](request)

    # Search tools return passages only. The answer is written afterwards.

    def legal_qa(self, request: ToolRequest) -> ToolOutput:
        scope = self._library.scope(request.user_id, request.document_ids)
        result = self._retrieval.retrieve(request.query, scope)
        return ToolOutput(
            sources=[as_source(passage) for passage in result.passages],
            notes=[f"Search ran without its {name} stage." for name in result.diagnostics.skipped],
        )

    def cross_document_search(self, request: ToolRequest) -> ToolOutput:
        """Searches widely and keeps the best two passages per document."""
        scope = self._library.scope(request.user_id, request.document_ids)
        result = self._retrieval.retrieve(
            request.query, scope, top_k=self._settings.candidate_count
        )
        kept: dict[str, list[Passage]] = {}
        for passage in result.passages:
            group = kept.setdefault(passage.document_id, [])
            if len(group) < 2:
                group.append(passage)
        return ToolOutput(sources=[as_source(p) for group in kept.values() for p in group])

    def legal_research(self, request: ToolRequest) -> ToolOutput:
        """Searches from several angles and merges what is found."""
        queries = self._llm.structured(
            ask(prompts.RESEARCH.format(count=RESEARCH_QUERIES), request.query), SearchQueries
        ).queries[:RESEARCH_QUERIES]
        scope = self._library.scope(request.user_id, request.document_ids)
        found = [
            self._retrieval.retrieve(query, scope, top_k=3).passages
            for query in [request.query, *queries]
        ]
        unique: dict[str, Passage] = {}
        for rank in range(max(map(len, found), default=0)):
            for passages in found:
                if rank < len(passages):
                    unique.setdefault(passages[rank].parent_id, passages[rank])
        return ToolOutput(sources=[as_source(passage) for passage in unique.values()])

    def indian_law(self, request: ToolRequest) -> ToolOutput:
        """Sections of Indian law, from short summaries that name their source."""
        return ToolOutput(
            sources=self._law.search(request.query), notes=[say(LAW_NOTE, request.language)]
        )

    def web_search(self, request: ToolRequest) -> ToolOutput:
        """Never sees the documents. The query is shown, so the user knows what was sent out."""
        return ToolOutput(
            sources=self.web.search(request.query), notes=[f"Searched the web for: {request.query}"]
        )

    # Whole-document tools

    def summarise(self, request: ToolRequest) -> ToolOutput:
        sources, notes = self._sections(request)
        batches = self._batches(sources, notes)
        # A short document is summarised in one go, so its notes are already the final text.
        whole = len(batches) == 1
        style, language = (request.style, request.language) if whole else ("", "en")
        parts = [
            self._llm.complete(
                ask(prompts.SUMMARY_NOTES, format_sources(batch), style, language),
                english=request.language == "en",
            ).text
            for batch in batches
        ]
        while len(parts) > 1:
            parts = [
                self._llm.complete(
                    ask(prompts.SUMMARY_MERGE, "\n\n".join(group), request.style, request.language),
                    english=request.language == "en",
                ).text
                for group in self._groups(parts)
            ]
        return ToolOutput(text=parts[0], sources=sources, notes=notes)

    def extract(self, request: ToolRequest) -> ToolOutput:
        sources, notes = self._sections(request)
        rows, seen = [], set()
        for batch, found in self._read(sources, notes, prompts.EXTRACT, ExtractedFields, request):
            for item in found.fields:
                number = self._verified(item.quote, item.source, batch, notes)
                key = (_plain(item.label), _plain(item.value))
                if number and key not in seen:
                    seen.add(key)
                    rows.append(f"| {_cell(item.label)} | {_cell(item.value)} | [S{number}] |")
        text = say("Nothing matching this request was found.", request.language)
        if rows:
            text = _table(["Item", "Value", "Source"], rows, request.language)
        return ToolOutput(text=text, sources=sources, notes=notes)

    def identify_clauses(self, request: ToolRequest) -> ToolOutput:
        sources, notes = self._sections(request)
        rows = [
            f"| {clause.clause_type.replace('_', ' ')} | {_cell(clause.meaning)} "
            f"| “{_cell(clause.quote)}” | [S{number}] |"
            for number, clause in self._clauses(sources, notes, request)
        ]
        text = say("No clauses were found.", request.language)
        if rows:
            text = _table(["Clause", "Meaning", "Text", "Source"], sorted(rows), request.language)
        return ToolOutput(text=text, sources=sources, notes=notes)

    def identify_risks(self, request: ToolRequest) -> ToolOutput:
        sources, notes = self._sections(request)
        found = []
        for batch, reply in self._read(sources, notes, prompts.RISKS, Risks, request):
            for risk in reply.risks:
                number = self._verified(risk.quote, risk.source, batch, notes)
                if number:
                    found.append((SEVERITY_ORDER[risk.severity], number, risk))
        found.sort(key=lambda item: item[:2])
        word = partial(say, language=request.language)
        lines = [
            f"- **{word(risk.severity.title())}: {risk.title}** [S{number}]\n"
            f"  - {word('Why')}: {risk.reason}\n  - {word('Text')}: “{risk.quote}”\n"
            f"  - {word('Consider')}: {risk.suggestion}"
            for _, number, risk in found
        ]
        text = "\n".join(lines) or word("No risky terms were identified in the text.")
        return ToolOutput(text=text, sources=sources, notes=notes)

    def compare(self, request: ToolRequest) -> ToolOutput:
        """Compares clause by clause, so long documents never have to fit in one prompt."""
        if len(request.document_ids) != 2:
            raise RequestError("Name exactly two documents to compare.")
        sources: list[dict[str, Any]] = []
        notes: list[str] = []
        blocks = []
        for document_id in request.document_ids:
            part, more = self._sections(ToolRequest(request.user_id, request.query, [document_id]))
            offset = len(sources)
            sources += part
            notes += more
            clauses = self._clauses(part, notes, request, offset)
            lines = [
                f"- {clause.clause_type}: {clause.meaning} “{clause.quote}” [S{number}]"
                for number, clause in sorted(clauses, key=lambda item: item[1].clause_type)
            ]
            blocks.append(f"Document: {part[0]['filename']}\n" + ("\n".join(lines) or "None"))
        user = f"Request: {request.query}\n\n" + "\n\n".join(blocks)
        messages = ask(prompts.COMPARE, user, request.style, request.language)
        text = self._llm.complete(messages, english=request.language == "en").text
        return ToolOutput(text=text, sources=sources, notes=notes)

    def analyse_contract(self, request: ToolRequest) -> ToolOutput:
        facts = ToolRequest(
            request.user_id,
            "Parties, effective date, term, renewal, notice periods, fees, liability cap, "
            "governing law",
            request.document_ids,
            language=request.language,
        )
        # All three read the same sections, so their source numbers agree.
        parts = [
            ("Key facts", self.extract(facts)),
            ("Risks", self.identify_risks(request)),
            ("Clauses", self.identify_clauses(request)),
        ]
        return ToolOutput(
            text="\n\n".join(
                f"### {say(title, request.language)}\n\n{output.text}" for title, output in parts
            ),
            sources=parts[0][1].sources,
            notes=list(dict.fromkeys(note for _, output in parts for note in output.notes)),
        )

    def delete_document(self, request: ToolRequest) -> ToolOutput:
        if not request.document_ids:
            raise RequestError("Name the document to delete.")
        names = []
        for document_id in request.document_ids:
            names.append(self._library.get(request.user_id, document_id)["filename"])
            self._library.delete(request.user_id, document_id)
        return ToolOutput(text=f"Deleted {', '.join(names)}.")

    # Shared steps

    def _sections(self, request: ToolRequest) -> tuple[list[dict[str, Any]], list[str]]:
        scope = self._library.scope(request.user_id, request.document_ids)
        ids = request.document_ids or list(scope.document_ids)
        sources = [
            as_source(passage)
            for document_id in ids
            for passage in self._library.sections(request.user_id, document_id)
        ]
        if not sources:
            raise RequestError("Upload a document first, then ask again.")
        return sources, []

    def _batches(
        self, sources: list[dict[str, Any]], notes: list[str], offset: int = 0
    ) -> list[list[tuple[int, dict[str, Any]]]]:
        batches: list[list[tuple[int, dict[str, Any]]]] = [[]]
        used = 0
        for number, source in enumerate(sources, offset + 1):
            size = estimate_tokens(source["text"])
            if batches[-1] and used + size > self._settings.tool_batch_tokens:
                batches.append([])
                used = 0
            batches[-1].append((number, source))
            used += size
        limit = self._settings.max_tool_batches
        if len(batches) > limit:
            last = batches[limit - 1][-1][1]
            notes.append(
                f"This is long, so only the text up to page {last['page_end']} of "
                f"{last['filename']} was read."
            )
        return batches[:limit]

    def _groups(self, parts: list[str]) -> list[list[str]]:
        """At least two notes per group, so merging always finishes."""
        groups: list[list[str]] = [[]]
        for part in parts:
            size = sum(map(estimate_tokens, groups[-1])) + estimate_tokens(part)
            if len(groups[-1]) >= 2 and size > self._settings.tool_batch_tokens:
                groups.append([])
            groups[-1].append(part)
        return groups

    def _read(
        self,
        sources: list[dict[str, Any]],
        notes: list[str],
        prompt: str,
        schema: type[M],
        request: ToolRequest,
        offset: int = 0,
    ) -> Iterator[tuple[list[tuple[int, dict[str, Any]]], M]]:
        for batch in self._batches(sources, notes, offset):
            user = f"Request: {request.query}\n\n{format_sources(batch)}"
            messages = ask(prompt, user, language=request.language)
            yield batch, self._llm.structured(messages, schema, english=request.language == "en")

    def _clauses(
        self,
        sources: list[dict[str, Any]],
        notes: list[str],
        request: ToolRequest,
        offset: int = 0,
    ) -> list[tuple[int, Clause]]:
        found = []
        for batch, reply in self._read(sources, notes, prompts.CLAUSES, Clauses, request, offset):
            for clause in reply.clauses:
                number = self._verified(clause.quote, clause.source, batch, notes)
                if number:
                    found.append((number, clause))
        return found

    @staticmethod
    def _verified(
        quote: str, source: int, batch: list[tuple[int, dict[str, Any]]], notes: list[str]
    ) -> int:
        """Drop anything whose quote is not in the document."""
        number = find_quote(quote, source, batch)
        note = "Some items were left out because their quotes did not match the document."
        if not number and note not in notes:
            logger.info("Dropped an item with an unverified quote")
            notes.append(note)
        return number
