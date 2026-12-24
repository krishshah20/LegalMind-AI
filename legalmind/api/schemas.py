"""Request and response bodies."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from legalmind.accounts import Role
from legalmind.config import RetrievalMode
from legalmind.ingestion.extract import FileType
from legalmind.languages import Language
from legalmind.lawyers.directory import Hiring

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Id = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Ids = Annotated[list[Id], Field(max_length=100)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


# The upper limit keeps hashing cost bounded.
NewPassword = Annotated[str, Field(min_length=10, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class Credentials(Body):
    email: EmailStr
    password: NewPassword


class LoginRequest(Body):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(Body):
    refresh_token: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class UserResponse(BaseModel):
    id: str
    email: str
    name: str = ""
    role: Role | None = None
    language: Language = "en"
    created_at: datetime | None = None


class BrowserSession(BaseModel):
    """For browsers. The refresh token is in a cookie that scripts cannot read."""

    access_token: str
    expires_in: int
    user: UserResponse


class ProfileRequest(Body):
    name: Name | None = None
    role: Role | None = None
    language: Language | None = None


class PasswordChange(Body):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: NewPassword


class ForgotPassword(Body):
    email: EmailStr


class ResetPassword(Body):
    token: str = Field(min_length=20, max_length=200)
    password: NewPassword


class Options(BaseModel):
    """What this installation can do, so the interface offers nothing that cannot work."""

    reset_email: bool
    web_search: bool
    voice: bool
    photo_descriptions: bool
    max_upload_mb: int


class DocumentResponse(BaseModel):
    id: str
    filename: str
    file_type: str
    size: int
    status: Literal["processing", "ready", "failed"]
    error: str | None
    warnings: list[str]
    pages: int
    ocr_pages: int
    chunks: int
    created_at: datetime

    @classmethod
    def of(cls, row: dict[str, Any]) -> "DocumentResponse":
        return cls(**{"ocr_pages": 0, **row, "id": row["_id"]})


class Section(BaseModel):
    page_start: int
    page_end: int
    text: str


class Citation(BaseModel):
    marker: str
    document_id: str
    filename: str
    page_start: int
    page_end: int
    text: str
    url: str | None = None  # set for web pages, which have no document or pages


class Filters(Body):
    document_ids: Ids = []
    file_types: Annotated[list[FileType], Field(max_length=4)] = []
    uploaded_after: datetime | None = None
    uploaded_before: datetime | None = None


class ChatRequest(Filters):
    question: Text
    conversation_id: Id | None = None
    web: bool = Field(default=False, description="Allow a web search for this question.")


class ApprovalRequest(Body):
    approved: bool


class ChatResponse(BaseModel):
    conversation_id: str
    approval_id: str | None
    content: str
    citations: list[Citation]
    notes: list[str]
    tools: list[str]
    model: str | None
    used_fallback: bool
    input_tokens: int
    output_tokens: int


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    citations: list[Citation] = []
    notes: list[str] = []
    tools: list[str] = []
    model: str | None = None
    used_fallback: bool = False
    approval_id: str | None = None  # only while the last message waits for an answer


class DocumentRequest(Body):
    document_id: Id


class ComparisonRequest(Body):
    document_ids: Annotated[list[Id], Field(min_length=2, max_length=2)]
    focus: Text = "Compare these documents."


class ExtractionRequest(DocumentRequest):
    query: Text


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)


class TranscriptionResponse(BaseModel):
    text: str


class SearchRequest(Filters):
    query: Text


class ToolResponse(BaseModel):
    content: str
    citations: list[Citation]
    notes: list[str]


class DiagnosticsRequest(SearchRequest):
    mode: RetrievalMode | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class DiagnosticChunk(BaseModel):
    document_id: str
    filename: str
    page_start: int
    page_end: int
    text: str
    score: float
    stages: dict[str, float]


class DiagnosticsResponse(BaseModel):
    mode: str
    seconds: dict[str, float]
    skipped: list[str]
    chunks: list[DiagnosticChunk]


# Lawyers

LawyerId = Annotated[str, StringConstraints(pattern=r"^LAW-\d{3}$")]


class LawyerTurn(Body):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class LawyerQuestion(Body):
    message: Text
    history: list[LawyerTurn] = Field(default=[], max_length=10)
    shown: list[LawyerId] = Field(default=[], max_length=20)
    hiring: Hiring = "client"


class LawyerCase(BaseModel):
    id: str
    area: str
    title: str
    year: int
    court: str
    outcome: str
    summary: str


class LawyerReview(BaseModel):
    stars: int
    text: str
    year: int


class LawyerCard(BaseModel):
    id: str
    name: str
    enrolment_number: str
    city: str
    state: str
    areas: list[str]
    years_experience: int
    languages: list[str]
    online: bool
    free_legal_aid: bool
    taking_clients: bool
    open_to_law_firms: bool
    fee: int | None
    rating: float | None
    review_count: int | None
    case_count: int
    outcomes: dict[str, int]
    reasons: list[str]


class LawyerProfile(LawyerCard):
    cases: list[LawyerCase]
    reviews: list[LawyerReview]


class LawyerReply(BaseModel):
    text: str
    notice: str
    lawyers: list[LawyerCard]
    cases: list[LawyerCase]


class LawyerList(BaseModel):
    total: int
    lawyers: list[LawyerCard]


class LawyerOptions(BaseModel):
    areas: list[str]
    cities: list[str]
    languages: list[str]


class HireRequest(Body):
    hiring: Hiring
    about: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]


class HireResponse(BaseModel):
    id: str
    lawyer_id: str
    lawyer_name: str
    city: str
    hiring: Hiring
    about: str
    created_at: datetime
