"""Shapes shared by every retrieval stage."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class SearchScope:
    """Whose documents may be searched. No retriever can run without one."""

    user_id: str
    document_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.user_id:
            raise ValueError("A search scope needs a user.")


@dataclass(frozen=True)
class ScoredChunk:
    chunk_id: str
    parent_id: str
    document_id: str
    filename: str
    page_start: int
    page_end: int
    text: str
    score: float
    # Score given by each stage, for diagnostics.
    stages: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Passage:
    """A parent section, ready to be read by the model."""

    parent_id: str
    document_id: str
    filename: str
    page_start: int
    page_end: int
    text: str
    matched: str = ""  # the child that was found
    score: float = 0.0


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class Retriever(Protocol):
    name: str

    def retrieve(self, query: str, scope: SearchScope, k: int) -> list[ScoredChunk]: ...


class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]: ...
