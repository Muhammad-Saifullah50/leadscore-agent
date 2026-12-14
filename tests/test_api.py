from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.schemas import InboundLead, QualificationReport

client = TestClient(app)

VALID_LEAD = {
    "full_name": "Taylor Example",
    "email": "taylor@example.com",
    "company_name": "Example Systems",
    "job_title": "VP of Engineering",
    "message": "We are evaluating developer infrastructure.",
}


def sample_report() -> QualificationReport:
    return QualificationReport(
        run_id=uuid4(),
        created_at=datetime.now(UTC),
        lead=InboundLead.model_validate(VALID_LEAD),
        processing_status="completed",
        extracted_domain="example.com",
        is_duplicate=False,
        domain_verified=True,
        seniority="executive",
        company_fit="strong",
        buying_intent="high",
        icp_score=100,
        tier="Hot",
        reasoning="Strong fit based on the submitted evidence.",
        recommended_action="Route to sales.",
    )


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:3000", "http://127.0.0.1:3000"],
)
def test_cors_allows_both_local_frontend_origins(origin: str) -> None:
    response = client.options(
        "/api/v1/qualify",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_qualification_returns_backend_not_ready_when_neon_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def database_unavailable() -> None:
        raise database.DatabaseNotReady("database is unavailable")

    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    monkeypatch.setattr("app.main.database.ensure_database_initialized", database_unavailable)

    response = client.post("/api/v1/qualify", json=VALID_LEAD)

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "backend_not_ready",
            "message": "Backend is not ready yet. Please retry shortly.",
        }
    }


def test_database_unavailable_fails_closed_before_agent_invocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    agent_runner = AsyncMock()

    def database_unavailable() -> None:
        raise database.DatabaseNotReady("database is unavailable")

    monkeypatch.setattr("app.main.database.ensure_database_initialized", database_unavailable)
    monkeypatch.setattr("app.main.agent.qualify_lead", agent_runner)

    response = client.post("/api/v1/qualify", json=VALID_LEAD)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "backend_not_ready"
    agent_runner.assert_not_awaited()


def test_exhausted_daily_quota_returns_429_without_invoking_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    monkeypatch.setattr("app.main.database.ensure_database_initialized", lambda: None)
    monkeypatch.setattr(
        "app.main.database.reserve_daily_slot_and_create_run",
        lambda **_kwargs: False,
    )
    agent_runner = AsyncMock()
    monkeypatch.setattr("app.main.agent.qualify_lead", agent_runner)

    response = client.post("/api/v1/qualify", json=VALID_LEAD)

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "daily_limit_reached"
    agent_runner.assert_not_awaited()


def test_tenth_submission_is_admitted_and_eleventh_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    monkeypatch.setattr("app.main.database.ensure_database_initialized", lambda: None)
    reservation_count = 0

    def reserve_slot(**_kwargs: object) -> bool:
        nonlocal reservation_count
        reservation_count += 1
        return reservation_count <= 10

    monkeypatch.setattr(
        "app.main.database.reserve_daily_slot_and_create_run",
        reserve_slot,
    )

    async def qualify(lead: InboundLead, run_id: object) -> QualificationReport:
        report = sample_report()
        return report.model_copy(update={"run_id": run_id, "lead": lead})

    agent_runner = AsyncMock(side_effect=qualify)
    monkeypatch.setattr("app.main.agent.qualify_lead", agent_runner)

    responses = [client.post("/api/v1/qualify", json=VALID_LEAD) for _ in range(11)]

    assert [response.status_code for response in responses[:10]] == [200] * 10
    assert responses[10].status_code == 429
    assert reservation_count == 11
    assert agent_runner.await_count == 10


def test_admitted_submission_invokes_agent_and_returns_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_HMAC_SECRET", "test-secret")
    monkeypatch.setattr("app.main.database.ensure_database_initialized", lambda: None)
    monkeypatch.setattr(
        "app.main.database.reserve_daily_slot_and_create_run",
        lambda **_kwargs: True,
    )
    report = sample_report()
    agent_runner = AsyncMock(return_value=report)
    monkeypatch.setattr("app.main.agent.qualify_lead", agent_runner)

    response = client.post("/api/v1/qualify", json=VALID_LEAD)

    assert response.status_code == 200
    assert response.json()["run_id"] == str(report.run_id)
    agent_runner.assert_awaited_once()
    assert agent_runner.await_args.kwargs["run_id"] is not None


def test_dashboard_routes_report_backend_not_ready_when_database_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def database_unavailable() -> None:
        raise database.DatabaseNotReady("database is unavailable")

    monkeypatch.setattr("app.main.database.ensure_database_initialized", database_unavailable)
    list_response = client.get("/api/v1/leads")
    detail_response = client.get("/api/v1/leads/00000000-0000-0000-0000-000000000001")

    assert list_response.status_code == 503
    assert detail_response.status_code == 503


def test_invalid_email_is_rejected_before_qualification() -> None:
    response = client.post(
        "/api/v1/qualify",
        json={
            "full_name": "Taylor Example",
            "email": "not-an-email",
            "company_name": "Example Systems",
            "job_title": "VP of Engineering",
            "message": "",
        },
    )

    assert response.status_code == 422


def test_extra_input_fields_are_rejected() -> None:
    response = client.post(
        "/api/v1/qualify",
        json={
            "full_name": "Taylor Example",
            "email": "taylor@example.com",
            "company_name": "Example Systems",
            "job_title": "VP of Engineering",
            "message": "",
            "icp_score": 100,
        },
    )

    assert response.status_code == 422


def test_list_leads_applies_filters_and_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = sample_report()
    monkeypatch.setattr("app.main.database.ensure_database_initialized", lambda: None)
    list_reports = lambda **kwargs: (3, [report])
    monkeypatch.setattr("app.main.database.list_qualification_reports", list_reports)

    response = client.get("/api/v1/leads?limit=1&offset=2&tier=Hot&status=completed")

    assert response.status_code == 200
    assert response.json()["total"] == 3
    assert response.json()["limit"] == 1
    assert response.json()["offset"] == 2
    assert len(response.json()["items"]) == 1


def test_get_lead_returns_404_for_unknown_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.main.database.ensure_database_initialized", lambda: None)
    monkeypatch.setattr("app.main.database.get_qualification_report", lambda _run_id: None)

    response = client.get(f"/api/v1/leads/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "lead_not_found"
