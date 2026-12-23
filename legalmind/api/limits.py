"""Rate limits and upload size, enforced before any work is done."""

import threading
import time
from collections import deque
from collections.abc import Callable

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from legalmind.errors import TooManyRequestsError

WINDOW_SECONDS = 60


class RateLimiter:
    """Sliding window per key, held in this process. Several workers each keep their own."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._cleaned = clock()

    def check(self, key: str, limit: int) -> None:
        now = self._clock()
        with self._lock:
            if now - self._cleaned > WINDOW_SECONDS:
                self._cleaned = now
                self._hits = {
                    k: hits for k, hits in self._hits.items() if now - hits[-1] < WINDOW_SECONDS
                }
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= limit:
                raise TooManyRequestsError("Too many requests. Please wait a minute and try again.")
            hits.append(now)


class BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Stops reading a request once it passes the limit, even without a Content-Length."""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        received, exceeded, started = 0, False, False

        async def limited() -> Message:
            nonlocal received, exceeded
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                exceeded = True
                raise BodyTooLarge
            return message

        async def replaced(message: Message) -> None:
            # Frameworks turn the exception into their own reply, which is replaced here.
            nonlocal started
            if not exceeded:
                await send(message)
            elif not started:
                started = True
                await self._refuse(send)

        try:
            await self._app(scope, limited, replaced)
        except BodyTooLarge:
            if not started:
                await self._refuse(send)

    @staticmethod
    async def _refuse(send: Send) -> None:
        body = b'{"error":{"code":"file_too_large","message":"This file is too large."}}'
        headers = [(b"content-type", b"application/json"), (b"connection", b"close")]
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})
