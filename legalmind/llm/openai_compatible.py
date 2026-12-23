"""One provider class for every service that speaks the OpenAI chat API.

Groq, Gemini, OpenAI and a local Ollama all do, so they differ only in URL and key.
"""

import base64
from collections.abc import Iterator
from typing import Any

import openai

from legalmind.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTemporaryError,
    ModelUnavailableError,
)
from legalmind.llm.base import Message, ProviderReply, Usage


class OpenAICompatibleProvider:
    def __init__(self, name: str, api_key: str, base_url: str, timeout: float):
        self.name = name
        # The gateway owns retries, so the SDK must not add its own.
        self._client = openai.OpenAI(
            api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0
        )

    def complete(
        self, model: str, messages: list[Message], schema: dict[str, Any] | None = None
    ) -> ProviderReply:
        request: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0}
        if schema is not None:
            request["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema["title"], "strict": True, "schema": schema},
            }
        try:
            response = self._client.chat.completions.create(**request)
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error
        text = response.choices[0].message.content if response.choices else None
        return ProviderReply(text or "", _usage(response.usage))

    def stream(self, model: str, messages: list[Message]) -> Iterator[str | Usage]:
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        try:
            for chunk in self._client.chat.completions.create(**request):
                if chunk.usage:
                    yield _usage(chunk.usage)
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error

    def transcribe(
        self, model: str, filename: str, audio: bytes, language: str | None = None, hint: str = ""
    ) -> tuple[str, str]:
        """The text, and the name of the language that was heard, if the service says so."""
        try:
            heard = self._client.audio.transcriptions.create(
                model=model,
                file=(filename, audio),
                language=language or openai.omit,
                prompt=hint or openai.omit,
                response_format="verbose_json",
                temperature=0,
            )
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error
        return heard.text, (getattr(heard, "language", None) or "").lower()

    def listen(self, model: str, prompt: str, audio: bytes, extension: str) -> str:
        """For chat models that hear. They follow a prompt, unlike transcription models."""
        sound = {"data": base64.b64encode(audio).decode(), "format": extension}
        parts: Any = [
            {"type": "text", "text": prompt},
            {"type": "input_audio", "input_audio": sound},
        ]
        try:
            response = self._client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": parts}], temperature=0
            )
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error
        return (response.choices[0].message.content or "") if response.choices else ""

    def describe(self, model: str, prompt: str, jpeg: str) -> str:
        """`jpeg` is the image in base64."""
        parts: Any = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg}"}},
        ]
        try:
            response = self._client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": parts}], temperature=0
            )
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error
        return (response.choices[0].message.content or "") if response.choices else ""

    def browse(self, model: str, question: str) -> list[dict[str, str]]:
        """Groq only: the pages its browser tool opened, with `url` and `content`."""
        tools: Any = [{"type": "browser_search"}]
        try:
            response = self._client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": question}],
                tools=tools,
                tool_choice="required",
                reasoning_effort="low",
                max_completion_tokens=1500,
            )
        except openai.OpenAIError as error:
            raise self._translate(error, model) from error
        calls = response.model_dump()["choices"][0]["message"].get("executed_tools") or []
        return [
            {"url": page.get("url") or "", "content": page.get("content") or ""}
            for call in calls
            if call.get("name") == "browser.open"
            for page in (call.get("search_results") or {}).get("results") or []
        ]

    def list_models(self) -> set[str]:
        try:
            # Gemini prefixes its IDs with "models/".
            return {model.id.removeprefix("models/") for model in self._client.models.list()}
        except openai.OpenAIError as error:
            raise self._translate(error, "") from error

    def _translate(self, error: openai.OpenAIError, model: str) -> LLMError:
        if isinstance(error, openai.APITimeoutError):
            return LLMTemporaryError("The AI service took too long to reply. Please try again.")
        if isinstance(error, openai.APIConnectionError):
            return LLMTemporaryError(
                "The AI service could not be reached. Check your connection and try again."
            )
        if not isinstance(error, openai.APIStatusError):
            return LLMTemporaryError("The AI service stopped replying. Please try again.")

        status = error.status_code
        body = str(error.body or "")
        if "model_decommissioned" in body or "model_not_found" in body or status == 404:
            return ModelUnavailableError(
                f"The model '{model}' is not available. Set LLM_ROUTES to a current model."
            )
        if status in (401, 403) or "API key not valid" in body:
            return LLMAuthenticationError(
                f"The AI service rejected the API key. Check {self.name.upper()}_API_KEY."
            )
        if status == 413 or "context_length_exceeded" in body:
            return LLMRequestTooLargeError(
                "This request is too large for the AI service. "
                "Try a shorter document or a more specific question."
            )
        if status == 429:
            return LLMRateLimitError(
                "The AI service's usage limit was reached. Please wait and try again.",
                retry_after=_seconds(error.response.headers.get("retry-after")),
            )
        # The second one: the model tried to call a tool instead of writing its answer.
        if "json_validate_failed" in body or "tool_use_failed" in body:
            return LLMInvalidOutputError("The AI service returned an answer in the wrong format.")
        if status >= 500 or status == 408:
            return LLMTemporaryError("The AI service is having problems. Please try again.")
        return LLMError("The AI service could not complete this request.")


def _usage(usage: Any) -> Usage:
    return Usage(usage.prompt_tokens or 0, usage.completion_tokens or 0) if usage else Usage()


def _seconds(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None
