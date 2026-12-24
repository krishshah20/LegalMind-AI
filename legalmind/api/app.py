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

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException

from legalmind.accounts import Tokens, User
from legalmind.agent.prompts import AUDIENCES
from legalmind.agent.schemas import PlanStep, ToolName
from legalmind.api import schemas as s
from legalmind.api.limits import BodyLimit, RateLimiter
from legalmind.api.web import add_web_app
from legalmind.config import Settings, get_settings
from legalmind.errors import AppError, AuthError
from legalmind.languages import language_of
from legalmind.lawyers.directory import Hiring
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


def _profile(user: User) -> s.UserResponse:
    return s.UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        language=user.language,
        created_at=user.created_at,
    )


@auth.get("/me")
def me(user: UserDep) -> s.UserResponse:
    return _profile(user)


@auth.patch("/me")
def update_me(body: s.ProfileRequest, services: ServicesDep, user: UserDep) -> s.UserResponse:
    return _profile(services.accounts.update_profile(user, body.model_dump(exclude_none=True)))


@auth.post("/password", status_code=204)
def change_password(body: s.PasswordChange, services: ServicesDep, user: UserDep) -> None:
    """Also ends every other session of this user."""
    services.accounts.change_password(user, body.current_password, body.new_password)


@auth.post("/password/forgot", status_code=202, dependencies=[Depends(client_limit)])
def forgot_password(
    body: s.ForgotPassword, background: BackgroundTasks, services: ServicesDep
) -> s.Options:
    """The reply is the same for every address, so it does not reveal who has an account."""
    if services.mailer.available:
        background.add_task(_send_reset, services, body.email)
    return _options(services)


@auth.post("/password/reset", status_code=204, dependencies=[Depends(client_limit)])
def reset_password(body: s.ResetPassword, services: ServicesDep) -> None:
    services.accounts.reset_password(body.token, body.password)


def _send_reset(services: Services, email: str) -> None:
    token = services.accounts.create_reset(email)
    if token:
        services.mailer.send(
            email,
            f"Reset your {services.settings.app_name} password",
            f"Open this link to choose a new password:\n\n{services.accounts.reset_url(token)}\n\n"
            f"It works once, for {services.settings.reset_minutes} minutes. If you did not ask for "
            "it, you can ignore this email.",
        )


def _options(services: Services) -> s.Options:
    return s.Options(
        reset_email=services.mailer.available,
        web_search=services.web.available,
        voice=services.speech.available,
        photo_descriptions=services.vision.available,
        max_upload_mb=services.settings.max_upload_mb,
    )


@auth.get("/options")
def options(services: ServicesDep) -> s.Options:
    return _options(services)


# Browsers. The long-lived token is kept in a cookie that scripts cannot read and other sites
# cannot send. Pages hold only the short access token, in memory.

COOKIE = "session"
COOKIE_PATH = "/api/v1/auth"


def _browser(services: Services, response: Response, tokens: Tokens) -> s.BrowserSession:
    response.set_cookie(
        COOKIE,
        tokens.refresh_token,
        max_age=services.settings.refresh_token_days * 86400,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=services.settings.app_env == "production",
    )
    user = services.accounts.authenticate(tokens.access_token)
    return s.BrowserSession(
        access_token=tokens.access_token, expires_in=tokens.expires_in, user=_profile(user)
    )


@auth.post("/browser/register", status_code=201, dependencies=[Depends(client_limit)])
def browser_register(
    body: s.Credentials, services: ServicesDep, response: Response
) -> s.BrowserSession:
    return _browser(services, response, services.accounts.register(body.email, body.password))


@auth.post("/browser/login", dependencies=[Depends(client_limit)])
def browser_login(
    body: s.LoginRequest, services: ServicesDep, response: Response
) -> s.BrowserSession:
    return _browser(services, response, services.accounts.login(body.email, body.password))


@auth.post("/browser/session")
def browser_session(
    request: Request,
    services: ServicesDep,
    response: Response,
    session: Annotated[str, Cookie(max_length=200)] = "",
) -> s.BrowserSession:
    """A new access token from the cookie, when a page opens or the last one has expired."""
    address = request.client.host if request.client else "unknown"
    limit = services.settings.requests_per_minute
    request.app.state.limiter.check(f"session:{address}", limit)
    if not session:
        raise AuthError("Please log in.")
    return _browser(services, response, services.accounts.resume(session))


@auth.post("/browser/logout", status_code=204)
def browser_logout(services: ServicesDep, user: UserDep, response: Response) -> None:
    services.accounts.logout(user)
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")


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


@documents.get("/{document_id}/sections")
def get_sections(document_id: s.Id, services: ServicesDep, user: UserDep) -> list[s.Section]:
    """The text that was read from the document, in order."""
    services.library.get(user.id, document_id)
    return [
        s.Section(page_start=part.page_start, page_end=part.page_end, text=part.text)
        for part in services.library.sections(user.id, document_id)
    ]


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


