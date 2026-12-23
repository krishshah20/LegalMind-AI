"""Builds the gateway from settings. To add a provider, add it to `_connection`."""

from legalmind.config import Settings
from legalmind.errors import ConfigurationError
from legalmind.llm.base import Provider
from legalmind.llm.gateway import LLMGateway, Route
from legalmind.llm.openai_compatible import OpenAICompatibleProvider

PROVIDERS = ("groq", "gemini", "openai", "ollama")


def _connection(settings: Settings, name: str) -> tuple[str, str]:
    """The key and URL for a provider. An empty key means it is not set up."""
    if name == "ollama":
        return "ollama", settings.ollama_base_url  # runs locally and ignores the key
    return (
        getattr(settings, f"{name}_api_key").get_secret_value(),
        getattr(settings, f"{name}_base_url"),
    )


def parse_route(settings: Settings, entry: str, setting: str) -> tuple[str, str, str, str]:
    """Split `provider:model` and return the provider, model, key and URL."""
    name, _, model = entry.partition(":")
    if name not in PROVIDERS or not model:
        raise ConfigurationError(
            f"{setting} has an invalid entry '{entry}'. "
            f"Use provider:model with one of: {', '.join(PROVIDERS)}."
        )
    return name, model, *_connection(settings, name)


def build_gateway(settings: Settings) -> LLMGateway:
    providers: dict[str, Provider] = {}
    routes: list[Route] = []
    for entry in filter(None, (part.strip() for part in settings.llm_routes.split(","))):
        name, model, key, url = parse_route(settings, entry, "LLM_ROUTES")
        if not key:
            continue
        if name not in providers:
            providers[name] = OpenAICompatibleProvider(name, key, url, settings.llm_timeout_seconds)
        routes.append(Route(providers[name], model))
    return LLMGateway(
        routes,
        max_retries=settings.llm_max_retries,
        backoff_seconds=settings.llm_backoff_seconds,
        max_wait_seconds=settings.llm_max_wait_seconds,
        max_input_tokens=settings.llm_max_input_tokens,
        english_labels={part.strip() for part in settings.llm_english_routes.split(",")},
    )
