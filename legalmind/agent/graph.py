"""The agent: plan once, run the plan under code control, then answer with checked citations."""

import logging
import re
from collections.abc import Callable
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pymongo.errors import AutoReconnect, PyMongoError

from legalmind.agent import prompts
from legalmind.agent.schemas import SENSITIVE_TOOLS, Plan, PlanStep, ToolOutput
from legalmind.agent.tools import Toolbox, ToolRequest, ask, format_sources
from legalmind.config import Settings
from legalmind.errors import AppError, LLMError, NotFoundError
from legalmind.languages import Language, say
from legalmind.library import Library
from legalmind.llm.base import Message
from legalmind.llm.gateway import LLMGateway, estimate_tokens

logger = logging.getLogger(__name__)

MARKER = re.compile(r"\[S(\d+)\]")
# Models do not keep to [S1]. gpt-oss also writes 【S1†L2-L4】, (source S1), [S1, S2], S1-S3 and S1.
INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
MARKER_RANGE = re.compile(r"\bS(\d+)\s*[-\u2010-\u2014]\s*S(\d+)\b")
MARKER_GROUP = re.compile(
    r"【(\s*S\d+[^】]*)】|[\[(](\s*(?:sources?\s+)?S\d+(?:\s*(?:[,;&]|and)\s*S\d+)*\s*)[\])]", re.I
)
BARE_MARKER = re.compile(r"(?<!\[)\bS\d+\b(?!\])")
MAX_LISTED_DOCUMENTS = 40
MAX_PLAN_ATTEMPTS = 2
NOT_FOUND = "I could not find this in your documents."
TRY_WEB = "For a question about the law in general, turn on Web below the question box."
PROGRESS = {
    "legal_qa": "Searching your documents",
    "cross_document_search": "Searching across your documents",
    "legal_research": "Researching several angles",
    "indian_law": "Looking up Indian law",
    "web_search": "Searching the web",
    "summarise": "Reading and summarising",
    "compare": "Comparing clause by clause",
    "extract": "Extracting facts",
    "identify_clauses": "Identifying clauses",
    "identify_risks": "Looking for risks",
    "analyse_contract": "Reviewing the contract",
    "delete_document": "Deleting",
}

Emit = Callable[[dict[str, Any]], None]


class AgentState(TypedDict, total=False):
    # Plain data only, because a paused run is stored in the database.
    user_id: str  # from the access token, never from the model
    question: str
    web: bool  # the user allowed web search for this question
    style: str  # how to write for this reader
    language: Language
    history: list[Message]
    documents: list[dict[str, str]]  # label, id and name
    plan: dict[str, Any]
    plan_attempts: int
    problems: list[str]
    approved: bool
    results: list[dict[str, Any]]  # one per finished step
    sources: list[dict[str, Any]]  # numbered across all steps
    notes: list[str]
    answer: str
    citations: list[dict[str, Any]]


