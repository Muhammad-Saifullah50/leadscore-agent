# Agent Instructions

## Project

This repository is the P1 CRM Lead Qualifier Agent: a bounded AI workflow that investigates inbound B2B leads, verifies company legitimacy, scores ICP fit, stores a qualification report, and exposes the result through an API and dashboard.

The current repository contains the project specification at `Technical Specification — P1 CRM Lead Qualifier Agent.pdf`. Treat it as the product source of truth, except that `SPECIFICATION-UPDATE.md` supersedes its SQLite persistence and deployment details with the approved Neon PostgreSQL decision. Its repository tree is a proposed structure; inspect the actual files before assuming a component, framework, or command exists.

## Architecture and stack

- Backend: Python 3.12, FastAPI, Pydantic v2, Neon PostgreSQL, and the OpenAI Agents SDK.
- Dependency and build tooling: `uv` and Docker.
- Keep HTTP routes, agent orchestration, tool logic, schemas, configuration, and database persistence in separate modules as the codebase takes shape.
- The OpenAI Agents SDK runner uses a bounded Think → Act → Observe loop with a maximum of six turns and a typed internal `AgentAssessment`. The application harness validates tool evidence, recomputes scores, and assembles the persisted `QualificationReport`; never persist or show raw model output or chain-of-thought.
- Expected tools: `check_crm_database`, `verify_email_and_domain`, `enrich_company_website`, and `calculate_icp_score`.
- The frontend has a lead submission screen and a qualification dashboard/trace screen. Follow the framework and conventions actually present in the repository; do not introduce a frontend stack based on assumption.

## Product rules

- Accept the five inbound fields: `full_name`, `email`, `company_name`, `job_title`, and `message`. Keep request and response data validated with typed Pydantic schemas.
- Check CRM duplicates and existing accounts, verify email domain MX records, enrich corporate domains from homepage metadata, then classify seniority, company fit, and buying intent.
- Keep scoring arithmetic deterministic in Python; the model may classify text but must not calculate or override scores.
- Apply hard disqualifiers first: duplicate leads or unverified domains are capped at 10 points and are `Disqualified`.
- Scoring rubric:
  - Verified corporate domain: +20.
  - Seniority: executive +35; director +25; manager +15; individual contributor/student +5.
  - Company fit: strong +25; moderate +15; poor +0.
  - Buying intent: high +20; medium +10; low +0.
  - Tiers: Hot 75–100; Warm 45–74; Disqualified 0–44.
- Preserve all qualification outcomes, including duplicates and disqualified leads, for auditability. Do not remove or hide them from historical records.
- Use structured tool results and include a useful execution trace in the qualification response.
- This is a public portfolio demo, not a production CRM. The dashboard intentionally shows all demo submissions and should highlight the current submission by its run ID. Clearly warn visitors not to submit real personal or confidential information.
- Limit `POST /api/v1/qualify` to 10 requests per client IP per UTC day; dashboard and health reads do not consume this quota. Return `429 Too Many Requests` when exceeded. Behind the Oracle reverse proxy, trust client-IP forwarding headers only from the configured proxy. Avoid storing raw IP addresses when a keyed hash will do.
- If Neon PostgreSQL is unavailable, fail closed before starting qualification and return HTTP `503 Service Unavailable` with error code `backend_not_ready` and a clear message such as “Backend is not ready yet. Please retry shortly.” Do not claim the submission was accepted or invoke the model when the submission/rate limit cannot be persisted.

## API and persistence

Implement and preserve the specified endpoints:

- `GET /health` returns `{"status": "ok"}`.
- `POST /api/v1/qualify` validates the lead, runs qualification, persists the report, and returns the report and trace.
- `GET /api/v1/leads` returns saved reports, optionally filtered by tier.

Use Neon PostgreSQL for qualification reports, seeded CRM data, and persistent rate-limit state. Configure the connection through environment settings; never commit credentials. Initialize the required schema and seed data idempotently. If Neon is unavailable, fail closed before qualification starts and return the documented `503 backend_not_ready` response. Keep secrets and environment-specific settings out of source control; update `.env.example` when adding settings.

## Implementation practices

- Prefer simple, easy-to-read code: use clear names, small functions, and straightforward control flow.
- Avoid clever abstractions, unnecessary layers, and extra dependencies. Choose the simplest design that meets the requirement.
- Keep changes focused and explain non-obvious behavior with concise comments or tests.
- Read relevant source files and tests before editing. Preserve existing patterns and avoid broad, unrelated changes.
- Keep business logic testable without an LLM or live network access. Mock the agent runner, DNS, and HTTP in tests where appropriate.
- Add or update tests for scoring boundaries, hard disqualifiers, duplicate detection, DNS outcomes, API validation, persistence, and response shape.
- Use explicit timeouts for DNS and HTTP calls. Handle expected network and parsing failures with safe, useful tool results rather than crashing the qualification flow.
- Do not trust model-generated arithmetic, database facts, or claims unsupported by tool output. Validate the final structured report before persistence.
- Avoid logging API keys or unnecessary personal lead data.
- Do not add dependencies, change public schemas, or alter the scoring rubric without a clear project requirement.

## Verification

Use the repository's existing commands and CI configuration when available. The specification expects tests via `pytest` and a Docker build check. If the project is bootstrapped with `uv`, prefer `uv run pytest`; do not report checks as passing unless they were run successfully.
