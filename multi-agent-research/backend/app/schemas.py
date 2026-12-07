from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    ext: str
    size_bytes: int
    char_count: int
    chunk_count: int
    created_at: datetime


class RunCreate(BaseModel):
    topic: str


class OutlineUpdate(BaseModel):
    sub_questions: list[str] = Field(default_factory=list)


class SubQuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    position: int
    text: str
    origin: str


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    agent: str
    position: int
    status: str
    detail: str | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rank: int
    filename: str
    page: int | None
    score: float
    snippet: str
    sub_question_id: str


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    topic: str
    status: str
    error_code: str | None
    created_at: datetime


class RunDetail(RunSummary):
    error_message: str | None
    report_markdown: str | None
    review_issues: list | None
    sub_questions: list[SubQuestionOut]
    steps: list[StepOut]
    evidence: list[EvidenceOut]
