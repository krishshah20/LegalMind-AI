"""The only way the application talks to a language model.

Retries temporary failures, moves to the fallback model when the primary cannot
serve, and records usage. It never switches model because an answer looks poor.
"""

import logging
import random
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from legalmind.errors import (
    ConfigurationError,
    LLMError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTemporaryError,
    ModelUnavailableError,
)
from legalmind.llm.base import LLMResult, Message, Provider, Usage
from legalmind.metrics import LLM_FAILURES, LLM_SECONDS, LLM_TOKENS

logger = logging.getLogger(__name__)

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)

RETIRED_MODEL_PAUSE_SECONDS = 300
FAST_SWITCH = 3.0  # longest wait in seconds when another model could answer
AVAILABILITY_CACHE_SECONDS = 60

_calls: ContextVar[list[LLMResult] | None] = ContextVar("llm_calls", default=None)


@contextmanager
def record_calls() -> Iterator[list[LLMResult]]:
    """Collect every successful call made inside the block, for one request."""
    calls: list[LLMResult] = []
    token = _calls.set(calls)
    try:
        yield calls
    finally:
        _calls.reset(token)


@dataclass(frozen=True)
class Route:
    provider: Provider
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider.name}:{self.model}"


@dataclass
class ModelUsage:
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class LLMGateway:
    def __init__(
        self,
        routes: list[Route],
        *,
        max_retries: int = 2,
        backoff_seconds: float = 1,
        max_wait_seconds: float = 20,
        max_input_tokens: int = 100_000,
        english_labels: Collection[str] = (),
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._routes = routes
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._max_wait = max_wait_seconds
        self._max_input_tokens = max_input_tokens
        self._sleep = sleep
        self._clock = clock
        self._english_labels = english_labels
        self._lock = threading.Lock()
        self._usage: dict[str, ModelUsage] = defaultdict(ModelUsage)
        # Models known to be failing, so each request does not rediscover it.
        self._paused: dict[str, tuple[float, LLMError]] = {}
        self._availability: tuple[float, dict[str, bool]] | None = None

    # Public API

    def complete(self, messages: list[Message], english: bool = True) -> LLMResult:
        """Return a text answer. An empty reply is asked for once more, then reported."""

        def check(text: str) -> str:
            if not text.strip():
                raise LLMInvalidOutputError("The AI service returned an empty answer.")
            return text

        result, _ = self._run(messages, None, check, english)
        return result

    def structured(self, messages: list[Message], schema: type[M], english: bool = True) -> M:
        """Return a validated object. Invalid output gets one repair attempt."""

        def check(text: str) -> M:
            try:
                return schema.model_validate_json(text)
            except ValidationError as error:
                raise LLMInvalidOutputError(
                    "The AI service returned an answer in the wrong format. Please try again."
                ) from error

        _, value = self._run(messages, strict_schema(schema), check, english)
        return value

    def availability(self) -> dict[str, bool]:
        """Whether each configured model can be used with this key. Cached briefly."""
        cached = self._availability
        if cached and self._clock() - cached[0] < AVAILABILITY_CACHE_SECONDS:
            return cached[1]
        found = {route.label: route.model in route.provider.list_models() for route in self._routes}
        self._availability = (self._clock(), found)
        return found

    def usage(self) -> dict[str, ModelUsage]:
        """Totals since the process started."""
        with self._lock:
            return {label: ModelUsage(**vars(usage)) for label, usage in self._usage.items()}

    def stream(self, messages: list[Message], english: bool = True) -> Iterator[str]:
        """Yield the answer in pieces. Models can only be switched before the first piece."""
        self._check_request(messages)
        last_error: LLMError | None = None
        routes = self._order(english)
        for index, route in enumerate(routes):
            paused = self._paused_error(route)
            if paused:
                last_error = paused
                continue
            attempt = 0
            while True:
                started = time.perf_counter()
                usage, sent = Usage(), False
                try:
                    for part in route.provider.stream(route.model, messages):
                        if isinstance(part, Usage):
                            usage = part
                        elif part:
                            sent = True
                            yield part
                    if not sent:
                        raise LLMTemporaryError("The AI service returned an empty answer.")
                except LLMError as error:
                    self._record_failure(route, error, attempt)
                    if sent:
                        raise
                    wait = self._wait_before_retry(error, attempt, self._others(routes, index))
                    if wait is not None:
                        self._sleep(wait)
                        attempt += 1
                        continue
                    if not error.fallback:
                        raise
                    last_error = error
                    self._leave(routes, index, error)
                    break
                seconds = time.perf_counter() - started
                self._record_success(
                    route,
                    LLMResult("", route.provider.name, route.model, usage, seconds, index > 0),
                )
                return
        assert last_error is not None
        raise last_error

    # Internals

    def _check_request(self, messages: list[Message]) -> None:
        if not self._routes:
            # Raised on use, so the rest of the app works before a key is added.
            raise ConfigurationError(
                "No AI model is set up. Add GROQ_API_KEY or GEMINI_API_KEY to your .env file."
            )
        if sum(estimate_tokens(message["content"]) for message in messages) > (
            self._max_input_tokens
        ):
            raise LLMRequestTooLargeError(
                "This request is too large. Try a shorter document or a more specific question."
            )

    def _order(self, english: bool) -> list[Route]:
        """For other languages, models that are only good in English come last."""
        if english:
            return self._routes
        return sorted(self._routes, key=lambda route: route.label in self._english_labels)

    def _leave(self, routes: list[Route], index: int, error: LLMError) -> None:
        """Move on from a failing model, and remember it when that saves later requests."""
        self._pause(routes[index], error)
        if index + 1 < len(routes):
            logger.warning(
                "Switching to fallback model",
                extra={
                    "from": routes[index].label,
                    "to": routes[index + 1].label,
                    "reason": type(error).__name__,
                },
            )

    def _run(
        self,
        messages: list[Message],
        schema: dict[str, Any] | None,
        check: Callable[[str], T],
        english: bool,
    ) -> tuple[LLMResult, T]:
        self._check_request(messages)
        last_error: LLMError | None = None
        routes = self._order(english)
        for index, route in enumerate(routes):
            paused = self._paused_error(route)
            if paused:
                last_error = paused
                continue
            try:
                return self._run_route(
                    route, messages, schema, check, index > 0, self._others(routes, index)
                )
            except LLMError as error:
                if not error.fallback:
                    raise
                last_error = error
                self._leave(routes, index, error)
        assert last_error is not None
        raise last_error

    def _run_route(
        self,
        route: Route,
        messages: list[Message],
        schema: dict[str, Any] | None,
        check: Callable[[str], T],
        used_fallback: bool,
        others: bool,
    ) -> tuple[LLMResult, T]:
        try:
            result = self._call_with_retries(route, messages, schema, used_fallback, others)
            return result, check(result.text)
        except LLMInvalidOutputError as error:
            logger.warning("Invalid model output, asking once more", extra={"model": route.label})
            detail = f"\nProblem: {error.__cause__}" if schema and error.__cause__ else ""
            repair: Message = {
                "role": "user",
                "content": "Your last reply was empty or did not follow the required format."
                f"{detail}\nAnswer again, following the required format exactly.",
            }
            result = self._call_with_retries(
                route, [*messages, repair], schema, used_fallback, others
            )
            return result, check(result.text)

    def _call_with_retries(
        self,
        route: Route,
        messages: list[Message],
        schema: dict[str, Any] | None,
        used_fallback: bool,
        others: bool,
    ) -> LLMResult:
        attempt = 0
        while True:
            started = time.perf_counter()
            try:
                reply = route.provider.complete(route.model, messages, schema)
            except LLMError as error:
                self._record_failure(route, error, attempt)
                wait = self._wait_before_retry(error, attempt, others)
                if wait is None:
                    raise
                self._sleep(wait)
                attempt += 1
                continue
            result = LLMResult(
                text=reply.text,
                provider=route.provider.name,
                model=route.model,
                usage=reply.usage,
                seconds=time.perf_counter() - started,
                used_fallback=used_fallback,
            )
            self._record_success(route, result)
            return result

    def _others(self, routes: list[Route], index: int) -> bool:
        """Whether a later model could answer now."""
        return any(self._paused_error(route) is None for route in routes[index + 1 :])

    def _wait_before_retry(self, error: LLMError, attempt: int, others: bool) -> float | None:
        """Seconds to wait, or None when this model should not be tried again."""
        if not error.retry or attempt >= self._max_retries:
            return None
        wait = self._backoff * 2**attempt * random.uniform(0.5, 1.5)
        if error.retry_after is not None:
            # The user is waiting, so a free model is better than a long pause.
            if error.retry_after > (min(FAST_SWITCH, self._max_wait) if others else self._max_wait):
                return None
            wait = max(wait, error.retry_after)
        return min(wait, self._max_wait)

    def _pause(self, route: Route, error: LLMError) -> None:
        if isinstance(error, ModelUnavailableError):
            seconds: float = RETIRED_MODEL_PAUSE_SECONDS
        elif isinstance(error, LLMRateLimitError) and error.retry_after:
            seconds = error.retry_after
        else:
            return
        with self._lock:
            self._paused[route.label] = (self._clock() + seconds, error)

    def _paused_error(self, route: Route) -> LLMError | None:
        with self._lock:
            paused = self._paused.get(route.label)
            if paused is None:
                return None
            until, error = paused
            if self._clock() >= until:
                del self._paused[route.label]
                return None
            return error

    def _record_success(self, route: Route, result: LLMResult) -> None:
        with self._lock:
            usage = self._usage[route.label]
            usage.calls += 1
            usage.input_tokens += result.usage.input_tokens
            usage.output_tokens += result.usage.output_tokens
        LLM_SECONDS.labels(route.label).observe(result.seconds)
        LLM_TOKENS.labels(route.label, "input").inc(result.usage.input_tokens)
        LLM_TOKENS.labels(route.label, "output").inc(result.usage.output_tokens)
        calls = _calls.get()
        if calls is not None:
            calls.append(result)
        logger.info(
            "Model call finished",
            extra={
                "model": route.label,
                "seconds": round(result.seconds, 2),
                "input_tokens": result.usage.input_tokens,
                "output_tokens": result.usage.output_tokens,
                "fallback": result.used_fallback,
            },
        )

    def _record_failure(self, route: Route, error: LLMError, attempt: int) -> None:
        with self._lock:
            self._usage[route.label].failures += 1
        LLM_FAILURES.labels(route.label, type(error).__name__).inc()
        logger.warning(
            "Model call failed",
            extra={"model": route.label, "error": type(error).__name__, "attempt": attempt + 1},
        )


def estimate_tokens(text: str) -> int:
    """Rough but provider-independent: English legal text averages about 4 characters."""
    return len(text) // 4


def total_usage(calls: list[LLMResult]) -> Usage:
    return Usage(
        sum(call.usage.input_tokens for call in calls),
        sum(call.usage.output_tokens for call in calls),
    )


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema in the form strict mode needs: every field required, no extras."""

    def tighten(node: Any) -> Any:
        if isinstance(node, list):
            return [tighten(item) for item in node]
        if not isinstance(node, dict):
            return node
        properties = node.get("properties")
        node = {key: tighten(value) for key, value in node.items() if key != "default"}
        if node.get("type") == "object" and isinstance(properties, dict):
            # Rebuilt here so that a field named "default" is not dropped above.
            node["properties"] = {name: tighten(field) for name, field in properties.items()}
            node["required"] = list(properties)
            node["additionalProperties"] = False
        return node

    return tighten(model.model_json_schema())