class LegalAgent:
    def __init__(
        self,
        library: Library,
        toolbox: Toolbox,
        llm: LLMGateway,
        checkpointer: BaseCheckpointSaver[Any],
        settings: Settings,
    ):
        self._library = library
        self._toolbox = toolbox
        self._llm = llm
        self._checkpointer = checkpointer
        self._settings = settings

        graph = StateGraph(AgentState)
        graph.add_node("plan", self._plan)
        graph.add_node("validate", self._validate)
        graph.add_node("approve", self._approve)
        graph.add_node("execute", self._execute)
        graph.add_node("answer", self._answer)
        graph.add_node("cite", self._cite)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "validate")
        graph.add_conditional_edges(
            "validate", self._after_validate, ["plan", "approve", "execute", "answer"]
        )
        graph.add_conditional_edges("approve", self._after_approve, ["execute", "answer"])
        graph.add_conditional_edges("execute", self._after_execute, ["execute", "answer"])
        graph.add_edge("answer", "cite")
        graph.add_edge("cite", END)
        self._graph = graph.compile(checkpointer=checkpointer)

    # Running

    def start(
        self,
        run_id: str,
        user_id: str,
        question: str,
        history: list[Message],
        document_ids: list[str],
        emit: Emit,
        web: bool = False,
        style: str = "",
        language: Language = "en",
    ) -> tuple[AgentState, str | None]:
        """Returns the final state, or the state so far and what needs approval."""
        ids = self._library.scope(user_id, document_ids).document_ids
        names = {row["_id"]: row["filename"] for row in self._library.list_all(user_id)}
        state: AgentState = {
            "user_id": user_id,
            "question": question,
            "web": web and self._toolbox.web.available,
            "style": style,
            "language": language,
            "history": history,
            "documents": [
                {"label": f"D{n}", "id": document_id, "name": names.get(document_id, "")}
                for n, document_id in enumerate(ids, 1)
            ],
            "plan_attempts": 0,
            "problems": [],
            "results": [],
            "sources": [],
            "notes": [],
        }
        return self._run(run_id, state, emit)

    def resume(self, run_id: str, approved: bool, emit: Emit) -> tuple[AgentState, str | None]:
        return self._run(run_id, Command(resume=approved), emit)

    def discard(self, run_id: str) -> None:
        """Stored runs contain document text, so they are removed as soon as possible."""
        self._checkpointer.delete_thread(run_id)

    def run_tool(
        self,
        user_id: str,
        step: PlanStep,
        document_ids: list[str],
        style: str = "",
        language: Language = "en",
    ) -> tuple[str, list[dict[str, Any]], list[str]]:
        """Run one tool directly, without planning."""
        request = ToolRequest(user_id, step.query, document_ids, style, language)
        output = self._toolbox.run(step.tool, request)
        text = output.text
        if not text:
            text = (
                self._write(step.query, [], output.sources, style=style, language=language)
                if output.sources
                else say(NOT_FOUND, language)
            )
        text, citations = check_citations(text, output.sources)
        return text, citations, output.notes

    def _run(self, run_id: str, given: Any, emit: Emit) -> tuple[AgentState, str | None]:
        config: Any = {"configurable": {"thread_id": run_id}, "recursion_limit": 50}
        finished = False
        try:
            # Written to the database only when the run pauses or ends.
            for event in self._graph.stream(given, config, stream_mode="custom", durability="exit"):
                emit(event)
            snapshot = self._graph.get_state(config)
            pending = snapshot.interrupts[0].value if snapshot.interrupts else None
            finished = pending is None
            return snapshot.values, pending  # type: ignore[return-value]
        except Exception:
            finished = True
            raise
        finally:
            if finished:
                self.discard(run_id)

    # Nodes

    def _plan(self, state: AgentState) -> AgentState:
        get_stream_writer()({"type": "status", "text": "Planning"})
        listed = state["documents"][:MAX_LISTED_DOCUMENTS]
        documents = "\n".join(f"- {d['label']}: {d['name']}" for d in listed) or "None uploaded."
        if len(state["documents"]) > len(listed):
            documents += f"\n- and {len(state['documents']) - len(listed)} more, not listed"
        request = state["question"]
        if state["problems"]:
            request += "\n\nYour last plan was rejected:\n- " + "\n- ".join(state["problems"])
        system = prompts.PLANNER.format(
            max_steps=self._settings.max_plan_steps,
            documents=documents,
            web_tool=prompts.WEB_TOOL if state["web"] else "",
        )
        plan = self._llm.structured(
            [
                {"role": "system", "content": system},
                *state["history"],
                {"role": "user", "content": request},
            ],
            Plan,
        )
        logger.info("Plan made", extra={"tools": [step.tool for step in plan.steps]})
        return {"plan": plan.model_dump(), "plan_attempts": state["plan_attempts"] + 1}

    def _validate(self, state: AgentState) -> AgentState:
        plan = Plan.model_validate(state["plan"])
        labels = {document["label"] for document in state["documents"]}
        problems = []
        if not plan.steps and not plan.reply.strip():
            problems.append("The plan has no steps and no reply.")
        if not plan.steps and _states_something(plan.reply, state["documents"]):
            # The planner has not read the documents, so this would be invented.
            if state["plan_attempts"] >= MAX_PLAN_ATTEMPTS:
                question = plan.standalone_question.strip() or state["question"]
                step = PlanStep(
                    tool="legal_qa" if labels else "indian_law",
                    query=question,
                    documents=[],
                    depends_on=[],
                )
                logger.warning("The planner answered by itself, searching instead")
                return {
                    "plan": {**plan.model_dump(), "reply": "", "steps": [step.model_dump()]},
                    "problems": [],
                }
            problems.append(
                "`reply` may only greet or ask something back, without facts or numbers, and must "
                "end with a question mark. To answer from the documents, plan a legal_qa step. For the "
                "law in general, plan an indian_law step."
            )
        if len(plan.steps) > self._settings.max_plan_steps:
            problems.append(f"Use at most {self._settings.max_plan_steps} steps.")
        for number, step in enumerate(plan.steps, 1):
            unknown = sorted(set(step.documents) - labels)
            if unknown:
                problems.append(f"Step {number} uses unknown documents: {', '.join(unknown)}.")
            if any(not 1 <= earlier < number for earlier in step.depends_on):
                problems.append(f"Step {number} may only depend on earlier steps.")
            if step.tool == "web_search" and not state["web"]:
                problems.append(f"Step {number}: web_search is not available.")
            if step.tool == "compare" and not step.depends_on:
                count = len(set(step.documents)) or len(labels)
                if count != 2:
                    problems.append(f"Step {number} must name exactly two documents.")
            if step.tool in SENSITIVE_TOOLS and (not step.documents or step.depends_on):
                # The user must see exactly what they approve.
                problems.append(f"Step {number} must name its documents directly.")
        return {"problems": problems}

    def _after_validate(self, state: AgentState) -> str:
        if state["problems"]:
            return "plan" if state["plan_attempts"] < MAX_PLAN_ATTEMPTS else "answer"
        steps = state["plan"]["steps"]
        if not steps:
            return "answer"
        return "approve" if any(s["tool"] in SENSITIVE_TOOLS for s in steps) else "execute"

    def _approve(self, state: AgentState) -> AgentState:
        names = {document["label"]: document["name"] for document in state["documents"]}
        doomed = [
            names[label]
            for step in state["plan"]["steps"]
            if step["tool"] in SENSITIVE_TOOLS
            for label in step["documents"]
        ]
        return {"approved": interrupt(f"Permanently delete {', '.join(dict.fromkeys(doomed))}?")}

    def _after_approve(self, state: AgentState) -> str:
        return "execute" if state["approved"] else "answer"

    def _execute(self, state: AgentState) -> AgentState:
        """Runs the next step. A failed step does not stop steps that do not need it."""
        index = len(state["results"])
        step = PlanStep.model_validate(state["plan"]["steps"][index])
        get_stream_writer()({"type": "status", "text": PROGRESS[step.tool]})
        earlier = [state["results"][number - 1] for number in step.depends_on]
        result: dict[str, Any] = {"tool": step.tool, "query": step.query, "text": ""}
        if any(item["error"] for item in earlier):
            result["error"] = {
                "message": "An earlier step failed.",
                "status": 502,
                "code": "skipped",
            }
            return {"results": [*state["results"], result]}
        try:
            request = ToolRequest(
                state["user_id"],
                step.query,
                self._documents_for(step, state, earlier),
                state.get("style", ""),
                state.get("language", "en"),
            )
            output = self._attempt(step, request)
        except (AppError, PyMongoError) as error:
            logger.warning("Step failed", extra={"tool": step.tool, "error": type(error).__name__})
            known = isinstance(error, AppError)
            result["error"] = {
                "message": str(error) if known else "The database is not available.",
                "status": error.status if isinstance(error, AppError) else 503,
                "code": error.code if isinstance(error, AppError) else "database_unavailable",
            }
            return {"results": [*state["results"], result]}

        offset = len(state["sources"])
        result.update(
            error=None,
            text=MARKER.sub(
                lambda m: f"[S{int(m[1]) + offset}]", _plain_markers(output.text, output.sources)
            ),
            first_source=offset + 1,
            last_source=offset + len(output.sources),
        )
        return {
            "results": [*state["results"], result],
            "sources": [*state["sources"], *output.sources],
            "notes": list(dict.fromkeys([*state["notes"], *output.notes])),
        }

    def _documents_for(
        self, step: PlanStep, state: AgentState, earlier: list[dict[str, Any]]
    ) -> list[str]:
        ids = {document["label"]: document["id"] for document in state["documents"]}
        if step.documents:
            return [ids[label] for label in dict.fromkeys(step.documents)]
        # Chaining: work on the documents the earlier steps found, best match first.
        found = [
            source["document_id"]
            for item in earlier
            for source in state["sources"][item["first_source"] - 1 : item["last_source"]]
            if source["document_id"]  # web pages are not documents
        ]
        if earlier and not found:
            raise NotFoundError("The earlier search found no matching document.")
        limit = {"compare": 2, "summarise": 1, "analyse_contract": 1}.get(step.tool)
        return list(dict.fromkeys(found))[:limit] if found else list(ids.values())

    def _attempt(self, step: PlanStep, request: ToolRequest) -> ToolOutput:
        """Model calls are retried by the gateway, so only a lost database is retried here."""
        for _ in range(self._settings.step_retries):
            try:
                return self._toolbox.run(step.tool, request)
            except AutoReconnect:
                logger.warning("Database connection lost, retrying the step")
        return self._toolbox.run(step.tool, request)

    def _after_execute(self, state: AgentState) -> str:
        return "execute" if len(state["results"]) < len(state["plan"]["steps"]) else "answer"

    def _answer(self, state: AgentState) -> AgentState:
        writer = get_stream_writer()

        def fixed(text: str) -> AgentState:
            writer({"type": "token", "text": text})
            return {"answer": text}

        plan, results = state["plan"], state["results"]
        if state["problems"]:
            return fixed(
                "I could not work out how to do this. Please name the documents and say what "
                "you need, for example: compare a.pdf and b.pdf."
            )
        if state.get("approved") is False:
            return fixed("Cancelled. Nothing was changed.")
        if not plan["steps"]:
            return fixed(plan["reply"])

        done = [result for result in results if not result["error"]]
        failed = [result for result in results if result["error"]]
        if not done:
            first = failed[0]["error"]
            error = LLMError(first["message"])
            error.status, error.code = first["status"], first["code"]
            raise error
        notes = state["notes"] + [
            f"{PROGRESS[result['tool']]} did not finish: {result['error']['message']}"
            for result in failed
        ]
        if len(done) == 1 and done[0]["text"]:
            return {**fixed(done[0]["text"]), "notes": notes}  # already a complete answer
        if not state["sources"] and not any(result["text"] for result in done):
            language = state.get("language", "en")
            if not failed and not state["web"] and self._toolbox.web.available:
                notes.append(say(TRY_WEB, language))
            return {**fixed(say(NOT_FOUND, language)), "notes": notes}

        writer({"type": "status", "text": "Writing the answer"})
        text = self._write(
            plan["standalone_question"],
            done,
            state["sources"],
            lambda piece: writer({"type": "token", "text": piece}),
            state.get("style", ""),
            state.get("language", "en"),
        )
        return {"answer": text, "notes": notes}

    def _write(
        self,
        question: str,
        results: list[dict[str, Any]],
        sources: list[dict[str, Any]],
        on_piece: Callable[[str], None] = lambda piece: None,
        style: str = "",
        language: Language = "en",
    ) -> str:
        finished = [f"Result of {r['tool']}:\n{r['text']}" for r in results if r["text"]]
        # Whole-document tools have used their sources already, so only search results are sent.
        searched = [
            [(n, sources[n - 1]) for n in range(r["first_source"], r["last_source"] + 1)]
            for r in results
            if not r["text"]
        ] or ([] if results else [list(enumerate(sources, 1))])
        chosen: list[tuple[int, dict[str, Any]]] = []
        seen, budget = set(), self._settings.tool_batch_tokens
        for rank in range(max(map(len, searched), default=0)):
            for group in searched:
                if rank < len(group) and group[rank][1]["parent_id"] not in seen:
                    size = estimate_tokens(group[rank][1]["text"])
                    if size <= budget:
                        budget -= size
                        seen.add(group[rank][1]["parent_id"])
                        chosen.append(group[rank])
        parts = [f"Question: {question}", *finished, format_sources(chosen)]
        web = any(source.get("url") and not source.get("law") for _, source in chosen)
        law = any(source.get("law") for _, source in chosen)
        system = (
            prompts.ANSWER
            + (prompts.WEB_ANSWER if web else "")
            + (prompts.LAW_ANSWER if law else "")
        )
        if chosen and not finished and all(source.get("law") for _, source in chosen):
            system = prompts.LAW_ONLY
        pieces = []
        messages = ask(system, "\n\n".join(filter(None, parts)), style, language)
        for piece in self._llm.stream(messages, english=language == "en" and not law):
            pieces.append(piece)
            on_piece(piece)
        return "".join(pieces)

    def _cite(self, state: AgentState) -> AgentState:
        answer, citations = check_citations(state["answer"], state["sources"])
        notes = list(state["notes"])
        used_search = any(not r["text"] and not r["error"] for r in state["results"])
        if used_search and not citations and answer != say(NOT_FOUND, state.get("language", "en")):
            law = all(r["tool"] == "indian_law" for r in state["results"])
            notes.append(
                "This answer has no citation, so check it "
                + ("with a lawyer." if law else "against your documents.")
            )
        return {"answer": answer, "citations": citations, "notes": notes}


