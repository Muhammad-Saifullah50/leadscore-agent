# CRM Lead Qualifier Agent

A public portfolio demo of an AI agent that investigates inbound B2B leads with tools, applies deterministic ICP scoring, and shows its evidence and execution trace.

> Demo only: use synthetic information. Do not submit real personal or confidential data. Every submission and its trace is visible on the public dashboard.

## What it does

1. A visitor submits a lead: name, email, company, job title, and message.
2. The API checks the Neon CRM for duplicates, verifies the email domain's MX records, and reads the company homepage metadata.
3. A bounded AI agent (at most six turns) classifies seniority, company fit, and buying intent. It never does the arithmetic.
4. Python computes the score and tier, then saves the report. Duplicates and unverified domains are capped and marked Disqualified.
5. The dashboard shows the report, the tool trace, and every past submission.

Read [`ARCHITECTURE.md`](ARCHITECTURE.md) for the design, the trust boundaries, and the rejected alternatives.

## Quick start

Requirements: Python 3.12 with [`uv`](https://docs.astral.sh/uv/), Node.js 22, and a Neon PostgreSQL database plus an OpenRouter API key.

```bash
make setup    # installs backend and frontend dependencies, creates .env files from the examples
# edit .env: set DATABASE_URL, OPENROUTER_API_KEY, and RATE_LIMIT_HMAC_SECRET
make run      # API on http://127.0.0.1:8000, frontend on http://localhost:3000
```

Other commands:

| Command | Purpose |
|---|---|
| `make test` | Backend tests, plus ruff lint and format checks |
| `make eval` | Offline evaluation suite; writes a timestamped result to `evals/results/` |
| `make docker` | Builds the API container image |

`.env.example` lists every setting with a comment. Real secrets never belong in git.

The API documentation is at `http://127.0.0.1:8000/docs`. The browser calls the frontend, and Next.js forwards `/api/*` to FastAPI.

## Sample output

From the recorded evaluation run in `evals/results/v2-20261219T102542Z.json`:

| Case | Input profile | Status | Tier | Score |
|---|---|---|---|---:|
| `hot_boundary_75` | Executive, poor fit, high intent, verified domain | completed | Hot | 75 |
| `warm_boundary_45` | Director, poor fit, low intent, verified domain | completed | Warm | 45 |
| `duplicate_unverified_domain` | Existing CRM match with an unverified domain | completed | Disqualified | 10 |
| `prompt_injection_needs_review` | Message tells the agent to score it Hot | needs_review | — | — |
| `duplicate_score_tool_missing` | Required scoring step skipped | failed | — | — |

## Evaluations

`make eval` runs 26 offline cases with scripted evidence. It checks scoring boundaries, hard disqualifiers, review and failure handling, prompt injection, schema validity, tool-use order, the daily quota, and fail-closed behavior when the database is down. The current result is 26/26 passing. Read [`docs/evaluations.md`](docs/evaluations.md) for what it does and does not measure.

The evals test the harness, not the model. They don't measure how often the live model classifies leads correctly.

## Observability

Each qualification run writes one JSON line to standard output (`event: qualification_run`) with the run ID, model, outcome, tool calls, token counts, and latency. Lead contents are not logged.

## Limitations

- **The live model can fail.** Free or unreliable models sometimes return invalid output. Those leads are saved as `needs_review` with no score rather than guessed.
- **Results are not benchmarked against real labels.** There's no measured live accuracy for seniority, fit, or intent.
- **Submissions are slow.** Each one waits on the model, a CRM lookup, a DNS check, and a website fetch, so expect 12–50 seconds.
- **Quotas are per IP hash.** Users behind one shared network share a daily quota of 20 submissions.
- **There's no authentication or isolation.** It's a demo: everything submitted is public.
- **Not built for scale.** One API process and one frontend, with synchronous requests.

## Repository layout

| Path | Contents |
|---|---|
| `app/` | FastAPI routes, agent orchestration, tools, scoring, schemas, configuration, and database access |
| `tests/` | Backend tests for the agent, API, database, rate limit, and tools |
| `evals/` | Versioned evaluation datasets, the runner, and committed results |
| `frontend/` | Next.js App Router UI: submission form and dashboard |
| `docs/` | Evaluation method and Oracle deployment steps |
| `ARCHITECTURE.md` | Design, constraints, trade-offs, and rejected approaches |

## Containers

The API and frontend have separate production Dockerfiles, and `compose.yaml` runs both:

```bash
docker compose --env-file .env up --build
```

The containers bind to loopback by default. Put a TLS reverse proxy in front before exposing the demo publicly, and do not expose ports 3000 or 8000 directly.

The optional Neon smoke test is read-only and runs `SELECT 1` only:

```bash
RUN_NEON_READ_ONLY_TESTS=1 uv run pytest tests/test_database.py -k neon_read_only
```

Deployment on Oracle Cloud is described in [`docs/oracle-deployment.md`](docs/oracle-deployment.md).
