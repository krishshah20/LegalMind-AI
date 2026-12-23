"""Prometheus metrics. Labels never contain user data."""

from prometheus_client import Counter, Histogram

REQUEST_SECONDS = Histogram(
    "legalmind_request_seconds", "API response time", ["method", "route", "status"]
)
LLM_SECONDS = Histogram("legalmind_llm_seconds", "Model call time", ["model"])
LLM_TOKENS = Counter("legalmind_llm_tokens", "Tokens used", ["model", "direction"])
LLM_FAILURES = Counter("legalmind_llm_failures", "Failed model calls", ["model", "error"])
RETRIEVAL_SECONDS = Histogram("legalmind_retrieval_seconds", "Retrieval stage time", ["stage"])