def _states_something(reply: str, documents: list[dict[str, str]]) -> bool:
    """True if a reply without any step does more than greet or ask something back.

    Numbers count as facts, except in file names. Without documents, it may also give a hint.
    """
    for document in documents:
        reply = reply.replace(document["name"], "")
    reply = reply.strip()
    unasked = bool(documents) and bool(reply) and not reply.endswith("?")
    return unasked or bool(re.search(r"\d", reply))


def _plain_markers(text: str, sources: list[dict[str, Any]]) -> str:
    """Rewrite every way a model may cite a source as [S1]."""

    def spread(match: re.Match[str]) -> str:
        first, last = int(match[1]), int(match[2])
        if not first <= last <= len(sources):
            return match[0]
        return ", ".join(f"S{number}" for number in range(first, last + 1))

    def bare(match: re.Match[str]) -> str:
        # "S3" can also be a real name in the document, such as a storage service.
        number = int(match[0][1:])
        named = any(re.search(rf"\b{match[0]}\b", source["text"]) for source in sources)
        return match[0] if named or not 1 <= number <= len(sources) else f"[{match[0]}]"

    text = MARKER_RANGE.sub(spread, INVISIBLE.sub("", text))
    text = MARKER_GROUP.sub(
        lambda m: "".join(f"[{part}]" for part in re.findall(r"\bS\d+\b", m[1] or m[2])), text
    )
    return BARE_MARKER.sub(bare, text)


def check_citations(text: str, sources: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Remove markers that point nowhere, and list the sources that were really cited."""
    text = _plain_markers(text, sources)
    text = MARKER.sub(lambda m: m[0] if 1 <= int(m[1]) <= len(sources) else "", text)
    numbers = dict.fromkeys(int(m[1]) for m in MARKER.finditer(text))
    return text, [
        {
            "marker": f"S{number}",
            **{
                key: sources[number - 1][key]
                for key in ("document_id", "filename", "page_start", "page_end", "text")
            },
            "url": sources[number - 1].get("url"),
        }
        for number in numbers
    ]
