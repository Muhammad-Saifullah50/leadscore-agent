import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from agents import Agent, MaxTurnsExceeded, RetryDecision, RunConfig, Runner
from agents.extensions.models.litellm_model import LitellmModel
from agents.testing import ScriptedModel, assistant_message, function_call

from app import agent as qualification_agent
from app import database
from app.agent_schemas import AgentAssessment
from app.schemas import InboundLead, QualificationReport, TraceEntry
from app.tool_schemas import (
    CrmLookupResult,
    DomainVerificationResult,
    IcpScoreResult,
    WebsiteEnrichmentResult,
)
from app.tools import calculate_icp_score


def sample_lead() -> InboundLead:
    return InboundLead(
        full_name="Taylor Example",
        email="taylor@customer.example",
        company_name="Customer Example",
        job_title="VP of Engineering",
        message="We are evaluating developer infrastructure this quarter.",
    )


def scripted_agent(steps: list[list[object]]) -> tuple[Agent, ScriptedModel]:
    model = ScriptedModel(steps)
    agent = qualification_agent.build_agent("test-model").clone(model=model)
    return agent, model


def successful_script() -> list[list[object]]:
    return [
        [function_call("check_crm_database", {}, call_id="call-crm")],
        [function_call("verify_email_and_domain", {}, call_id="call-domain")],
        [function_call("enrich_company_website", {}, call_id="call-website")],
        [
            function_call(
                "calculate_icp_score",
                {
                    "seniority": "executive",
                    "company_fit": "strong",
                    "buying_intent": "high",
                },
                call_id="call-score",
            )
        ],
        [
            function_call(
                "submit_assessment",
                {
                    "seniority": "executive",
                    "company_fit": "strong",
                    "buying_intent": "high",
                    "company_summary": ("Customer Platform offers engineering tools for teams."),
                },
                call_id="call-assessment",
            )
        ],
    ]


def install_persistence_mocks(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[tuple[object, ...]], list[QualificationReport]]:
    created_runs: list[tuple[object, ...]] = []
    saved_reports: list[QualificationReport] = []
    monkeypatch.setattr(database, "reconcile_stale_runs", lambda: 0)
    monkeypatch.setattr(
        database,
        "create_qualification_run",
        lambda *args, **kwargs: created_runs.append((*args, kwargs)),
    )
    monkeypatch.setattr(database, "persist_qualification_report", saved_reports.append)
    return created_runs, saved_reports


def install_verified_tool_mocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        qualification_agent,
        "check_crm_database_impl",
        lambda *args, **kwargs: {
            "status": "ok",
            "is_duplicate": False,
            "match_type": None,
            "company_name": None,
            "account_status": None,
            "account_owner": None,
            "message": "No matching CRM account or prior email was found.",
        },
    )
    monkeypatch.setattr(
        qualification_agent,
        "verify_email_and_domain_impl",
        lambda _email: {
            "status": "verified",
            "domain": "customer.example",
            "mx_records": ["mx.customer.example"],
            "message": "The domain has MX records.",
        },
    )
    monkeypatch.setattr(
        qualification_agent,
        "enrich_company_website_impl",
        lambda _domain: {
            "status": "ok",
            "domain": "customer.example",
            "title": "Customer Platform",
            "description": "Engineering tools for teams",
            "company_summary": "Customer Platform Engineering tools for teams",
            "message": "Homepage metadata was retrieved.",
        },
    )


