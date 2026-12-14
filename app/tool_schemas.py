"""Typed results returned by qualification tools."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import Tier


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CrmLookupResult(ToolResult):
    status: Literal["ok", "unavailable", "invalid_input"]
    is_duplicate: bool | None = None
    match_type: Literal["crm_account_domain", "previous_email"] | None = None
    company_name: str | None = None
    account_status: str | None = None
    account_owner: str | None = None
    message: str = Field(max_length=300)


class DomainVerificationResult(ToolResult):
    status: Literal["verified", "unverified", "unknown", "invalid_input"]
    domain: str | None = None
    mx_records: list[str] = Field(default_factory=list)
    message: str = Field(max_length=300)


class WebsiteEnrichmentResult(ToolResult):
    status: Literal["ok", "not_found", "unavailable", "unsafe_url", "invalid_input"]
    domain: str | None = None
    title: str | None = Field(default=None, max_length=250)
    description: str | None = Field(default=None, max_length=500)
    company_summary: str | None = Field(default=None, max_length=500)
    message: str = Field(max_length=300)


class IcpScoreResult(ToolResult):
    status: Literal["completed", "needs_review"]
    score: int | None = Field(default=None, ge=0, le=100)
    tier: Tier | None = None
    points: dict[str, int] = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    message: str = Field(max_length=300)
