"""Registration, login and sessions.

A refresh token is `<session id>.<secret>`. Only a hash of the secret is stored, and it is
replaced on every use. Presenting an old secret means the token was copied, so the whole
session ends.
"""

import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pymongo.errors import DuplicateKeyError

from legalmind.config import Settings
from legalmind.db import Db, as_utc, now
from legalmind.errors import AuthError, ConflictError

logger = logging.getLogger(__name__)

ALGORITHM = "HS256"


@dataclass(frozen=True)
class User:
    id: str
    email: str
    session_id: str


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_in: int


def _hash(secret: str) -> str:
    # The secret is 256 random bits, so a fast hash is enough. Passwords use Argon2.
    return hashlib.sha256(secret.encode()).hexdigest()


class Accounts:
    def __init__(self, db: Db, settings: Settings):
        self._db = db
        self._settings = settings
        self._hasher = PasswordHasher()
        self._secret = settings.jwt_secret.get_secret_value()
        if not self._secret:
            logger.warning("JWT_SECRET is not set. Everyone is logged out when the app restarts.")
            self._secret = secrets.token_urlsafe(48)
        # Checked when the email is unknown, so timing does not reveal who has an account.
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    def register(self, email: str, password: str) -> Tokens:
        user_id = uuid.uuid4().hex
        try:
            self._db.users.insert_one(
                {
                    "_id": user_id,
                    "email": email.strip().lower(),
                    "password_hash": self._hasher.hash(password),
                    "created_at": now(),
                }
            )
        except DuplicateKeyError as error:
            raise ConflictError("An account with this email already exists.") from error
        return self._start_session(user_id)

    def login(self, email: str, password: str) -> Tokens:
        user = self._db.users.find_one({"email": email.strip().lower()})
        stored = user["password_hash"] if user else self._dummy_hash
        try:
            self._hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            user = None
        if user is None:
            raise AuthError("The email or password is incorrect.")
        if self._hasher.check_needs_rehash(stored):
            self._db.users.update_one(
                {"_id": user["_id"]}, {"$set": {"password_hash": self._hasher.hash(password)}}
            )
        return self._start_session(user["_id"])

    def refresh(self, refresh_token: str) -> Tokens:
        session_id, _, secret = refresh_token.partition(".")
        session = self._db.sessions.find_one({"_id": session_id})
        if session is None or as_utc(session["expires_at"]) <= now():
            raise AuthError("Your session has ended. Please log in again.")
        new_secret = secrets.token_urlsafe(32)
        # The old hash is part of the filter, so two parallel uses cannot both succeed.
        updated = self._db.sessions.update_one(
            {"_id": session_id, "refresh_hash": _hash(secret)},
            {"$set": {"refresh_hash": _hash(new_secret)}},
        )
        if updated.modified_count != 1:
            self._db.sessions.delete_one({"_id": session_id})
            logger.warning("Refresh token reused, session ended")
            raise AuthError("Your session has ended. Please log in again.")
        return self._tokens(session["user_id"], session_id, new_secret)

    def logout(self, user: User) -> None:
        self._db.sessions.delete_one({"_id": user.session_id, "user_id": user.id})

    def authenticate(self, access_token: str) -> User:
        try:
            claims = jwt.decode(
                access_token,
                self._secret,
                algorithms=[ALGORITHM],
                options={"require": ["exp", "sub", "sid"]},
            )
        except jwt.PyJWTError as error:
            raise AuthError("Please log in again.") from error
        # Checked on every request, so logging out takes effect at once.
        session = self._db.sessions.find_one({"_id": claims["sid"], "user_id": claims["sub"]})
        user = self._db.users.find_one({"_id": claims["sub"]}) if session else None
        if session is None or user is None or as_utc(session["expires_at"]) <= now():
            raise AuthError("Please log in again.")
        return User(user["_id"], user["email"], session["_id"])

    def _start_session(self, user_id: str) -> Tokens:
        session_id, secret = uuid.uuid4().hex, secrets.token_urlsafe(32)
        self._db.sessions.insert_one(
            {
                "_id": session_id,
                "user_id": user_id,
                "refresh_hash": _hash(secret),
                "created_at": now(),
                "expires_at": now() + timedelta(days=self._settings.refresh_token_days),
            }
        )
        return self._tokens(user_id, session_id, secret)

    def _tokens(self, user_id: str, session_id: str, secret: str) -> Tokens:
        lifetime = timedelta(minutes=self._settings.access_token_minutes)
        claims = {"sub": user_id, "sid": session_id, "iat": now(), "exp": now() + lifetime}
        return Tokens(
            jwt.encode(claims, self._secret, algorithm=ALGORITHM),
            f"{session_id}.{secret}",
            int(lifetime.total_seconds()),
        )
