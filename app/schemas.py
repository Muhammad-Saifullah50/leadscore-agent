"""Request and response contracts shared by the API and qualification workflow."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Tier = Literal["Hot", "Warm", "Disqualified"]
ProcessingStatus = Literal["completed", "needs_review", "failed"]
TraceStatus = Literal["started", "completed", "failed", "skipped"]
Seniority = Literal["executive", "director", "manager", "ic_or_student"]
CompanyFit = Literal["strong", "moderate", "poor"]
BuyingIntent = Literal["high", "medium", "low"]


class InboundLead(BaseModel):
    """Validated fields submitted by a visitor in the public demo."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    company_name: str = Field(min_length=1, max_length=200)
    job_title: str = Field(min_length=2, max_length=120)
    message: str = Field(default="", max_length=2000)


class TraceEntry(BaseModel):
    """One visible event from the agent or a qualification tool."""

    occurred_at: datetime
    step: str = Field(min_length=1, max_length=80)
    tool_name: str | None = Field(default=None, max_length=80)
    status: TraceStatus
    message: str = Field(min_length=1, max_length=500)


class QualificationReport(BaseModel):
    """Qualification result, including partial evidence when review is needed."""

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    created_at: datetime
    lead: InboundLead
    processing_status: ProcessingStatus
    extracted_domain: str | None = None
    is_duplicate: bool | None = None
    domain_verified: bool | None = None
    seniority: Seniority | None = None
    company_fit: CompanyFit | None = None
    buying_intent: BuyingIntent | None = None
    company_summary: str | None = Field(default=None, max_length=500)
    icp_score: int | None = Field(default=None, ge=0, le=100)
    tier: Tier | None = None
    reasoning: str = Field(default="", max_length=2000)
    recommended_action: str = Field(default="", max_length=500)
    error_code: str | None = Field(default=None, max_length=80)
    error_message: str | None = Field(default=None, max_length=500)
    trace: list[TraceEntry] = Field(default_factory=list)


class LeadListResponse(BaseModel):
    """Paginated public dashboard results."""

    items: list[QualificationReport]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
