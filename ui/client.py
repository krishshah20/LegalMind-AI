"""Talks to the LegalMind API and renews the login when it expires."""

import json
from collections.abc import Iterator
from typing import Any

import httpx

TIMEOUT = httpx.Timeout(300, connect=10)  # whole-document tools can take minutes


class ApiError(Exception):
    def __init__(self, message: str, code: str = "", request_id: str = ""):
        super().__init__(message)
        self.code = code
        self.request_id = request_id


class LoggedOut(ApiError):
    pass


class ApiClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/api/v1", timeout=TIMEOUT, transport=transport
        )
        self._tokens: dict[str, Any] = {}

    # Accounts

    def register(self, email: str, password: str) -> None:
        self._log_in("/auth/register", email, password)

    def login(self, email: str, password: str) -> None:
        self._log_in("/auth/login", email, password)

    def logout(self) -> None:
        try:
            self.call("POST", "/auth/logout")
        finally:
            self._tokens = {}

    def _log_in(self, path: str, email: str, password: str) -> None:
        body = {"email": email, "password": password}
        self._tokens = self._read(self._send("POST", path, json=body))

    def _renew(self) -> None:
        body = {"refresh_token": self._tokens.get("refresh_token", "")}
        response = self._send("POST", "/auth/refresh", json=body)
        if response.status_code == 401:
            self._tokens = {}
            raise LoggedOut("Your session has ended. Please log in again.")
        self._tokens = self._read(response)

    # Requests

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._send(method, path, headers=self._headers(), **kwargs)
        if response.status_code == 401:
            self._renew()
            response = self._send(method, path, headers=self._headers(), **kwargs)
        return self._read(response)

    def stream(self, path: str, body: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        """Yield (event, data) pairs from a Server-Sent Events route."""
        self.call("GET", "/auth/me")  # renews the login first, if needed
        try:
            with self._http.stream("POST", path, json=body, headers=self._headers()) as response:
                if response.is_error:
                    response.read()
                    self._read(response)
                name = ""
                for line in response.iter_lines():
                    if line.startswith("event: "):
                        name = line[7:]
                    elif line.startswith("data: "):
                        data = json.loads(line[6:])
                        if name == "error":
                            raise self._error(data)
                        yield name, data
        except httpx.HTTPError as error:
            raise ApiError("The connection to LegalMind was lost. Please try again.") from error

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._tokens.get('access_token', '')}"}

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ApiError("LegalMind's server is not reachable. Is the API running?") from error

    def _read(self, response: httpx.Response) -> Any:
        if response.is_success:
            return response.json() if response.content else None
        try:
            body = response.json()
        except ValueError:
            body = {}
        raise self._error(body)

    @staticmethod
    def _error(body: dict[str, Any]) -> ApiError:
        error = body.get("error", {})
        return ApiError(
            error.get("message", "Something went wrong. Please try again."),
            error.get("code", ""),
            error.get("request_id", ""),
        )
