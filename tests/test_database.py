import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest

from app import database
from app.schemas import InboundLead, QualificationReport


class FakeCursor:
    def __init__(
        self,
        row: dict[str, object] | None = None,
        rows: list[dict[str, object]] | None = None,
    ) -> None:
        self.row = row
        self.rows = rows

    def fetchone(self) -> dict[str, object] | None:
        return self.row

    def fetchall(self) -> list[dict[str, object]]:
        if self.rows is not None:
            return self.rows
        return [self.row] if self.row is not None else []


class FakeConnection:
    def __init__(
        self,
        account_row: dict[str, object] | None = None,
        run_row: dict[str, object] | None = None,
        rate_limit_row: dict[str, object] | None = None,
        report_rows: list[dict[str, object]] | None = None,
        total_row: dict[str, object] | None = None,
    ) -> None:
        self.account_row = account_row
        self.run_row = run_row
        self.rate_limit_row = {"request_count": 1} if rate_limit_row is None else rate_limit_row
        self.report_rows = report_rows or []
        self.total_row = total_row or {"total": len(self.report_rows)}
        self.calls: list[tuple[str, object]] = []

    def execute(self, query: str, params: object = ()) -> FakeCursor:
        self.calls.append((query, params))
        if "INSERT INTO qualification_rate_limits" in query:
            return FakeCursor(self.rate_limit_row)
        if "SELECT COUNT(*) AS total" in query:
            return FakeCursor(self.total_row)
        if "SELECT report_json" in query:
            return FakeCursor(rows=self.report_rows)
        if "FROM crm_accounts" in query:
            return FakeCursor(self.account_row)
        if "FROM qualification_runs" in query:
            return FakeCursor(self.run_row)
        return FakeCursor()


def install_fake_connection(
    monkeypatch: pytest.MonkeyPatch,
    connection: FakeConnection,
) -> FakeConnection:
    @contextmanager
    def fake_context() -> Iterator[FakeConnection]:
        yield connection

    monkeypatch.setattr(database, "_connection", fake_context)
    return connection


def sample_lead() -> InboundLead:
    return InboundLead(
        full_name="Taylor Example",
        email="taylor@customer.example",
        company_name="Customer Example",
        job_title="VP of Engineering",
        message="We are evaluating developer infrastructure.",
    )


def sample_report() -> QualificationReport:
    return QualificationReport(
        run_id=uuid4(),
        created_at=datetime.now(UTC),
        lead=sample_lead(),
        processing_status="completed",
        extracted_domain="customer.example",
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


def test_initialize_database_creates_schema_and_upserts_seed_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())

    database.initialize_database()

    queries = [query for query, _ in connection.calls]
    assert any("CREATE TABLE IF NOT EXISTS crm_accounts" in query for query in queries)
    assert any("CREATE TABLE IF NOT EXISTS qualification_runs" in query for query in queries)
    assert any("CREATE TABLE IF NOT EXISTS qualification_rate_limits" in query for query in queries)
    assert sum("ON CONFLICT (domain) DO UPDATE" in query for query in queries) == len(
        database.CRM_SEED_ACCOUNTS
    )
    assert {account["domain"] for account in database.CRM_SEED_ACCOUNTS} == {
        "northstar.example",
        "apex.example",
    }


def test_database_readiness_check_is_read_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())

    database.check_database_connection()

    assert connection.calls == [("SELECT 1", ())]


def test_stale_started_run_is_reconciled_to_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale_run_id = uuid4()
    connection = install_fake_connection(
        monkeypatch,
        FakeConnection(
            run_row={
                "run_id": stale_run_id,
                "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                "lead_json": sample_lead().model_dump(mode="json"),
            }
        ),
    )

    reconciled = database.reconcile_stale_runs()

    assert reconciled == 1
    select_query, select_params = connection.calls[0]
    assert "processing_status = 'started'" in select_query
    assert "FOR UPDATE SKIP LOCKED" in select_query
    assert select_params[0] < datetime.now(UTC)
    update_query, update_params = connection.calls[1]
    assert "SET processing_status = 'failed'" in update_query
    assert update_params[0].obj["processing_status"] == "failed"
    assert update_params[0].obj["error_code"] == "agent_run_interrupted"
    assert update_params[1] == stale_run_id


def test_create_qualification_run_saves_started_state_and_lead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())
    run_id = uuid4()

    database.create_qualification_run(run_id, sample_lead())

    query, params = connection.calls[0]
    assert "processing_status, lead_json" in query
    assert "'started'" in query
    assert isinstance(params, tuple)
    assert params[0] == run_id
    assert params[2] == "taylor@customer.example"
    assert params[3] == "customer.example"


def test_daily_slot_and_initial_run_are_reserved_in_one_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())
    run_id = uuid4()
    created_at = datetime.now(UTC)

    admitted = database.reserve_daily_slot_and_create_run(
        client_hash="a" * 64,
        utc_date=created_at.date(),
        run_id=run_id,
        lead=sample_lead(),
        created_at=created_at,
    )

    assert admitted is True
    assert len(connection.calls) == 2
    limit_query, limit_params = connection.calls[0]
    assert "ON CONFLICT (client_hash, utc_date) DO UPDATE" in limit_query
    assert "request_count < %s" in limit_query
    assert "RETURNING request_count" in limit_query
    assert limit_params == ("a" * 64, created_at.date(), 10)
    run_query, run_params = connection.calls[1]
    assert "INSERT INTO qualification_runs" in run_query
    assert run_params[0] == run_id


