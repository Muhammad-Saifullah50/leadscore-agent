# Specification Update: Neon PostgreSQL

This update records the approved persistence decision for the CRM Lead Qualifier Agent. It supersedes SQLite-specific persistence and deployment instructions in `Technical Specification — P1 CRM Lead Qualifier Agent.pdf`. The PDF remains the source for product behavior, scoring rules, tool behavior, and other architecture details not changed here.

## Approved persistence architecture

- Use Neon PostgreSQL as the application's database in local and hosted environments.
- Store qualification runs, seeded CRM accounts, and daily rate-limit state in PostgreSQL. Keep all submitted outcomes, including duplicates and disqualified leads, for auditability.
- Initialize the required schema and seed records idempotently. Do not rely on a local `crm.db` file or a SQLite volume.
- Keep the Neon connection string and any other credentials in environment configuration; never commit secrets.
- Make database readiness a prerequisite for accepting a qualification request. If Neon cannot persist the submission or rate-limit state, return HTTP `503` with error code `backend_not_ready` before invoking the model. Do not claim the request was accepted.
- Keep `/health` as a liveness endpoint that returns `{"status":"ok"}` without checking Neon availability. Database-backed operations report unavailable dependencies with the documented `503` response.
- Keep the daily qualification quota in PostgreSQL so it survives application restarts. Store a keyed client-IP hash rather than the raw IP, and trust forwarded client-IP headers only from the configured reverse proxy.

## Agent output and persistence boundary

- The OpenAI Agents SDK runner uses a maximum of six turns. It captures a typed internal `AgentAssessment` through a structured function-tool call, rather than relying on provider-specific JSON-schema output support.
- The default model is `google/gemma-4-31b-it:free` through LiteLLM and OpenRouter, configurable with `OPENROUTER_MODEL`, `OPENROUTER_API_KEY`, and `OPENROUTER_API_BASE`.
- The application harness validates the assessment against actual structured tool results, recomputes the score and tier in Python, and assembles the public `QualificationReport`.
- Persist and display only the harness-assembled report and a concise trace derived from actual tool results. Do not persist or expose raw model completions, conversation history, or chain-of-thought.
- If tool evidence is missing, return `needs_review` without a final score or tier. If the run fails validation, crashes, or reaches the turn limit, persist `failed` when Neon is available.
- If Neon becomes unavailable before the run starts, return the documented `503 backend_not_ready` response without invoking the agent. If the final write fails after a run was started, return `503`; reconcile stale `started` runs to `failed` after database recovery.

## Superseded PDF details

Where the original PDF mentions SQLite, `data/crm.db`, SQLite tables, local SQLite persistence, mounting a SQLite data directory, SQLite-specific setup, or direct model output as the persisted report, use the Neon PostgreSQL and agent-harness architecture above instead. The public API contracts, scoring rubric, auditability requirements, tool timeouts, and bounded agent behavior remain unchanged.