@pytest.mark.anyio
async def test_harness_uses_sdk_tools_then_persists_assembled_report(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="app.agent")
    created_runs, saved_reports = install_persistence_mocks(monkeypatch)
    install_verified_tool_mocks(monkeypatch)
    agent, model = scripted_agent(successful_script())
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def run_scripted(
        _agent: Agent,
        prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> object:
        assert "taylor@customer.example" in prompt
        return await Runner.run(
            _agent,
            prompt,
            context=context,
            max_turns=qualification_agent.MAX_AGENT_TURNS,
            run_config=RunConfig(tracing_disabled=True),
        )

    monkeypatch.setattr(qualification_agent, "_run_agent", run_scripted)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert len(created_runs) == 1
    assert len(saved_reports) == 1
    assert report == saved_reports[0]
    assert report.processing_status == "completed", report.model_dump_json()
    assert report.icp_score == 100
    assert report.tier == "Hot"
    assert report.reasoning.startswith("Verified-domain lead assessed")
    assert report.company_summary == "Customer Platform offers engineering tools for teams."
    assert [entry.tool_name for entry in report.trace if entry.tool_name] == [
        "check_crm_database",
        "verify_email_and_domain",
        "enrich_company_website",
        "calculate_icp_score",
        "submit_assessment",
    ]
    assert all("reasoning" not in entry.message.lower() for entry in report.trace)
    model.assert_complete()

    run_logs = [json.loads(r.getMessage()) for r in caplog.records if r.name == "app.agent"]
    assert len(run_logs) == 1
    run_log = run_logs[0]
    assert run_log["event"] == "qualification_run"
    assert run_log["run_id"] == str(report.run_id)
    assert run_log["processing_status"] == "completed"
    assert run_log["tool_calls"][-1] == "submit_assessment"
    assert run_log["latency_ms"] >= 0
    assert set(run_log) >= {"model", "model_requests", "total_tokens", "input_tokens"}
    assert "taylor@customer.example" not in caplog.text


@pytest.mark.anyio
async def test_neon_unavailable_before_run_never_invokes_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def database_unavailable() -> None:
        raise database.DatabaseNotReady("database is down")

    monkeypatch.setattr(database, "reconcile_stale_runs", database_unavailable)
    monkeypatch.setattr(
        qualification_agent,
        "build_agent",
        lambda _model_name: pytest.fail("The agent must not be built when Neon is unavailable."),
    )
    monkeypatch.setattr(
        qualification_agent,
        "_run_agent",
        lambda *args, **kwargs: pytest.fail("The SDK must not run when Neon is unavailable."),
    )

    with pytest.raises(
        qualification_agent.QualificationBackendUnavailable,
        match="Backend is not ready yet",
    ):
        await qualification_agent.qualify_lead(sample_lead())


@pytest.mark.anyio
async def test_agent_failure_is_persisted_as_failed(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    agent, _ = scripted_agent([])
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def failed_run(*args: object, **kwargs: object) -> None:
        raise RuntimeError("sensitive provider error details")

    monkeypatch.setattr(qualification_agent, "_run_agent", failed_run)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "failed"
    assert report.error_code == "agent_run_failed"
    assert "sensitive" not in (report.error_message or "")
    assert "error_type=RuntimeError" in caplog.text
    assert "sensitive provider error details" not in caplog.text
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_turn_limit_failure_is_persisted_as_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    agent, _ = scripted_agent([])
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def turn_limit(*args: object, **kwargs: object) -> None:
        raise MaxTurnsExceeded("maximum turns reached")

    monkeypatch.setattr(qualification_agent, "_run_agent", turn_limit)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "failed"
    assert report.error_code == "max_turns_exceeded"
    assert "6-turn limit" in (report.error_message or "")
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_invalid_assessment_output_is_not_persisted_as_user_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    agent, _ = scripted_agent([])
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def invalid_output(*args: object, **kwargs: object) -> object:
        return SimpleNamespace(final_output="untrusted free-form model output")

    monkeypatch.setattr(qualification_agent, "_run_agent", invalid_output)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "failed"
    assert report.error_code == "assessment_validation_failed"
    assert "untrusted free-form" not in report.reasoning
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_unknown_domain_evidence_returns_review_without_score_or_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    install_verified_tool_mocks(monkeypatch)
    script = [
        [function_call("check_crm_database", {}, call_id="call-crm")],
        [function_call("verify_email_and_domain", {}, call_id="call-domain")],
        [
            function_call(
                "submit_assessment",
                {
                    "seniority": "director",
                    "company_fit": None,
                    "buying_intent": "medium",
                },
                call_id="call-assessment",
            )
        ],
    ]
    agent, model = scripted_agent(script)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)
    monkeypatch.setattr(
        qualification_agent,
        "verify_email_and_domain_impl",
        lambda _email: {
            "status": "unknown",
            "domain": "customer.example",
            "mx_records": [],
            "message": "DNS verification is temporarily unavailable.",
        },
    )

    async def run_scripted(
        _agent: Agent,
        prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> object:
        return await Runner.run(
            _agent,
            prompt,
            context=context,
            max_turns=qualification_agent.MAX_AGENT_TURNS,
            run_config=RunConfig(tracing_disabled=True),
        )

    monkeypatch.setattr(qualification_agent, "_run_agent", run_scripted)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "needs_review"
    assert report.domain_verified is None
    assert report.icp_score is None
    assert report.tier is None
    assert saved_reports == [report]
    model.assert_complete()


@pytest.mark.anyio
async def test_verified_domain_requires_enrichment_before_report_finalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    install_verified_tool_mocks(monkeypatch)
    script = [
        [function_call("check_crm_database", {}, call_id="call-crm")],
        [function_call("verify_email_and_domain", {}, call_id="call-domain")],
        [
            assistant_message(
                json.dumps(
                    {
                        "seniority": "director",
                        "company_fit": "strong",
                        "buying_intent": "medium",
                    }
                )
            )
        ],
    ]
    agent, model = scripted_agent(script)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def run_scripted(
        _agent: Agent,
        prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> object:
        return await Runner.run(
            _agent,
            prompt,
            context=context,
            max_turns=qualification_agent.MAX_AGENT_TURNS,
            run_config=RunConfig(tracing_disabled=True),
        )

    monkeypatch.setattr(qualification_agent, "_run_agent", run_scripted)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "failed"
    assert report.error_code == "assessment_validation_failed"
    assert saved_reports == [report]
    model.assert_complete()


@pytest.mark.anyio
async def test_unavailable_website_evidence_yields_review_without_score(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    install_verified_tool_mocks(monkeypatch)
    monkeypatch.setattr(
        qualification_agent,
        "enrich_company_website_impl",
        lambda _domain: {
            "status": "unavailable",
            "domain": "customer.example",
            "title": None,
            "description": None,
            "company_summary": None,
            "message": "Company website metadata is temporarily unavailable.",
        },
    )
    script = [
        [function_call("check_crm_database", {}, call_id="call-crm")],
        [function_call("verify_email_and_domain", {}, call_id="call-domain")],
        [function_call("enrich_company_website", {}, call_id="call-website")],
        [
            function_call(
                "submit_assessment",
                {
                    "seniority": "director",
                    "company_fit": None,
                    "buying_intent": "medium",
                },
                call_id="call-assessment",
            )
        ],
    ]
    agent, model = scripted_agent(script)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def run_scripted(
        _agent: Agent,
        prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> object:
        return await Runner.run(
            _agent,
            prompt,
            context=context,
            max_turns=qualification_agent.MAX_AGENT_TURNS,
            run_config=RunConfig(tracing_disabled=True),
        )

    monkeypatch.setattr(qualification_agent, "_run_agent", run_scripted)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "needs_review"
    assert report.company_fit is None
    assert report.company_summary is None
    assert report.icp_score is None
    assert report.tier is None
    assert saved_reports == [report]
    model.assert_complete()


@pytest.mark.anyio
async def test_confirmed_unverified_domain_uses_hard_disqualifier_score(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    install_verified_tool_mocks(monkeypatch)
    monkeypatch.setattr(
        qualification_agent,
        "verify_email_and_domain_impl",
        lambda _email: {
            "status": "unverified",
            "domain": "customer.example",
            "mx_records": [],
            "message": "No MX records were found for the email domain.",
        },
    )
    script = [
        [function_call("check_crm_database", {}, call_id="call-crm")],
        [function_call("verify_email_and_domain", {}, call_id="call-domain")],
        [
            function_call(
                "calculate_icp_score",
                {
                    "seniority": None,
                    "company_fit": None,
                    "buying_intent": None,
                },
                call_id="call-score",
            )
        ],
        [
            function_call(
                "submit_assessment",
                {
                    "seniority": None,
                    "company_fit": None,
                    "buying_intent": None,
                },
                call_id="call-assessment",
            )
        ],
    ]
    agent, model = scripted_agent(script)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: agent)

    async def run_scripted(
        _agent: Agent,
        prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> object:
        return await Runner.run(
            _agent,
            prompt,
            context=context,
            max_turns=qualification_agent.MAX_AGENT_TURNS,
            run_config=RunConfig(tracing_disabled=True),
        )

    monkeypatch.setattr(qualification_agent, "_run_agent", run_scripted)

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "completed"
    assert report.domain_verified is False
    assert report.icp_score == 10
    assert report.tier == "Disqualified"
    assert saved_reports == [report]
    model.assert_complete()


@pytest.mark.anyio
async def test_hard_disqualifier_recovers_when_model_assessment_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: object())

    async def fail_after_hard_disqualifier_tools(
        _agent: object,
        _prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> None:
        context.record_tool_result(
            "check_crm_database",
            CrmLookupResult(
                status="ok",
                is_duplicate=True,
                match_type="previous_email",
                message="A previous lead with this email was found.",
            ),
        )
        context.record_tool_result(
            "verify_email_and_domain",
            DomainVerificationResult(
                status="unverified",
                domain="customer.example",
                message="No MX records were found for the email domain.",
            ),
        )
        context.score_inputs.append(
            {
                "seniority": "executive",
                "company_fit": "strong",
                "buying_intent": "high",
            }
        )
        score_result = calculate_icp_score(
            is_duplicate=True,
            domain_verified=False,
            seniority="executive",
            company_fit="strong",
            buying_intent="high",
        )
        context.record_tool_result(
            "calculate_icp_score",
            IcpScoreResult.model_validate(score_result),
        )
        raise RuntimeError("The model returned invalid assessment arguments.")

    monkeypatch.setattr(
        qualification_agent,
        "_run_agent",
        fail_after_hard_disqualifier_tools,
    )

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "completed"
    assert report.is_duplicate is True
    assert report.domain_verified is False
    assert report.icp_score == 10
    assert report.tier == "Disqualified"
    assert report.seniority is None
    assert report.error_code is None
    assert report.trace[-1].step == "recovery"
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_missing_classification_recovers_to_needs_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: object())

    async def fail_after_incomplete_score(
        _agent: object,
        _prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> None:
        context.record_tool_result(
            "check_crm_database",
            CrmLookupResult(
                status="ok",
                is_duplicate=False,
                message="No matching CRM account or prior email was found.",
            ),
        )
        context.record_tool_result(
            "verify_email_and_domain",
            DomainVerificationResult(
                status="verified",
                domain="customer.example",
                mx_records=["mx.customer.example"],
                message="The domain has MX records.",
            ),
        )
        context.record_tool_result(
            "enrich_company_website",
            WebsiteEnrichmentResult(
                status="ok",
                domain="customer.example",
                title="Customer Platform",
                description="Engineering tools for teams.",
                message="Homepage metadata was retrieved.",
            ),
        )
        score_inputs = {
            "seniority": "executive",
            "company_fit": "strong",
            "buying_intent": None,
        }
        context.score_inputs.append(score_inputs)
        context.record_tool_result(
            "calculate_icp_score",
            IcpScoreResult.model_validate(
                calculate_icp_score(
                    is_duplicate=False,
                    domain_verified=True,
                    **score_inputs,
                )
            ),
        )
        raise RuntimeError("The model failed after submitting incomplete labels.")

    monkeypatch.setattr(
        qualification_agent,
        "_run_agent",
        fail_after_incomplete_score,
    )

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "needs_review"
    assert report.is_duplicate is False
    assert report.domain_verified is True
    assert report.seniority == "executive"
    assert report.company_fit == "strong"
    assert report.buying_intent is None
    assert report.icp_score is None
    assert report.tier is None
    assert report.error_code is None
    assert report.trace[-1].step == "recovery"
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_final_assessment_recomputes_score_after_early_incomplete_score_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, saved_reports = install_persistence_mocks(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setattr(qualification_agent, "build_agent", lambda _model_name: object())

    async def finish_after_early_score_call(
        _agent: object,
        _prompt: str,
        context: qualification_agent.QualificationRunContext,
    ) -> None:
        context.record_tool_result(
            "check_crm_database",
            CrmLookupResult(
                status="ok",
                is_duplicate=False,
                message="No matching CRM account or prior email was found.",
            ),
        )
        context.record_tool_result(
            "verify_email_and_domain",
            DomainVerificationResult(
                status="verified",
                domain="customer.example",
                mx_records=["mx.customer.example"],
                message="The domain has MX records.",
            ),
        )
        context.record_tool_result(
            "enrich_company_website",
            WebsiteEnrichmentResult(
                status="ok",
                domain="customer.example",
                title="Customer Platform",
                description="Engineering tools for teams.",
                message="Homepage metadata was retrieved.",
            ),
        )
        early_inputs = {
            "seniority": None,
            "company_fit": None,
            "buying_intent": None,
        }
        context.score_inputs.append(early_inputs)
        context.record_tool_result(
            "calculate_icp_score",
            IcpScoreResult.model_validate(
                calculate_icp_score(
                    is_duplicate=False,
                    domain_verified=True,
                    **early_inputs,
                )
            ),
        )
        context.assessment = AgentAssessment(
            seniority="executive",
            company_fit="strong",
            buying_intent="high",
        )
        context.tool_call_counts["submit_assessment"] += 1
        context.trace.append(
            TraceEntry(
                occurred_at=datetime.now(UTC),
                step="submit_assessment",
                tool_name="submit_assessment",
                status="completed",
                message="Structured assessment submitted.",
            )
        )

    monkeypatch.setattr(
        qualification_agent,
        "_run_agent",
        finish_after_early_score_call,
    )

    report = await qualification_agent.qualify_lead(sample_lead())

    assert report.processing_status == "completed"
    assert report.icp_score == 100
    assert report.tier == "Hot"
    assert report.seniority == "executive"
    assert report.company_fit == "strong"
    assert report.buying_intent == "high"
    assert any(
        entry.step == "recovery" and "recomputed the score" in entry.message
        for entry in report.trace
    )
    assert saved_reports == [report]


@pytest.mark.anyio
async def test_final_persistence_failure_returns_backend_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(database, "reconcile_stale_runs", lambda: 0)
    monkeypatch.setattr(database, "create_qualification_run", lambda *args, **kwargs: None)

    def fail_persist(_report: QualificationReport) -> None:
        raise database.DatabaseNotReady("database is down")

    monkeypatch.setattr(database, "persist_qualification_report", fail_persist)
    _agent, _ = scripted_agent([])
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_MODEL", "")

    with pytest.raises(qualification_agent.QualificationBackendUnavailable):
        await qualification_agent.qualify_lead(sample_lead())


@pytest.mark.anyio
async def test_runner_uses_six_turn_limit_and_redacts_sensitive_trace_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_options: dict[str, object] = {}

    async def fake_run(
        _agent: Agent,
        _prompt: str,
        **kwargs: object,
    ) -> str:
        run_options.update(kwargs)
        return "ok"

    monkeypatch.setattr(qualification_agent.Runner, "run", fake_run)
    context = qualification_agent.QualificationRunContext(
        run_id=uuid4(),
        lead=sample_lead(),
        started_at=datetime.now(UTC),
    )

    result = await qualification_agent._run_agent(
        Agent(name="Test"),
        "test input",
        context,
    )

    assert result == "ok"
    assert run_options["max_turns"] == 6
    assert run_options["run_config"].tracing_disabled is True
    assert run_options["run_config"].trace_include_sensitive_data is False


def test_agent_assessment_contains_labels_and_optional_grounded_summary() -> None:
    assessment = AgentAssessment(
        seniority="manager",
        company_fit="moderate",
        buying_intent="medium",
    )

    assert assessment.model_dump() == {
        "seniority": "manager",
        "company_fit": "moderate",
        "buying_intent": "medium",
        "company_summary": None,
    }


def test_company_summary_must_be_grounded_in_homepage_metadata() -> None:
    source = {
        "status": "ok",
        "title": "Microsoft AI Cloud Productivity Apps",
        "description": "Microsoft 365 Copilot Teams Windows Azure for home and business",
    }

    grounded = qualification_agent._validated_company_summary(
        "Microsoft offers AI, cloud and productivity apps such as Microsoft 365, Teams and Azure.",
        source,
    )
    unsupported = qualification_agent._validated_company_summary(
        "Microsoft is the leading enterprise technology company with 230000 employees.",
        source,
    )

    assert grounded == (
        "Microsoft offers AI, cloud and productivity apps such as Microsoft 365, Teams and Azure."
    )
    assert unsupported is None


def test_company_summary_rejects_privacy_and_cookie_metadata() -> None:
    source = {
        "status": "ok",
        "title": "Microsoft AI Cloud Your Privacy Choices Opt-Out Icon",
        "description": "Microsoft 365 and Azure products",
    }

    summary = qualification_agent._validated_company_summary(
        "Microsoft AI cloud products with your privacy choices.",
        source,
    )

    assert summary is None


def test_agent_uses_configured_litellm_openrouter_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setenv("OPENROUTER_API_BASE", "https://openrouter.ai/api/v1")

    agent = qualification_agent.build_agent("google/gemma-4-31b-it:free")

    assert isinstance(agent.model, LitellmModel)
    assert agent.model.model == "openrouter/google/gemma-4-31b-it:free"
    assert agent.model.api_key == "test-openrouter-key"
    assert agent.model.base_url == "https://openrouter.ai/api/v1"
    assert agent.output_type is None


def test_failed_report_has_consistent_run_timestamps() -> None:
    now = datetime.now(UTC)
    context = qualification_agent.QualificationRunContext(
        run_id=uuid4(),
        lead=sample_lead(),
        started_at=now,
    )

    report = qualification_agent._failed_report(
        context,
        "agent_run_failed",
        "The qualification agent could not complete this run.",
    )

    assert report.created_at == now
    assert report.run_id == context.run_id
    assert report.processing_status == "failed"


def test_provider_rate_limit_has_actionable_safe_failure_details() -> None:
    class ProviderRateLimitError(Exception):
        status_code = 429

    error_code, error_message = qualification_agent._agent_failure_details(
        ProviderRateLimitError("sensitive provider response")
    )

    assert error_code == "provider_rate_limited"
    assert "Wait before retrying" in error_message
    assert "sensitive provider response" not in error_message


@pytest.mark.anyio
async def test_transient_provider_retry_budget_is_one_per_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def always_retry(_context: object) -> bool:
        return True

    monkeypatch.setattr(
        qualification_agent.retry_policies,
        "any",
        lambda *policies: always_retry,
    )
    retry_policy = qualification_agent._transient_retry_policy()

    first_decision = await retry_policy(object())
    second_decision = await retry_policy(object())

    assert first_decision is True
    assert isinstance(second_decision, RetryDecision)
    assert second_decision.retry is False
