# CRM Lead Qualifier Agent

A public portfolio demo of an agent that investigates inbound B2B leads with tools, applies deterministic ICP scoring, and exposes its evidence and execution trace.

> Demo only: use synthetic information. Do not submit real personal or confidential data. Submissions and traces will be visible on the public dashboard.

## Stack

- Python 3.12, FastAPI, Pydantic v2, and `uv`
- Next.js App Router, TypeScript, and npm
- Neon PostgreSQL for qualification reports, CRM seed data, and persistent daily rate limits

## Current status

Steps 1–3 establish the project contracts, Neon persistence/tools, and bounded OpenAI Agents SDK harness. Step 4 implements the qualification and dashboard APIs, persistent daily quota, and portfolio UI. The app creates its schema and seed rows idempotently when an API operation first reaches Neon. Qualification and history operations fail closed when Neon is unavailable; `/health` remains a liveness check.

The approved database decision and the SQLite-specific sections superseded in the original technical specification are documented in [`SPECIFICATION-UPDATE.md`](SPECIFICATION-UPDATE.md).

## Run locally

Configure the backend settings from `.env.example` in `.env`. Set `DATABASE_URL`,
`RATE_LIMIT_HMAC_SECRET` (use a long random secret, for example
`openssl rand -hex 32`), and `OPENROUTER_API_KEY`. `OPENROUTER_MODEL` defaults to
`google/gemma-4-31b-it:free`. Leave `TRUSTED_PROXY_IPS` empty for direct local
development; set it to the Oracle reverse proxy's IP/CIDR in deployment. Add the
deployed frontend origin to `CORS_ALLOWED_ORIGINS`.

```bash
cp .env.example .env
```

Backend:

```bash
uv sync --group dev
uv run uvicorn app.main:app --reload
```

Frontend, in a second terminal:

```bash
cd frontend
cp .env.example .env.local
npm run dev
```

The backend API documentation is available at `http://localhost:8000/docs`.
The browser calls the frontend origin; Next.js proxies `/api/*` to FastAPI.
For local development the proxy defaults to `http://127.0.0.1:8000`; if FastAPI
runs elsewhere, set `API_SERVER_ORIGIN` in `frontend/.env.local` and restart
Next.js.
The UI warns that this is a public demo: submissions and traces are visible, so
use only synthetic data. The dashboard supports tier/status filters and direct
run links such as `/dashboard?run_id=<uuid>`.

Run backend contract tests:

```bash
uv run pytest
```

Run the versioned offline evaluation suite and write its summary:

```bash
uv run python -m evals.run --output evals/results/v1.json
```

See [`docs/evaluations.md`](docs/evaluations.md) for coverage and metric
definitions, [`docs/architecture-and-tradeoffs.md`](docs/architecture-and-tradeoffs.md)
for the design summary, and [`docs/oracle-deployment.md`](docs/oracle-deployment.md)
for the OCI deployment procedure.

## Containers

The API and frontend have separate production Dockerfiles. To build and run them
locally with Docker Compose:

```bash
cp .env.example .env
# Fill the required settings in .env before starting the API.
docker compose --env-file .env up --build
```

The containers bind to loopback by default. Put a TLS reverse proxy in front
before exposing the demo publicly; do not expose ports 3000 or 8000 directly.

The optional Neon smoke test is read-only and runs `SELECT 1` only:

```bash
RUN_NEON_READ_ONLY_TESTS=1 uv run pytest tests/test_database.py -k neon_read_only
```
