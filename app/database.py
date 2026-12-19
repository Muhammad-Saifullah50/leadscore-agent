"""Neon PostgreSQL persistence for CRM accounts and qualification runs."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from threading import Lock
from typing import Any
from uuid import UUID

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.normalization import email_domain, normalize_email
from app.schemas import InboundLead, QualificationReport, TraceEntry

DATABASE_CONNECT_TIMEOUT_SECONDS = 5
STALE_RUN_TIMEOUT = timedelta(minutes=15)
DAILY_QUALIFICATION_LIMIT = 20
_database_initialized = False
_database_initialization_lock = Lock()


class DatabaseNotReady(RuntimeError):
    """Raised when Neon is missing or cannot complete a database operation."""


CRM_SEED_ACCOUNTS = (
    {
        "account_id": "demo-northstar",
        "company_name": "Northstar Systems (Demo)",
        "domain": "northstar.example",
        "account_status": "customer",
        "account_owner": "Demo Account Team",
    },
    {
        "account_id": "demo-apex",
        "company_name": "Apex Analytics (Demo)",
        "domain": "apex.example",
        "account_status": "open_opportunity",
        "account_owner": "Demo Account Team",
    },
)

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS crm_accounts (
        account_id TEXT PRIMARY KEY,
        company_name TEXT NOT NULL,
        domain TEXT NOT NULL UNIQUE,
        account_status TEXT NOT NULL,
        account_owner TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS qualification_runs (
        run_id UUID PRIMARY KEY,
        created_at TIMESTAMPTZ NOT NULL,
        normalized_email TEXT NOT NULL,
        extracted_domain TEXT,
        processing_status TEXT NOT NULL
            CHECK (processing_status IN ('started', 'completed', 'needs_review', 'failed')),
        tier TEXT CHECK (tier IS NULL OR tier IN ('Hot', 'Warm', 'Disqualified')),
        icp_score SMALLINT CHECK (icp_score IS NULL OR icp_score BETWEEN 0 AND 100),
        lead_json JSONB NOT NULL,
        report_json JSONB
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS qualification_runs_email_created_idx
    ON qualification_runs (normalized_email, created_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS qualification_runs_created_idx
    ON qualification_runs (created_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS qualification_runs_tier_created_idx
    ON qualification_runs (tier, created_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS qualification_rate_limits (
        client_hash CHAR(64) NOT NULL,
        utc_date DATE NOT NULL,
        request_count SMALLINT NOT NULL CHECK (
            request_count BETWEEN 1 AND 20
        ),
        PRIMARY KEY (client_hash, utc_date)
    )
    """,
    """
    ALTER TABLE qualification_rate_limits
    DROP CONSTRAINT IF EXISTS qualification_rate_limits_request_count_check
    """,
    """
    ALTER TABLE qualification_rate_limits
    ADD CONSTRAINT qualification_rate_limits_request_count_check
    CHECK (request_count BETWEEN 1 AND 20)
    """,
)


