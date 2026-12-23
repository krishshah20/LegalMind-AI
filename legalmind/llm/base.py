"""What the gateway needs from a provider. Nothing here knows about a vendor."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ProviderReply:
    text: str
    usage: Usage


@dataclass(frozen=True)
class LLMResult:
    """A finished call, including which model really answered."""

    text: str
    provider: str
    model: str
    usage: Usage
    seconds: float
    used_fallback: bool


class Provider(Protocol):
    """Implementations must raise only the LLMError types in `legalmind.errors`."""

    name: str

    def complete(
        self, model: str, messages: list[Message], schema: dict[str, Any] | None = None
    ) -> ProviderReply:
        """Return one reply. With a schema, the text must be JSON that follows it."""
        ...

    def stream(self, model: str, messages: list[Message]) -> Iterator[str | Usage]:
        """Yield text, and the usage once when the provider reports it."""
        ...

    def list_models(self) -> set[str]: ...
