"""MongoDB connection, collections and indexes."""

import logging
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.operations import SearchIndexModel

from legalmind.config import Settings
from legalmind.errors import ConfigurationError

logger = logging.getLogger(__name__)

Db = Database[dict[str, Any]]


def now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """MongoDB returns times without a zone unless the client is told otherwise."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def connect(settings: Settings) -> Db:
    """Connects on first use and reconnects by itself after an outage."""
    uri = settings.mongodb_uri.get_secret_value()
    if not uri:
        raise ConfigurationError("MONGODB_URI is not set. Add it to your .env file.")
    client: MongoClient[dict[str, Any]] = MongoClient(
        uri,
        tz_aware=True,
        serverSelectionTimeoutMS=8_000,
        connectTimeoutMS=8_000,
        socketTimeoutMS=60_000,
    )
    return client[settings.database_name]


def ensure_indexes(db: Db) -> None:
    db.users.create_index("email", unique=True)
    db.sessions.create_index("expires_at", expireAfterSeconds=0)
    db.password_resets.create_index("expires_at", expireAfterSeconds=0)
    db.documents.create_index([("user_id", ASCENDING), ("content_hash", ASCENDING)], unique=True)
    db.chunks.create_index([("user_id", ASCENDING), ("document_id", ASCENDING)])
    db.parents.create_index([("user_id", ASCENDING), ("document_id", ASCENDING)])
    db.conversations.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    db.messages.create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    db.lawyer_requests.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    db.approvals.create_index("expires_at", expireAfterSeconds=0)


def search_index_models(settings: Settings) -> list[SearchIndexModel]:
    """The two Atlas indexes. Every filter used by a retriever must be listed here."""
    return [
        SearchIndexModel(
            name=settings.vector_index_name,
            type="vectorSearch",
            definition={
                "fields": [
                    {
                        "type": "vector",
                        "path": "embedding",
                        "numDimensions": settings.embedding_dimensions,
                        "similarity": "cosine",
                    },
                    {"type": "filter", "path": "user_id"},
                    {"type": "filter", "path": "document_id"},
                ]
            },
        ),
        SearchIndexModel(
            name=settings.text_index_name,
            type="search",
            definition={
                "mappings": {
                    "dynamic": False,
                    "fields": {
                        "text": {"type": "string", "analyzer": "lucene.english"},
                        "user_id": {"type": "token"},
                        "document_id": {"type": "token"},
                    },
                }
            },
        ),
    ]


def ensure_search_indexes(db: Db, settings: Settings) -> list[str]:
    """Create missing Atlas indexes and return their names. They take a minute to build."""
    if "chunks" not in db.list_collection_names():
        db.create_collection("chunks")
    existing = {index["name"] for index in db.chunks.list_search_indexes()}
    missing = [m for m in search_index_models(settings) if m.document["name"] not in existing]
    if missing:
        db.chunks.create_search_indexes(missing)
    return [model.document["name"] for model in missing]