def _style(user: User) -> str:
    return AUDIENCES.get(user.role or "", "")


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
    result = services.chat.ask(
        user.id,
        body.question,
        body.conversation_id,
        ids,
        web=body.web,
        style=_style(user),
        language=language_of(body.question, user.language),
    )
    return s.ChatResponse(**result)


@chat.post("/chat/stream", dependencies=[AiLimit])
def ask_stream(body: s.ChatRequest, services: ServicesDep, user: UserDep) -> Response:
    """Server-Sent Events: `status`, `token`, then `done` with the full answer, or `error`."""
    ids = _chosen(services, user, body)
    return _stream(
        lambda emit: services.chat.ask(
            user.id,
            body.question,
            body.conversation_id,
            ids,
            emit,
            body.web,
            _style(user),
            language_of(body.question, user.language),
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
    return s.TranscriptionResponse(text=services.speech.transcribe(file.file.read(), user.language))


@chat.post("/speech", dependencies=[AiLimit], response_class=StreamingResponse)
def speak(body: s.SpeechRequest, services: ServicesDep, user: UserDep) -> StreamingResponse:
    """Read a text aloud: 16-bit mono sound at 24,000 samples a second, without a header."""
    sound = services.speech.speak(body.text, language_of(body.text, "en"))
    return StreamingResponse(sound, media_type="application/octet-stream")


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


# Lawyers. All of them are made up.

lawyers = APIRouter(prefix="/lawyers", tags=["Lawyers"])


@lawyers.get("")
def list_lawyers(
    services: ServicesDep,
    user: UserDep,
    text: Annotated[str, Query(max_length=100)] = "",
    area: Annotated[str, Query(max_length=40)] = "",
    city: Annotated[str, Query(max_length=40)] = "",
    language: Annotated[str, Query(max_length=40)] = "",
    max_fee: Annotated[int, Query(ge=0)] = 0,
    hiring: Hiring = "client",
    offset: Annotated[int, Query(ge=0)] = 0,
) -> s.LawyerList:
    found = services.lawyers.search(
        text=text,
        area=area,
        city=city,
        language=language,
        max_fee=max_fee,
        hiring=hiring,
        offset=offset,
    )
    return s.LawyerList(**found)


@lawyers.get("/options")
def lawyer_options(services: ServicesDep, user: UserDep) -> s.LawyerOptions:
    return s.LawyerOptions(**services.lawyers.options())


@lawyers.post("/chat", dependencies=[AiLimit])
def ask_about_lawyers(
    body: s.LawyerQuestion, services: ServicesDep, user: UserDep
) -> s.LawyerReply:
    """Find lawyers for a problem, or ask about a lawyer's practice and past cases."""
    reply = services.lawyer_assistant.reply(
        body.message,
        [{"role": turn.role, "content": turn.content} for turn in body.history],
        body.shown,
        body.hiring,
        language_of(body.message, user.language),
    )
    return s.LawyerReply(**reply)


@lawyers.get("/requests")
def hire_requests(services: ServicesDep, user: UserDep) -> list[s.HireResponse]:
    return [s.HireResponse(**row) for row in services.lawyers.requests(user.id)]


@lawyers.delete("/requests/{request_id}", status_code=204)
def withdraw_request(request_id: s.Id, services: ServicesDep, user: UserDep) -> None:
    services.lawyers.withdraw(user.id, request_id)


@lawyers.get("/{lawyer_id}")
def lawyer_profile(lawyer_id: s.LawyerId, services: ServicesDep, user: UserDep) -> s.LawyerProfile:
    return s.LawyerProfile(**services.lawyers.profile(lawyer_id))


@lawyers.post("/{lawyer_id}/requests", status_code=201)
def send_hire_request(
    lawyer_id: s.LawyerId, body: s.HireRequest, services: ServicesDep, user: UserDep
) -> s.HireResponse:
    row = services.lawyers.send_request(user.id, lawyer_id, body.hiring, body.about)
    return s.HireResponse(**row)


# Single tools, without the planner

tools = APIRouter(tags=["Tools"], dependencies=[AiLimit])


def _run_tool(
    services: Services, user: User, tool: ToolName, query: str, ids: list[str]
) -> s.ToolResponse:
    step = PlanStep(tool=tool, query=query, documents=[], depends_on=[])
    content, citations, notes = services.agent.run_tool(
        user.id, step, ids, _style(user), user.language
    )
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
        title=settings.app_name,
        description="Reads legal documents, compares contracts and cites its sources.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.limiter = RateLimiter()
    for router in (auth, documents, chat, lawyers, tools, diagnostics):
        app.include_router(router, prefix="/api/v1")
    app.include_router(operations)
    add_web_app(app)
    app.add_exception_handler(RequestValidationError, _validation_response)
    app.add_exception_handler(HTTPException, _http_response)
    app.add_exception_handler(AppError, _error_response)
    app.add_exception_handler(PyMongoError, _error_response)
    app.add_middleware(
        BodyLimit, max_bytes=settings.max_upload_mb * 1024 * 1024 + MULTIPART_OVERHEAD
    )
    app.add_middleware(RequestContext)
    return app
