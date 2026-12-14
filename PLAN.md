# CRM Lead Qualifier Agent — Project Plan

## Working principles

- Keep the implementation easy to read: small functions, straightforward control flow, clear names, and no unnecessary abstractions or dependencies.
- Build and discuss one step at a time. Agree on each step before moving on.
- Keep scoring deterministic; the model must not invent tool results or scores.
- Make decisions, traces, tests, and evaluation results visible so a reviewer can understand and verify the engineering.
- This is a public portfolio demo, not a production CRM. Show demo submissions openly, but warn visitors not to enter real personal or confidential information.

## Steps

### 1. Project foundation and contracts

Use Next.js App Router for the frontend, FastAPI for the backend, and Neon PostgreSQL for persistence. Define request/report schemas, API behavior, the three processing statuses (`completed`, `needs_review`, `failed`), and the scoring rubric. The public dashboard shows all submissions; return a unique run ID so the submitter can identify their own result and trace.

**Proof:** foundation is scaffolded; schemas, setup instructions, API contracts, and tests for validation/readiness responses are in place. Contract tests pass. Agent-success contract scenarios will be expanded with later steps.

### 2. Database and qualification tools

Implement Neon PostgreSQL persistence and idempotent seed data, then build duplicate lookup, email/domain verification, website enrichment, and deterministic scoring as small, testable functions. Store qualification runs and persistent rate-limit state in PostgreSQL. Use network timeouts and mock external services in tests. `SPECIFICATION-UPDATE.md` records the approved Neon choice and supersedes SQLite-specific instructions in the original PDF.

**Proof:** unit tests for normal cases, scoring boundaries, and expected network/database failures.

### 3. Fault-tolerant agent loop

Persist a submission before running the bounded OpenAI Agents SDK loop. Use a typed internal `AgentAssessment` with a six-turn maximum; the harness validates tool evidence, recomputes scores, and assembles the public `QualificationReport`. Use timeouts, retry one transient provider error at most, and record actual tool events—not model-written reasoning—in the trace. If evidence is unavailable or the loop crashes, persist a clear `needs_review` or `failed` outcome rather than fabricating a qualification. Keep operational status separate from the Hot/Warm/Disqualified business tier.

**Proof:** fault-injection tests for unavailable tools, invalid tool output, exceptions, and turn-limit exhaustion, showing safe outcomes and useful traces.

### 4. API, persistence flow, and portfolio UI

Expose the health, qualification, and lead-history endpoints. Limit qualification submissions to 10 requests per client IP per UTC day; return `429` after the limit. Keep the quota in PostgreSQL so app restarts do not reset it, store a keyed IP hash rather than a raw IP, and trust forwarded IP headers only from the configured Oracle reverse proxy. If Neon is unavailable, fail closed before starting qualification and return HTTP `503` with code `backend_not_ready` and a message that the backend is not ready yet; do not claim that the submission was accepted. Connect the lead form, sample presets, and public dashboard/trace view to the API; highlight the current submission by run ID.

**Proof:** API integration and rate-limit tests, including a database-unavailable test that verifies the `503` response and confirms the agent was not invoked, plus a locally runnable end-to-end demo.

### 5. Evaluations, packaging, and presentation

Create a small, versioned evaluation set covering Hot, Warm, Disqualified, duplicate, ambiguous, and failure scenarios. Measure tier/score correctness, schema validity, tool-use behavior, rate limits, and graceful failure handling. Add a repeatable evaluation command and summarize results; package and deploy the app on Oracle with the Neon connection configured securely.

**Proof:** reproducible evaluation results, tests/CI, architecture and trade-off notes, and public demo instructions a recruiter can use to verify the project.
