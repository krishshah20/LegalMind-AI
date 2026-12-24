"""Typed plans and results. Every field is required, because strict JSON mode needs that."""

from typing import Any, Literal

from pydantic import BaseModel, Field

ToolName = Literal[
    "legal_qa",
    "cross_document_search",
    "legal_research",
    "indian_law",
    "web_search",
    "summarise",
    "compare",
    "extract",
    "identify_clauses",
    "identify_risks",
    "analyse_contract",
    "delete_document",
]
SENSITIVE_TOOLS = frozenset({"delete_document"})

ClauseType = Literal[
    "parties",
    "term_and_renewal",
    "termination",
    "payment",
    "confidentiality",
    "intellectual_property",
    "liability",
    "indemnity",
    "warranty",
    "data_protection",
    "non_compete",
    "assignment",
    "force_majeure",
    "governing_law",
    "dispute_resolution",
    "other",
]


class PlanStep(BaseModel):
    tool: ToolName
    query: str = Field(description="What this step must find or produce, understandable alone.")
    documents: list[str] = Field(description="Document labels such as D1. Empty means all.")
    depends_on: list[int] = Field(description="Numbers of earlier steps whose result is needed.")


class Plan(BaseModel):
    standalone_question: str = Field(description="The request, rewritten without pronouns.")
    reply: str = Field(description="Only for greetings or a clarifying question, else empty.")
    steps: list[PlanStep]


class Clause(BaseModel):
    clause_type: ClauseType
    meaning: str = Field(description="One plain sentence.")
    quote: str = Field(description="Exact words copied from the source, at most 40 words.")
    source: int


class Clauses(BaseModel):
    clauses: list[Clause]


class Risk(BaseModel):
    title: str
    severity: Literal["high", "medium", "low"]
    reason: str
    suggestion: str
    quote: str = Field(description="Exact words copied from the source, at most 40 words.")
    source: int


class Risks(BaseModel):
    risks: list[Risk]


class ExtractedField(BaseModel):
    label: str
    value: str
    quote: str = Field(description="Exact words copied from the source, at most 40 words.")
    source: int


class ExtractedFields(BaseModel):
    fields: list[ExtractedField]


class SearchQueries(BaseModel):
    queries: list[str]


class ToolOutput(BaseModel):
    """`text` cites `sources` as [S1], [S2] and so on, by position."""

    text: str = ""
    sources: list[dict[str, Any]] = []
    notes: list[str] = []
