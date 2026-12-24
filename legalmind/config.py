"""All settings, read once from the environment and `.env`."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RetrievalMode = Literal["dense", "bm25", "hybrid_weighted", "hybrid_rrf", "hybrid_rrf_rerank"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "production"] = "development"

    # Language models, in the order they are tried. Providers without a key are skipped.
    llm_routes: str = (
        "groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,gemini:gemini-flash-lite-latest"
    )
    # Tried last for Hindi and Gujarati. In tests, this model added conditions that were not in the text.
    llm_english_routes: str = "groq:openai/gpt-oss-20b"
    # Shown in emails and on the API page. The web app has its own in web/src/brand.ts.
    app_name: str = "LegalMind AI"
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    openai_base_url: str = "https://api.openai.com/v1"
    ollama_base_url: str = "http://localhost:11434/v1"
    llm_timeout_seconds: float = Field(default=60, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=10)
    llm_backoff_seconds: float = Field(default=1, ge=0)
    llm_max_wait_seconds: float = Field(default=20, ge=0)
    llm_max_input_tokens: int = Field(default=30_000, gt=0)

    # Voice questions, optional. An empty SPEECH_ROUTE turns them off. The first routes are tried
    # before it, because they also hear Gujarati well, and English spoken with Hindi selected.
    speech_route: str = "groq:whisper-large-v3-turbo"
    speech_first_routes: str = (
        "gemini:gemini-3.5-flash-lite,gemini:gemini-flash-lite-latest,groq:whisper-large-v3"
    )
    # Voices for reading answers aloud. After these, espeak-ng is used if it is installed.
    voice_routes: str = (
        "gemini:gemini-3.8-flash-lite-tts,gemini:gemini-3.8-flash-tts,"
        "gemini:gemini-3.1-flash-tts-preview"
    )
    voice_name: str = "Kore"
    max_spoken_chars: int = Field(default=5000, gt=0)
    # Describes photos with little text, optional. Empty turns it off.
    vision_route: str = "gemini:gemini-flash-lite-latest"
    vision_max_text: int = Field(default=200, ge=0)  # more recognised text than this needs no help
    # Lawyer section. The Bar Council's Rule 36 limits advertising by lawyers, so get legal advice
    # before showing fees and ratings of real lawyers. The lawyers in this project are made up.
    show_lawyer_fees_and_ratings: bool = True
    # Web search, optional. It needs a Groq gpt-oss model, and each chat must allow it.
    web_search_route: str = "groq:openai/gpt-oss-20b"
    max_audio_mb: int = Field(default=10, gt=0)

    # Password reset by email, optional. Without it, `python -m legalmind reset-link` makes a link.
    app_url: str = "http://localhost:8501"  # where people open the app, used in the link
    smtp_host: str = ""
    smtp_port: int = Field(default=587, gt=0)  # 465 uses TLS from the start, others STARTTLS
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""
    reset_minutes: int = Field(default=30, gt=0)

    # Database
    mongodb_uri: SecretStr = SecretStr("")
    database_name: str = "legalmind"
    # "atlas" uses Atlas Search indexes. "local" searches in Python on any MongoDB.
    search_backend: Literal["atlas", "local"] = "atlas"
    vector_index_name: str = "chunk_vectors"
    text_index_name: str = "chunk_text"

    # Accounts
    jwt_secret: SecretStr = SecretStr("")
    access_token_minutes: int = Field(default=15, gt=0)
    refresh_token_days: int = Field(default=14, gt=0)
    auth_requests_per_minute: int = Field(default=10, gt=0)
    requests_per_minute: int = Field(default=120, gt=0)
    ai_requests_per_minute: int = Field(default=20, gt=0)

    # Uploads
    upload_dir: str = "data/uploads"
    max_upload_mb: int = Field(default=20, gt=0)
    max_pages: int = Field(default=300, gt=0)
    max_ocr_pages: int = Field(default=50, gt=0)
    ocr_min_characters: int = Field(default=20, ge=0)

    # Chunking, in characters. MiniLM reads about 256 tokens, so children stay below that.
    parent_size: int = Field(default=2400, gt=0)
    child_size: int = Field(default=800, gt=0)
    child_overlap: int = Field(default=120, ge=0)

    # Retrieval
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimensions: int = Field(default=384, gt=0)
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_dir: str = "data/models"  # models are downloaded here on first use
    retrieval_mode: RetrievalMode = "hybrid_rrf_rerank"
    candidate_count: int = Field(default=30, gt=0)
    top_k: int = Field(default=5, gt=0)
    rrf_k: int = Field(default=60, gt=0)
    dense_weight: float = Field(default=0.6, ge=0, le=1)

    # Agent
    max_plan_steps: int = Field(default=5, gt=0)
    step_retries: int = Field(default=1, ge=0)
    tool_batch_tokens: int = Field(default=4000, gt=0)
    max_tool_batches: int = Field(default=12, gt=0)
    history_messages: int = Field(default=8, gt=0)
    approval_minutes: int = Field(default=30, gt=0)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["text", "json"] = "text"

    @model_validator(mode="after")
    def check(self) -> "Settings":
        if self.child_overlap >= self.child_size or self.child_size > self.parent_size:
            raise ValueError("Sizes must satisfy CHILD_OVERLAP < CHILD_SIZE <= PARENT_SIZE.")
        if self.app_env == "production" and len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must have at least 32 characters in production.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
