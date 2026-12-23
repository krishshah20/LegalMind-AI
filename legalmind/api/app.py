"""The HTTP API. Routes check input and permissions, services do the work."""

import json
import logging
import queue
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from contextvars import copy_context
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException

from legalmind.accounts import Tokens, User
from legalmind.agent.schemas import PlanStep, ToolName
from legalmind.api import schemas as s
from legalmind.api.limits import BodyLimit, RateLimiter
from legalmind.config import Settings, get_settings
from legalmind.errors import AppError, AuthError
from legalmind.logs import configure_logging, get_request_id, new_request_id
from legalmind.metrics import REQUEST_SECONDS
from legalmind.services import Services

logger = logging.getLogger(__name__)

MULTIPART_OVERHEAD = 64 * 1024


# What every route depends on


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    services.prepare()
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def client_limit(request: Request, services: ServicesDep) -> None:
    """For routes used before login, where the address is all there is to go by."""
    address = request.client.host if request.client else "unknown"
    limiter: RateLimiter = request.app.state.limiter
    limiter.check(f"auth:{address}", services.settings.auth_requests_per_minute)


def current_user(
    request: Request,
    services: ServicesDep,
    token: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> User:
    if token is None:
        raise AuthError("Please log in.")
    user = services.accounts.authenticate(token.credentials)
    request.app.state.limiter.check(f"user:{user.id}", services.settings.requests_per_minute)
    return user


UserDep = Annotated[User, Depends(current_user)]


def ai_limit(request: Request, services: ServicesDep, user: UserDep) -> None:
    request.app.state.limiter.check(f"ai:{user.id}", services.settings.ai_requests_per_minute)


AiLimit = Depends(ai_limit)


# Accounts

auth = APIRouter(prefix="/auth", tags=["Accounts"])


def _tokens(tokens: Tokens) -> s.TokenResponse:
    return s.TokenResponse(**vars(tokens))


@auth.post("/register", status_code=201, dependencies=[Depends(client_limit)])
def register(body: s.Credentials, services: ServicesDep) -> s.TokenResponse:
    return _tokens(services.accounts.register(body.email, body.password))


@auth.post("/login", dependencies=[Depends(client_limit)])
def login(body: s.LoginRequest, services: ServicesDep) -> s.TokenResponse:
    return _tokens(services.accounts.login(body.email, body.password))


@auth.post("/refresh", dependencies=[Depends(client_limit)])
def refresh(body: s.RefreshRequest, services: ServicesDep) -> s.TokenResponse:
    return _tokens(services.accounts.refresh(body.refresh_token))


@auth.post("/logout", status_code=204)
def logout(services: ServicesDep, user: UserDep) -> None:
    services.accounts.logout(user)


@auth.get("/me")
def me(user: UserDep) -> s.UserResponse:
    return s.UserResponse(id=user.id, email=user.email)


# Documents

documents = APIRouter(prefix="/documents", tags=["Documents"])


@documents.post("", status_code=202)
def upload(
    file: UploadFile, background: BackgroundTasks, services: ServicesDep, user: UserDep
) -> s.DocumentResponse:
    """Accepts the file at once. Poll the document until its status is `ready` or `failed`."""
    row, created = services.library.add(user.id, file.filename or "document", file.file.read())
    if created:
        background.add_task(services.library.process, user.id, row["_id"])
    return s.DocumentResponse.of(row)


@documents.get("")
def list_documents(services: ServicesDep, user: UserDep) -> list[s.DocumentResponse]:
    return [s.DocumentResponse.of(row) for row in services.library.list_all(user.id)]


@documents.get("/{document_id}")
def get_document(document_id: s.Id, services: ServicesDep, user: UserDep) -> s.DocumentResponse:
    return s.DocumentResponse.of(services.library.get(user.id, document_id))


@documents.delete("/{document_id}", status_code=204)
def delete_document(document_id: s.Id, services: ServicesDep, user: UserDep) -> None:
    services.library.delete(user.id, document_id)


def _chosen(services: Services, user: User, body: s.Filters) -> list[str]:
    return services.library.matching(
        user.id,
        body.document_ids,
        file_types=body.file_types,
        uploaded_after=body.uploaded_after,
        uploaded_before=body.uploaded_before,
    )


# Chat

chat = APIRouter(tags=["Chat"])


def _event(name: str, data: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def _stream(work: Callable[[Callable[[dict[str, Any]], None]], dict[str, Any]]) -> Response:
    """Run in a thread, so an answer is finished and saved even if the browser leaves."""
    events: queue.Queue[str | None] = queue.Queue()

    def run() -> None:
        try:
            result = work(lambda event: events.put(_event(event["type"], event)))
            events.put(_event("done", s.ChatResponse(**result).model_dump()))
        except Exception as error:
            events.put(_event("error", _describe(error)[1]))
        finally:
            events.put(None)

    def read() -> Iterator[str]:
        while (event := events.get()) is not None:
            yield event

    threading.Thread(target=copy_context().run, args=(run,), daemon=True).start()
    return StreamingResponse(
        read(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@chat.post("/chat", dependencies=[AiLimit])
def ask(body: s.ChatRequest, services: ServicesDep, user: UserDep) -> s.ChatResponse:
    ids = _chosen(services, user, body)
    result = services.chat.ask(user.id, body.question, body.conversation_id, ids, web=body.web)
    return s.ChatResponse(**result)


@chat.post("/chat/stream", dependencies=[AiLimit])
def ask_stream(body: s.ChatRequest, services: ServicesDep, user: UserDep) -> Response:
    """Server-Sent Events: `status`, `token`, then `done` with the full answer, or `error`."""
    ids = _chosen(services, user, body)
    return _stream(
        lambda emit: services.chat.ask(
            user.id, body.question, body.conversation_id, ids, emit, body.web
        )
    )


@chat.post("/chat/approvals/{approval_id}", dependencies=[AiLimit])
def decide(
    approval_id: s.Id, body: s.ApprovalRequest, services: ServicesDep, user: UserDep
) -> s.ChatResponse:
    """Approve or reject an action that the agent paused for."""
    return s.ChatResponse(**services.chat.decide(user.id, approval_id, body.approved))


@chat.post("/transcriptions", dependencies=[AiLimit])
def transcribe(file: UploadFile, services: ServicesDep, user: UserDep) -> s.TranscriptionResponse:
    """Turn a spoken question into text. It is returned for checking, not answered."""
    return s.TranscriptionResponse(text=services.speech.transcribe(file.file.read()))


@chat.get("/conversations")
def list_conversations(services: ServicesDep, user: UserDep) -> list[s.ConversationResponse]:
    return [
        s.ConversationResponse(**{**row, "id": row["_id"]})
        for row in services.chat.list_all(user.id)
    ]


@chat.get("/conversations/{conversation_id}")
def get_messages(
    conversation_id: s.Id, services: ServicesDep, user: UserDep
) -> list[s.MessageResponse]:
    return [s.MessageResponse(**row) for row in services.chat.messages(user.id, conversation_id)]


@chat.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: s.Id, services: ServicesDep, user: UserDep) -> None:
    services.chat.delete(user.id, conversation_id)


# Single tools, without the planner

tools = APIRouter(tags=["Tools"], dependencies=[AiLimit])


def _run_tool(
    services: Services, user: User, tool: ToolName, query: str, ids: list[str]
) -> s.ToolResponse:
    step = PlanStep(tool=tool, query=query, documents=[], depends_on=[])
    content, citations, notes = services.agent.run_tool(user.id, step, ids)
    return s.ToolResponse(
        content=content, citations=[s.Citation(**item) for item in citations], notes=notes
    )


@tools.post("/questions")
def question(body: s.SearchRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(services, user, "legal_qa", body.query, _chosen(services, user, body))


@tools.post("/summaries")
def summarise(body: s.DocumentRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(services, user, "summarise", "Summarise.", [body.document_id])


@tools.post("/comparisons")
def compare(body: s.ComparisonRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(services, user, "compare", body.focus, body.document_ids)


@tools.post("/extractions")
def extract(body: s.ExtractionRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(services, user, "extract", body.query, [body.document_id])


@tools.post("/contract-reviews")
def review(body: s.DocumentRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(services, user, "analyse_contract", "Review.", [body.document_id])


@tools.post("/search")
def search(body: s.SearchRequest, services: ServicesDep, user: UserDep) -> s.ToolResponse:
    return _run_tool(
        services, user, "cross_document_search", body.query, _chosen(services, user, body)
    )


# Uses no model quota, so it has only the general limit.
diagnostics = APIRouter(tags=["Diagnostics"])


@diagnostics.post("/retrieval/diagnose")
def diagnose(
    body: s.DiagnosticsRequest, services: ServicesDep, user: UserDep
) -> s.DiagnosticsResponse:
    """What each retrieval stage found, and how long it took."""
    scope = services.library.scope(user.id, _chosen(services, user, body))
    result = services.retrieval.retrieve(body.query, scope, body.top_k, body.mode)
    limit = body.top_k or services.settings.top_k
    return s.DiagnosticsResponse(
        mode=result.diagnostics.mode,
        seconds=result.diagnostics.seconds,
        skipped=result.diagnostics.skipped,
        chunks=[s.DiagnosticChunk(**vars(chunk)) for chunk in result.chunks[:limit]],
    )


# Operations

operations = APIRouter(tags=["Operations"])


@operations.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@operations.get("/health/ready")
def ready(request: Request, response: Response) -> dict[str, Any]:
    result: dict[str, Any] = request.app.state.services.readiness()
    response.status_code = 200 if result["ready"] else 503
    return result


@operations.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Errors


def _describe(error: Exception) -> tuple[int, dict[str, Any]]:
    """The one place that decides what a user sees when something fails."""
    status, code, message = 500, "internal_error", "Something went wrong. Please try again."
    if isinstance(error, AppError):
        status, code, message = error.status, error.code, str(error)
        logger.info("Request refused", extra={"code": code})
    elif isinstance(error, PyMongoError):
        status, code = 503, "database_unavailable"
        message = "The database is not available. Please try again shortly."
        logger.error("Database error", exc_info=error)
    else:
        logger.error("Unexpected error", exc_info=error)
    return status, {"error": {"code": code, "message": message, "request_id": get_request_id()}}


def _error_response(request: Request, error: Exception) -> JSONResponse:
    status, body = _describe(error)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(body, status, headers)


def _validation_response(request: Request, error: Exception) -> JSONResponse:
    # The rejected input is left out, because it can contain a password.
    problems = [
        f"{'.'.join(str(part) for part in item['loc'][1:])}: {item['msg']}"
        for item in error.errors()  # type: ignore[attr-defined]
    ]
    body = {
        "code": "invalid_request",
        "message": "; ".join(problems) or "Invalid request.",
        "request_id": get_request_id(),
    }
    return JSONResponse({"error": body}, 422)


def _http_response(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101
    body = {
        "code": "http_error",
        "message": str(error.detail),
        "request_id": get_request_id(),
    }
    return JSONResponse({"error": body}, error.status_code, error.headers)


class RequestContext:
    """Gives each request an ID, and records how long it took."""

    def __init__(self, app: Any):
        self._app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id, started, status = new_request_id(), time.perf_counter(), 500
        started_reply = False

        async def tagged(message: Any) -> None:
            nonlocal status, started_reply
            if message["type"] == "http.response.start":
                started_reply = True
                status = message["status"]
                extra = [
                    (b"x-request-id", request_id.encode()),
                    (b"x-content-type-options", b"nosniff"),
                ]
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        try:
            await self._app(scope, receive, tagged)
        except Exception as error:
            if started_reply:
                raise
            # Answered here, because the framework's own handler runs outside this middleware
            # and its reply would have no request ID.
            code, body = _describe(error)
            await JSONResponse(body, code)(scope, receive, tagged)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            elapsed = time.perf_counter() - started
            REQUEST_SECONDS.labels(scope["method"], route, str(status)).observe(elapsed)
            logger.info(
                "Request finished",
                extra={"route": route, "status": status, "seconds": round(elapsed, 3)},
            )


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or (services.settings if services else get_settings())
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = services or Services(settings)
        try:
            app.state.services.prepare()
        except PyMongoError:
            logger.exception("The database is not reachable. The next request tries again.")
        yield

    app = FastAPI(
        title="LegalMind AI",
        description="Reads legal documents, compares contracts and cites its sources.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.limiter = RateLimiter()
    for router in (auth, documents, chat, tools, diagnostics):
        app.include_router(router, prefix="/api/v1")
    app.include_router(operations)
    app.add_exception_handler(RequestValidationError, _validation_response)
    app.add_exception_handler(HTTPException, _http_response)
    app.add_exception_handler(AppError, _error_response)
    app.add_exception_handler(PyMongoError, _error_response)
    app.add_middleware(
        BodyLimit, max_bytes=settings.max_upload_mb * 1024 * 1024 + MULTIPART_OVERHEAD
    )
    app.add_middleware(RequestContext)
    return app