@contextmanager
def _connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Open one short Neon transaction without exposing connection details."""

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise DatabaseNotReady("Neon PostgreSQL is not configured.")

    try:
        connection_options = conninfo_to_dict(database_url)
        sslmode = connection_options.get("sslmode")
        if sslmode not in {"require", "verify-ca", "verify-full"}:
            raise DatabaseNotReady(
                "DATABASE_URL must require TLS with sslmode=require or stronger."
            )
        connection = psycopg.connect(
            database_url,
            connect_timeout=DATABASE_CONNECT_TIMEOUT_SECONDS,
            row_factory=dict_row,
        )
    except DatabaseNotReady:
        raise
    except psycopg.Error:
        raise DatabaseNotReady("Neon PostgreSQL is unavailable.") from None

    try:
        with connection:
            yield connection
    except psycopg.Error:
        raise DatabaseNotReady("Neon PostgreSQL is unavailable.") from None


def check_database_connection() -> None:
    """Perform a read-only readiness check against Neon."""

    with _connection() as connection:
        connection.execute("SELECT 1")


def initialize_database() -> None:
    """Create the required schema and seed demo CRM accounts idempotently."""

    with _connection() as connection:
        for statement in _SCHEMA_STATEMENTS:
            connection.execute(statement)

        for account in CRM_SEED_ACCOUNTS:
            connection.execute(
                """
                INSERT INTO crm_accounts (
                    account_id, company_name, domain, account_status, account_owner
                )
                VALUES (%(account_id)s, %(company_name)s, %(domain)s,
                        %(account_status)s, %(account_owner)s)
                ON CONFLICT (domain) DO UPDATE SET
                    company_name = EXCLUDED.company_name,
                    account_status = EXCLUDED.account_status,
                    account_owner = EXCLUDED.account_owner
                """,
                account,
            )
        _reconcile_stale_runs(connection, datetime.now(UTC) - STALE_RUN_TIMEOUT)


def ensure_database_initialized() -> None:
    """Initialize schema and seed data once per process, retrying after failures."""

    global _database_initialized
    if _database_initialized:
        return

    with _database_initialization_lock:
        if not _database_initialized:
            initialize_database()
            _database_initialized = True


def reconcile_stale_runs() -> int:
    """Mark old unfinished runs failed after Neon becomes available again."""

    with _connection() as connection:
        return _reconcile_stale_runs(connection, datetime.now(UTC) - STALE_RUN_TIMEOUT)


def _reconcile_stale_runs(
    connection: psycopg.Connection[dict[str, Any]],
    cutoff: datetime,
) -> int:
    stale_runs = connection.execute(
        """
        SELECT run_id, created_at, lead_json
        FROM qualification_runs
        WHERE processing_status = 'started' AND created_at < %s
        FOR UPDATE SKIP LOCKED
        """,
        (cutoff,),
    ).fetchall()

    for row in stale_runs:
        report = QualificationReport(
            run_id=row["run_id"],
            created_at=row["created_at"],
            lead=InboundLead.model_validate(row["lead_json"]),
            processing_status="failed",
            reasoning="The qualification run was interrupted before completion.",
            recommended_action="Review the run and retry the qualification if appropriate.",
            error_code="agent_run_interrupted",
            error_message="The run did not complete before its recovery timeout.",
            trace=[
                TraceEntry(
                    occurred_at=datetime.now(UTC),
                    step="recovery",
                    status="failed",
                    message="An incomplete run was marked failed after its recovery timeout.",
                )
            ],
        )
        connection.execute(
            """
            UPDATE qualification_runs
            SET processing_status = 'failed',
                report_json = %s
            WHERE run_id = %s AND processing_status = 'started'
            """,
            (Jsonb(report.model_dump(mode="json")), report.run_id),
        )
    return len(stale_runs)


def create_qualification_run(
    run_id: UUID,
    lead: InboundLead,
    created_at: datetime | None = None,
) -> None:
    """Persist the submitted lead before agent execution, without overwriting a run."""

    normalized_email = normalize_email(str(lead.email))
    domain = email_domain(str(lead.email))
    with _connection() as connection:
        connection.execute(
            """
            INSERT INTO qualification_runs (
                run_id, created_at, normalized_email, extracted_domain,
                processing_status, lead_json
            )
            VALUES (%s, %s, %s, %s, 'started', %s)
            ON CONFLICT (run_id) DO NOTHING
            """,
            (
                run_id,
                created_at or datetime.now(UTC),
                normalized_email,
                domain,
                Jsonb(lead.model_dump(mode="json")),
            ),
        )


def reserve_daily_slot_and_create_run(
    client_hash: str,
    utc_date: date,
    run_id: UUID,
    lead: InboundLead,
    created_at: datetime | None = None,
) -> bool:
    """Atomically reserve one daily slot and persist its initial qualification run."""

    normalized_email = normalize_email(str(lead.email))
    domain = email_domain(str(lead.email))
    with _connection() as connection:
        reservation = connection.execute(
            """
            INSERT INTO qualification_rate_limits (client_hash, utc_date, request_count)
            VALUES (%s, %s, 1)
            ON CONFLICT (client_hash, utc_date) DO UPDATE
            SET request_count = qualification_rate_limits.request_count + 1
            WHERE qualification_rate_limits.request_count < %s
            RETURNING request_count
            """,
            (client_hash, utc_date, DAILY_QUALIFICATION_LIMIT),
        ).fetchone()
        if reservation is None:
            return False

        connection.execute(
            """
            INSERT INTO qualification_runs (
                run_id, created_at, normalized_email, extracted_domain,
                processing_status, lead_json
            )
            VALUES (%s, %s, %s, %s, 'started', %s)
            """,
            (
                run_id,
                created_at or datetime.now(UTC),
                normalized_email,
                domain,
                Jsonb(lead.model_dump(mode="json")),
            ),
        )
    return True


def persist_qualification_report(report: QualificationReport) -> None:
    """Insert or update a complete qualification report for its run ID."""

    normalized_email = normalize_email(str(report.lead.email))
    with _connection() as connection:
        connection.execute(
            """
            INSERT INTO qualification_runs (
                run_id, created_at, normalized_email, extracted_domain,
                processing_status, tier, icp_score, lead_json, report_json
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id) DO UPDATE SET
                normalized_email = EXCLUDED.normalized_email,
                extracted_domain = EXCLUDED.extracted_domain,
                processing_status = EXCLUDED.processing_status,
                tier = EXCLUDED.tier,
                icp_score = EXCLUDED.icp_score,
                lead_json = EXCLUDED.lead_json,
                report_json = EXCLUDED.report_json
            """,
            (
                report.run_id,
                report.created_at,
                normalized_email,
                report.extracted_domain,
                report.processing_status,
                report.tier,
                report.icp_score,
                Jsonb(report.lead.model_dump(mode="json")),
                Jsonb(report.model_dump(mode="json")),
            ),
        )


def list_qualification_reports(
    limit: int,
    offset: int,
    tier: str | None = None,
    processing_status: str | None = None,
) -> tuple[int, list[QualificationReport]]:
    """Return finalized public reports and their filtered total count."""

    conditions = ["report_json IS NOT NULL"]
    parameters: list[object] = []
    if tier is not None:
        conditions.append("tier = %s")
        parameters.append(tier)
    if processing_status is not None:
        conditions.append("processing_status = %s")
        parameters.append(processing_status)
    where_clause = " AND ".join(conditions)

    with _connection() as connection:
        total_row = connection.execute(
            f"SELECT COUNT(*) AS total FROM qualification_runs WHERE {where_clause}",
            tuple(parameters),
        ).fetchone()
        rows = connection.execute(
            f"""
            SELECT report_json
            FROM qualification_runs
            WHERE {where_clause}
            ORDER BY created_at DESC, run_id DESC
            LIMIT %s OFFSET %s
            """,
            (*parameters, limit, offset),
        ).fetchall()

    reports = [QualificationReport.model_validate(row["report_json"]) for row in rows]
    return int(total_row["total"] if total_row else 0), reports


def get_qualification_report(run_id: UUID) -> QualificationReport | None:
    """Return a finalized report for a run ID, if one exists."""

    with _connection() as connection:
        row = connection.execute(
            """
            SELECT report_json
            FROM qualification_runs
            WHERE run_id = %s AND report_json IS NOT NULL
            """,
            (run_id,),
        ).fetchone()
    if row is None:
        return None
    return QualificationReport.model_validate(row["report_json"])


def find_duplicate(
    email: str,
    domain: str | None = None,
    exclude_run_id: UUID | None = None,
) -> dict[str, Any] | None:
    """Find a CRM account by domain or a prior qualification by exact email."""

    normalized_email = normalize_email(email)
    extracted_domain = email_domain(normalized_email)
    normalized_domain = extracted_domain if domain is None else email_domain(f"x@{domain}")
    if normalized_domain != extracted_domain:
        raise ValueError("Email and domain do not match")

    with _connection() as connection:
        account = connection.execute(
            """
            SELECT company_name, account_status, account_owner
            FROM crm_accounts
            WHERE domain = %s
            LIMIT 1
            """,
            (normalized_domain,),
        ).fetchone()
        if account:
            return {
                "match_type": "crm_account_domain",
                "company_name": account["company_name"],
                "account_status": account["account_status"],
                "account_owner": account["account_owner"],
            }

        if exclude_run_id is None:
            previous_run = connection.execute(
                """
                SELECT run_id
                FROM qualification_runs
                WHERE normalized_email = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (normalized_email,),
            ).fetchone()
        else:
            previous_run = connection.execute(
                """
                SELECT run_id
                FROM qualification_runs
                WHERE normalized_email = %s AND run_id <> %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (normalized_email, exclude_run_id),
            ).fetchone()

    if previous_run:
        return {"match_type": "previous_email"}
    return None