def test_exhausted_daily_limit_does_not_create_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = FakeConnection()
    connection.rate_limit_row = None
    install_fake_connection(monkeypatch, connection)

    admitted = database.reserve_daily_slot_and_create_run(
        client_hash="b" * 64,
        utc_date=datetime.now(UTC).date(),
        run_id=uuid4(),
        lead=sample_lead(),
    )

    assert admitted is False
    assert len(connection.calls) == 1


def test_persist_qualification_report_stores_query_fields_and_jsonb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())
    report = sample_report()

    database.persist_qualification_report(report)

    query, params = connection.calls[0]
    assert "ON CONFLICT (run_id) DO UPDATE" in query
    assert params[0] == report.run_id
    assert params[2] == "taylor@customer.example"
    assert params[4:6] == ("completed", "Hot")
    assert params[6] == 100
    assert params[7].obj["full_name"] == "Taylor Example"
    assert params[8].obj["run_id"] == str(report.run_id)


def test_list_qualification_reports_filters_and_paginates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports = [sample_report(), sample_report()]
    connection = install_fake_connection(
        monkeypatch,
        FakeConnection(
            report_rows=[{"report_json": report.model_dump(mode="json")} for report in reports],
            total_row={"total": 7},
        ),
    )

    total, items = database.list_qualification_reports(
        limit=2,
        offset=4,
        tier="Hot",
        processing_status="completed",
    )

    assert total == 7
    assert [item.run_id for item in items] == [report.run_id for report in reports]
    count_query, count_params = connection.calls[0]
    assert "report_json IS NOT NULL" in count_query
    assert "tier = %s" in count_query
    assert "processing_status = %s" in count_query
    assert count_params == ("Hot", "completed")
    page_query, page_params = connection.calls[1]
    assert "ORDER BY created_at DESC, run_id DESC" in page_query
    assert page_params == ("Hot", "completed", 2, 4)


def test_get_qualification_report_returns_none_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())

    assert database.get_qualification_report(uuid4()) is None
    query, params = connection.calls[0]
    assert "report_json IS NOT NULL" in query
    assert params[0] is not None


def test_find_duplicate_matches_seeded_crm_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(
        monkeypatch,
        FakeConnection(
            account_row={
                "company_name": "Northstar Systems (Demo)",
                "account_status": "customer",
                "account_owner": "Demo Account Team",
            }
        ),
    )

    match = database.find_duplicate("Taylor@Northstar.Example")

    assert match == {
        "match_type": "crm_account_domain",
        "company_name": "Northstar Systems (Demo)",
        "account_status": "customer",
        "account_owner": "Demo Account Team",
    }
    assert len(connection.calls) == 1
    assert connection.calls[0][1] == ("northstar.example",)


def test_find_duplicate_matches_prior_email_and_excludes_current_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_run_id = uuid4()
    connection = install_fake_connection(
        monkeypatch,
        FakeConnection(run_row={"run_id": uuid4()}),
    )

    match = database.find_duplicate(
        "Taylor@Customer.Example",
        exclude_run_id=current_run_id,
    )

    assert match == {"match_type": "previous_email"}
    query, params = connection.calls[1]
    assert "run_id <> %s" in query
    assert params == ("taylor@customer.example", current_run_id)


def test_find_duplicate_returns_none_when_no_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_connection(monkeypatch, FakeConnection())

    assert database.find_duplicate("Taylor@Customer.Example") is None


def test_find_duplicate_rejects_mismatched_email_and_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = install_fake_connection(monkeypatch, FakeConnection())

    with pytest.raises(ValueError, match="do not match"):
        database.find_duplicate(
            "Taylor@Customer.Example",
            domain="northstar.example",
        )

    assert connection.calls == []


def test_database_not_ready_when_connection_string_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(database.DatabaseNotReady, match="not configured"):
        database.check_database_connection()


def test_database_not_ready_hides_connection_error_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://private-user:secret@db.example/test?sslmode=require",
    )

    def failed_connection(*args: object, **kwargs: object) -> None:
        raise psycopg.OperationalError("connection failed")

    monkeypatch.setattr(
        database.psycopg,
        "connect",
        failed_connection,
    )

    with pytest.raises(database.DatabaseNotReady) as error:
        database.check_database_connection()

    assert "secret" not in str(error.value)


def test_database_rejects_connection_without_required_tls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@db.example/test")
    monkeypatch.setattr(
        database.psycopg,
        "connect",
        lambda *args, **kwargs: pytest.fail("A non-TLS database connection must not be opened."),
    )

    with pytest.raises(database.DatabaseNotReady, match="must require TLS"):
        database.check_database_connection()


@pytest.mark.skipif(
    os.getenv("RUN_NEON_READ_ONLY_TESTS") != "1",
    reason="Set RUN_NEON_READ_ONLY_TESTS=1 to run the read-only Neon smoke test.",
)
def test_neon_read_only_connection_smoke_test() -> None:
    """This optional production-safe test executes only SELECT 1."""

    database.check_database_connection()
