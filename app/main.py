"""FastAPI application entry point."""

import logging
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import agent, database
from app.agent import QualificationBackendUnavailable
from app.database import DatabaseNotReady
from app.rate_limit import RateLimitConfigurationError, hash_client_ip, resolve_client_ip
from app.schemas import (
    ErrorResponse,
    HealthResponse,
    InboundLead,
    LeadListResponse,
    ProcessingStatus,
    QualificationReport,
    Tier,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")

app = FastAPI(
    title="CRM Lead Qualifier Agent",
    description="Public portfolio demo for agentic B2B lead qualification.",
    version="0.1.0",
)

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def backend_not_ready() -> JSONResponse:
    """Return the documented fail-closed response for unavailable backend dependencies."""

    body = ErrorResponse(
        error={
            "code": "backend_not_ready",
            "message": "Backend is not ready yet. Please retry shortly.",
        }
    )
    return JSONResponse(status_code=503, content=body.model_dump())


@app.get("/health", response_model=HealthResponse, tags=["health"])
async def health() -> HealthResponse:
    """Liveness check; dependency readiness will be checked by API operations."""

    return HealthResponse(status="ok")


@app.post(
    "/api/v1/qualify",
    response_model=QualificationReport,
    tags=["qualification"],
    responses={
        429: {"model": ErrorResponse, "description": "Daily qualification request limit reached."},
        503: {"model": ErrorResponse, "description": "Backend dependencies are not ready."},
    },
)
async def qualify(
    lead: InboundLead,
    request: Request,
) -> QualificationReport | JSONResponse:
    """Admit a submission durably before invoking the qualification agent."""

    try:
        client_hash = hash_client_ip(resolve_client_ip(request))
        database.ensure_database_initialized()
        run_id = uuid4()
        admitted = database.reserve_daily_slot_and_create_run(
            client_hash=client_hash,
            utc_date=datetime.now(UTC).date(),
            run_id=run_id,
            lead=lead,
        )
    except (DatabaseNotReady, RateLimitConfigurationError):
        return backend_not_ready()

    if not admitted:
        body = ErrorResponse(
            error={
                "code": "daily_limit_reached",
                "message": "The daily qualification submission limit has been reached.",
            }
        )
        return JSONResponse(status_code=429, content=body.model_dump())

    try:
        return await agent.qualify_lead(lead, run_id=run_id)
    except QualificationBackendUnavailable:
        return backend_not_ready()


@app.get(
    "/api/v1/leads",
    response_model=LeadListResponse,
    tags=["dashboard"],
    responses={503: {"model": ErrorResponse, "description": "Database is not ready."}},
)
async def list_leads(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tier: Tier | None = None,
    status: ProcessingStatus | None = None,
) -> LeadListResponse | JSONResponse:
    """Return paginated finalized reports for the public dashboard."""

    try:
        database.ensure_database_initialized()
        total, items = database.list_qualification_reports(
            limit=limit,
            offset=offset,
            tier=tier,
            processing_status=status,
        )
    except DatabaseNotReady:
        return backend_not_ready()
    return LeadListResponse(items=items, total=total, limit=limit, offset=offset)


@app.get(
    "/api/v1/leads/{run_id}",
    response_model=QualificationReport,
    tags=["dashboard"],
    responses={
        404: {"model": ErrorResponse, "description": "No finalized report exists for this run ID."},
        503: {"model": ErrorResponse, "description": "Database is not ready."},
    },
)
async def get_lead(run_id: UUID) -> QualificationReport | JSONResponse:
    """Return a single finalized report for a direct dashboard link."""

    try:
        database.ensure_database_initialized()
        report = database.get_qualification_report(run_id)
    except DatabaseNotReady:
        return backend_not_ready()
    if report is None:
        body = ErrorResponse(
            error={
                "code": "lead_not_found",
                "message": "No completed report was found for this run.",
            }
        )
        return JSONResponse(status_code=404, content=body.model_dump())
    return report
