"""HTTP request and response contracts, independent of route composition."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import Citation


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WatchConfiguration(RequestModel):
    path: str = Field(default="", max_length=4096)
    enabled: bool


class Approval(RequestModel):
    approved: bool
    updated: str = Field(min_length=1)


class MatchDecision(RequestModel):
    invoice_line: int = Field(ge=0)
    order_document: str
    order_line: int = Field(ge=0)
    label: bool
    updated: str


class DraftEdit(RequestModel):
    subject: str = Field(min_length=1, max_length=300, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=20000)
    approved: bool = False


class Question(RequestModel):
    question: str = Field(min_length=1, max_length=1000)


class Answer(RequestModel):
    answer: str = Field(max_length=4000)
    citations: list[Citation] = Field(min_length=1, max_length=20)


class Speech(RequestModel):
    text: str = Field(min_length=1, max_length=1200)


class FindingDecision(RequestModel):
    decision: str = Field(pattern=r"^(approved|rejected|resolved)$")
    note: str = Field(min_length=1, max_length=2000)
    updated: str


class RetentionAction(RequestModel):
    days: int = Field(default=90, ge=1, le=36500)
    confirmation: str


class ClearWorkspace(RequestModel):
    confirmation: str
    document_count: int = Field(ge=0)


class OperationStatus(BaseModel):
    ok: bool


class DocumentCreated(BaseModel):
    id: str


class WatchStatus(BaseModel):
    path: str
    enabled: bool
    available: bool
    worker_running: bool


class AnswerReference(BaseModel):
    document_id: str
    page: int = Field(ge=1)
    number: str = ""
    excerpt: str = ""


class QuestionAnswer(BaseModel):
    answer: str
    citations: list[AnswerReference]
    method: Literal["local_model", "deterministic", "deterministic_fallback"]
    model_notice: str | None = None
    model_error: str | None = None
