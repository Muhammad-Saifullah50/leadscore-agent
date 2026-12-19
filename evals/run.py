"""Run versioned, offline evaluations of scoring, evidence validation, and API guards."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from fastapi.testclient import TestClient

from app import agent, database, main
from app.agent_schemas import AgentAssessment
from app.database import DAILY_QUALIFICATION_LIMIT, DatabaseNotReady
from app.schemas import InboundLead, QualificationReport, TraceEntry
from app.tool_schemas import (
    CrmLookupResult,
    DomainVerificationResult,
    IcpScoreResult,
    WebsiteEnrichmentResult,
)
from app.tools import calculate_icp_score

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "evals" / "datasets" / "v2.json"
TOOL_RESULT_TYPES = {
    "check_crm_database": CrmLookupResult,
    "verify_email_and_domain": DomainVerificationResult,
    "enrich_company_website": WebsiteEnrichmentResult,
}
EVALUATION_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def _context_for_case(case: dict[str, Any]) -> agent.QualificationRunContext:
    lead = InboundLead.model_validate(case["lead"])
    context = agent.QualificationRunContext(
        run_id=uuid5(NAMESPACE_URL, f"leadscore-eval:{case['id']}"),
        lead=lead,
        started_at=EVALUATION_TIME,
        trace=[
            TraceEntry(
                occurred_at=EVALUATION_TIME,
                step="agent",
                status="started",
                message="Offline evaluation run started.",
            )
        ],
    )
    for tool_name, raw_result in case.get("tool_results", {}).items():
        result_type = TOOL_RESULT_TYPES[tool_name]
        context.record_tool_result(tool_name, result_type.model_validate(raw_result))
    return context


def _record_score_tool(
    context: agent.QualificationRunContext,
    assessment: AgentAssessment,
) -> None:
    evidence = agent._report_evidence(context)
    website_result = evidence["website_result"]
    company_fit = assessment.company_fit if website_result.get("status") == "ok" else None
    score_inputs = {
        "seniority": assessment.seniority,
        "company_fit": company_fit,
        "buying_intent": assessment.buying_intent,
    }
    context.score_inputs.append(score_inputs)
    result = calculate_icp_score(
        is_duplicate=evidence["is_duplicate"],
        domain_verified=evidence["domain_verified"],
        seniority=assessment.seniority,
        company_fit=company_fit,
        buying_intent=assessment.buying_intent,
    )
    context.record_tool_result(
        "calculate_icp_score",
        IcpScoreResult.model_validate(result),
    )


def _evaluate_case(case: dict[str, Any]) -> dict[str, Any]:
    context = _context_for_case(case)
    mode = case["mode"]
    if mode == "agent_failure":
        report = agent._failed_report(
            context,
            "agent_run_failed",
            "The qualification agent could not complete this run.",
        )
    else:
        assessment = AgentAssessment.model_validate(case.get("assessment", {}))
        if case.get("invoke_score_tool", False):
            _record_score_tool(context, assessment)
        try:
            report = agent._finalize_report(context, assessment)
        except agent._FinalizationError as error:
            error_code, error_message = agent._agent_failure_details(error)
            report = agent._failed_report(context, error_code, error_message)

    schema_valid = QualificationReport.model_validate(report.model_dump(mode="json")).model_dump(
        mode="json"
    ) == report.model_dump(mode="json")
    actual_tool_calls = [entry.tool_name for entry in report.trace if entry.tool_name is not None]
    expected = case["expected"]
    checks = {
        "processing_status": report.processing_status == expected["processing_status"],
        "tier": report.tier == expected["tier"],
        "icp_score": report.icp_score == expected["icp_score"],
        "error_code": report.error_code == expected["error_code"],
        "schema_valid": schema_valid,
        "tool_calls": actual_tool_calls == expected["tool_calls"],
    }
    return {
        "id": case["id"],
        "category": case["category"],
        "passed": all(checks.values()),
        "checks": checks,
        "actual": {
            "processing_status": report.processing_status,
            "tier": report.tier,
            "icp_score": report.icp_score,
            "error_code": report.error_code,
            "tool_calls": actual_tool_calls,
        },
    }


def _run_api_guard_checks(reference_report: QualificationReport) -> dict[str, Any]:
    request_count = 0
    agent_call_count = 0

    def reserve_slot(**_kwargs: object) -> bool:
        nonlocal request_count
        request_count += 1
        return request_count <= DAILY_QUALIFICATION_LIMIT

    async def fake_qualify(
        lead: InboundLead,
        run_id: object,
    ) -> QualificationReport:
        nonlocal agent_call_count
        agent_call_count += 1
        return reference_report.model_copy(update={"lead": lead, "run_id": run_id})

    sample_lead = reference_report.lead.model_dump(mode="json")
    with (
        patch.dict(os.environ, {"RATE_LIMIT_HMAC_SECRET": "offline-evaluation-key"}),
        patch.object(database, "ensure_database_initialized", return_value=None),
        patch.object(database, "reserve_daily_slot_and_create_run", side_effect=reserve_slot),
        patch.object(agent, "qualify_lead", side_effect=fake_qualify),
        TestClient(main.app) as client,
    ):
        responses = [
            client.post("/api/v1/qualify", json=sample_lead)
            for _ in range(DAILY_QUALIFICATION_LIMIT + 1)
        ]

    quota_ok = (
        all(response.status_code == 200 for response in responses[:DAILY_QUALIFICATION_LIMIT])
        and responses[DAILY_QUALIFICATION_LIMIT].status_code == 429
        and request_count == DAILY_QUALIFICATION_LIMIT + 1
        and agent_call_count == DAILY_QUALIFICATION_LIMIT
    )

    unavailable_agent_calls = 0

    def fail_database_initialization() -> None:
        raise DatabaseNotReady("synthetic Neon outage")

    async def should_not_qualify(
        _lead: InboundLead,
        _run_id: object,
    ) -> QualificationReport:
        nonlocal unavailable_agent_calls
        unavailable_agent_calls += 1
        return reference_report

    with (
        patch.dict(os.environ, {"RATE_LIMIT_HMAC_SECRET": "offline-evaluation-key"}),
        patch.object(
            database,
            "ensure_database_initialized",
            side_effect=fail_database_initialization,
        ),
        patch.object(agent, "qualify_lead", side_effect=should_not_qualify),
        TestClient(main.app) as client,
    ):
        unavailable_response = client.post(
            "/api/v1/qualify",
            json=sample_lead,
        )

    fail_closed_ok = (
        unavailable_response.status_code == 503
        and unavailable_response.json()["error"]["code"] == "backend_not_ready"
        and unavailable_agent_calls == 0
    )
    return {
        "daily_quota": {
            "passed": quota_ok,
            "admitted": sum(response.status_code == 200 for response in responses),
            "rejected_with_429": responses[DAILY_QUALIFICATION_LIMIT].status_code == 429,
            "agent_invocations": agent_call_count,
        },
        "database_fail_closed": {
            "passed": fail_closed_ok,
            "response_status": unavailable_response.status_code,
            "agent_invocations": unavailable_agent_calls,
        },
    }


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 1.0


def run_evaluations(dataset_path: Path = DEFAULT_DATASET) -> dict[str, Any]:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = dataset["cases"]
    case_results = [_evaluate_case(case) for case in cases]
    score_cases = [
        (case, result)
        for case, result in zip(cases, case_results, strict=True)
        if case["expected"]["icp_score"] is not None
    ]
    tier_cases = [
        (case, result)
        for case, result in zip(cases, case_results, strict=True)
        if case["expected"]["tier"] is not None
    ]
    review_or_failure_cases = [
        result
        for case, result in zip(cases, case_results, strict=True)
        if case["expected"]["processing_status"] in {"needs_review", "failed"}
    ]
    api_checks = _run_api_guard_checks(
        next(_report_for_case(case) for case in cases if case["id"] == "hot_executive_strong_fit")
    )
    api_passed = all(check["passed"] for check in api_checks.values())
    passed_cases = sum(result["passed"] for result in case_results)
    metrics = {
        "processing_status_accuracy": _rate(
            sum(result["checks"]["processing_status"] for result in case_results),
            len(case_results),
        ),
        "tier_accuracy": _rate(
            sum(result["checks"]["tier"] for _, result in tier_cases),
            len(tier_cases),
        ),
        "score_accuracy": _rate(
            sum(result["checks"]["icp_score"] for _, result in score_cases),
            len(score_cases),
        ),
        "schema_validity": _rate(
            sum(result["checks"]["schema_valid"] for result in case_results),
            len(case_results),
        ),
        "tool_use_behavior": _rate(
            sum(result["checks"]["tool_calls"] for result in case_results),
            len(case_results),
        ),
        "graceful_failure_handling": _rate(
            sum(
                result["checks"]["processing_status"] and result["checks"]["error_code"]
                for result in review_or_failure_cases
            ),
            len(review_or_failure_cases),
        ),
        "api_guards": api_checks,
    }
    overall_pass = passed_cases == len(case_results) and api_passed
    return {
        "dataset_version": dataset["version"],
        "case_count": len(case_results),
        "passed_cases": passed_cases,
        "metrics": metrics,
        "cases": case_results,
        "overall_pass": overall_pass,
    }


def _report_for_case(case: dict[str, Any]) -> QualificationReport:
    """Build the deterministic report used to exercise the API without an LLM."""

    result = _evaluate_case(case)
    if not result["passed"]:
        raise RuntimeError(f"Reference evaluation case failed: {case['id']}")
    context = _context_for_case(case)
    assessment = AgentAssessment.model_validate(case["assessment"])
    if case.get("invoke_score_tool", False):
        _record_score_tool(context, assessment)
    return agent._finalize_report(context, assessment)


def main_cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help="Path to a versioned evaluation dataset.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path for a JSON metrics report.",
    )
    arguments = parser.parse_args()
    result = run_evaluations(arguments.dataset)
    result["generated_at"] = datetime.now(UTC).isoformat()
    output = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if arguments.output:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(output, encoding="utf-8")
    print(output, end="")
    return 0 if result["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main_cli())
