"""Every row of the failure table in docs/ARCHITECTURE.md, over real HTTP."""

import json
import socket

import pytest
from pydantic import BaseModel

from legalmind.config import Settings
from legalmind.errors import (
    ConfigurationError,
    LLMAuthenticationError,
    LLMError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTemporaryError,
    ModelUnavailableError,
)
from legalmind.llm import build_gateway
from legalmind.llm.gateway import LLMGateway, Route, strict_schema
from legalmind.llm.openai_compatible import OpenAICompatibleProvider

PRIMARY, FALLBACK = "openai/gpt-oss-120b", "openai/gpt-oss-20b"
ASK = [{"role": "user", "content": "hello"}]


class Item(BaseModel):
    title: str
    pages: list[int] = []


class Clock:
    """Time that moves only when the gateway sleeps or a test says so."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def gateway(ai, clock):
    provider = OpenAICompatibleProvider("groq", "key", ai.url, timeout=5)
    return LLMGateway(
        [Route(provider, PRIMARY), Route(provider, FALLBACK)],
        max_retries=2,
        backoff_seconds=1,
        max_wait_seconds=20,
        max_input_tokens=1000,
        sleep=clock.sleep,
        clock=clock,
    )


def models_asked(server):
    return [request["model"] for request in server.requests]


def test_success_uses_primary_and_records_usage(gateway, ai):
    result = gateway.complete(ASK)
    assert (result.text, result.model, result.used_fallback) == ("ANSWER [S1]", PRIMARY, False)
    usage = gateway.usage()[f"groq:{PRIMARY}"]
    assert (usage.calls, usage.failures, usage.input_tokens, usage.output_tokens) == (1, 0, 10, 5)


@pytest.mark.parametrize("status", [408, 500, 502, 503])
def test_temporary_error_is_retried_on_the_same_model(gateway, ai, clock, status):
    ai.script = [(status, "busy"), (status, "busy")]
    assert gateway.complete(ASK).model == PRIMARY
    assert models_asked(ai) == [PRIMARY] * 3
    assert 0.5 <= clock.sleeps[0] <= 1.5 and 1 <= clock.sleeps[1] <= 3  # exponential, with jitter


def test_fallback_after_retries_run_out(gateway, ai):
    ai.model_errors[PRIMARY] = (503, "down")
    result = gateway.complete(ASK)
    assert (result.model, result.used_fallback) == (FALLBACK, True)
    assert models_asked(ai) == [PRIMARY] * 3 + [FALLBACK]
    assert gateway.usage()[f"groq:{PRIMARY}"].failures == 3


def test_all_models_down(gateway, ai):
    ai.error = (503, "down")
    with pytest.raises(LLMTemporaryError):
        gateway.complete(ASK)
    assert models_asked(ai) == [PRIMARY] * 3 + [FALLBACK] * 3


def test_short_rate_limit_waits_as_told(gateway, ai, clock):
    ai.headers = {"retry-after": "2"}
    ai.script = [(429, "rate_limit_exceeded")]
    assert gateway.complete(ASK).model == PRIMARY
    assert clock.sleeps == [2]


def test_long_rate_limit_uses_fallback_until_it_ends(gateway, ai, clock):
    ai.headers = {"retry-after": "600"}
    ai.model_errors[PRIMARY] = (429, "rate_limit_exceeded")
    assert gateway.complete(ASK).model == FALLBACK
    assert gateway.complete(ASK).model == FALLBACK
    assert clock.sleeps == []
    assert models_asked(ai) == [PRIMARY, FALLBACK, FALLBACK]

    ai.model_errors.clear()
    clock.now += 601
    assert gateway.complete(ASK).model == PRIMARY


def test_all_models_rate_limited(gateway, ai):
    ai.headers = {"retry-after": "600"}
    ai.error = (429, "rate_limit_exceeded")
    for _ in range(2):
        with pytest.raises(LLMRateLimitError):
            gateway.complete(ASK)
    assert len(ai.requests) == 2  # the second question is refused without a call


@pytest.mark.parametrize("error", [(404, "model_not_found"), (400, "model_decommissioned")])
def test_retired_model_goes_straight_to_fallback(gateway, ai, error):
    ai.model_errors[PRIMARY] = error
    assert gateway.complete(ASK).model == FALLBACK
    assert gateway.complete(ASK).model == FALLBACK
    assert models_asked(ai) == [PRIMARY, FALLBACK, FALLBACK]


@pytest.mark.parametrize(
    "error, expected",
    [
        ((401, "invalid_api_key"), LLMAuthenticationError),
        ((403, "forbidden"), LLMAuthenticationError),
        ((413, "too_large"), LLMRequestTooLargeError),
        ((400, "context_length_exceeded"), LLMRequestTooLargeError),
        ((422, "bad_request"), LLMError),
    ],
)
def test_permanent_errors_are_neither_retried_nor_sent_to_fallback(gateway, ai, error, expected):
    ai.error = error
    with pytest.raises(expected):
        gateway.complete(ASK)
    assert models_asked(ai) == [PRIMARY]


def test_oversized_request_is_never_sent(gateway, ai):
    with pytest.raises(LLMRequestTooLargeError):
        gateway.complete([{"role": "user", "content": "x" * 5000}])
    assert ai.requests == []


def test_structured_output_sends_strict_schema(gateway, ai):
    ai.script = [json.dumps({"title": "a", "pages": [1]})]
    assert gateway.structured(ASK, Item) == Item(title="a", pages=[1])
    sent = ai.requests[0]["response_format"]["json_schema"]
    assert sent["strict"] is True
    assert sent["schema"]["required"] == ["title", "pages"]
    assert sent["schema"]["additionalProperties"] is False


@pytest.mark.parametrize(
    "bad",
    ["not json", '{"title": 5}', "", (400, "json_validate_failed"), (400, "tool_use_failed")],
)
def test_invalid_output_is_repaired_once_on_the_same_model(gateway, ai, bad):
    ai.script = [bad, '{"title": "a", "pages": []}']
    assert gateway.structured(ASK, Item).title == "a"
    assert models_asked(ai) == [PRIMARY, PRIMARY]
    assert len(ai.requests[1]["messages"]) == 2


def test_output_that_stays_invalid_never_reaches_the_fallback(gateway, ai):
    ai.script = ["bad", "still bad"]
    with pytest.raises(LLMInvalidOutputError):
        gateway.structured(ASK, Item)
    assert models_asked(ai) == [PRIMARY, PRIMARY]


def test_unreachable_server(gateway, ai):
    ai.close()
    with pytest.raises(LLMTemporaryError, match="could not be reached"):
        LLMGateway(gateway._routes[:1], max_retries=0).complete(ASK)


def test_timeout():
    with socket.create_server(("127.0.0.1", 0)) as silent:  # connects, never replies
        provider = OpenAICompatibleProvider(
            "groq", "key", f"http://127.0.0.1:{silent.getsockname()[1]}", timeout=0.3
        )
        with pytest.raises(LLMTemporaryError, match="too long"):
            LLMGateway([Route(provider, PRIMARY)], max_retries=0).complete(ASK)


def test_availability_is_checked_and_cached(gateway, ai):
    ai.models = [PRIMARY]
    expected = {f"groq:{PRIMARY}": True, f"groq:{FALLBACK}": False}
    assert gateway.availability() == expected
    ai.models = []
    assert gateway.availability() == expected


def test_configuration_builds_routes_and_skips_providers_without_a_key():
    settings = Settings(
        _env_file=None,
        groq_api_key="k",
        gemini_api_key="",
        llm_routes="groq:a,gemini:b,ollama:c:4b",
    )
    assert [r.label for r in build_gateway(settings)._routes] == ["groq:a", "ollama:c:4b"]
    with pytest.raises(ConfigurationError, match="invalid entry 'nope:a'"):
        build_gateway(Settings(_env_file=None, llm_routes="nope:a"))


def test_no_key_is_reported_on_use():
    gateway = build_gateway(Settings(_env_file=None, groq_api_key="", gemini_api_key=""))
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        gateway.complete(ASK)


def test_stream_yields_pieces_and_records_usage(gateway, ai):
    pieces = list(gateway.stream(ASK))
    assert len(pieces) > 1 and "".join(pieces) == "ANSWER [S1]"
    assert gateway.usage()[f"groq:{PRIMARY}"].output_tokens == 5


def test_stream_falls_back_before_the_first_piece(gateway, ai):
    ai.model_errors[PRIMARY] = (503, "down")
    assert "".join(gateway.stream(ASK)) == "ANSWER [S1]"
    assert models_asked(ai) == [PRIMARY] * 3 + [FALLBACK]


def test_stream_that_breaks_is_an_error_and_never_mixes_models(gateway, ai):
    ai.break_stream = True
    with pytest.raises(LLMError):
        list(gateway.stream(ASK))
    assert models_asked(ai) == [PRIMARY]


def test_strict_schema_keeps_fields_named_like_keywords():
    class Odd(BaseModel):
        default: str = "x"
        nested: list[Item]

    schema = strict_schema(Odd)
    assert schema["required"] == ["default", "nested"]
    assert schema["$defs"]["Item"]["additionalProperties"] is False


def test_unavailable_error_names_the_setting(gateway, ai):
    ai.error = (404, "model_not_found")
    with pytest.raises(ModelUnavailableError, match="LLM_ROUTES"):
        gateway.complete(ASK)


def test_a_long_wait_is_skipped_when_another_model_is_free(gateway, ai, clock):
    ai.headers = {"retry-after": "12"}
    ai.script = [(429, "rate_limit_exceeded")]
    assert gateway.complete(ASK).model == FALLBACK
    assert clock.sleeps == []
