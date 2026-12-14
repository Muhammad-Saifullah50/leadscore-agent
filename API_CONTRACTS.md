# API Contracts

The API is served by FastAPI. Request and response schemas are defined in `app/schemas.py`.

## `GET /health`

Liveness check. It does not verify Neon availability.

```json
{"status": "ok"}
```

## `POST /api/v1/qualify`

Accepts a lead, atomically reserves a daily quota slot and persists the run before
invoking the agent. The public demo quota is 10 admitted submissions per client IP
per UTC day. Agent/tool failures after admission are persisted and count toward the
quota. A Neon/configuration failure before admission returns `503` without invoking
the agent or claiming that the submission was accepted.

```json
{
  "full_name": "Taylor Example",
  "email": "taylor@example.com",
  "company_name": "Example Systems",
  "job_title": "VP of Engineering",
  "message": "We are evaluating developer infrastructure."
}
```

The completed request returns a `QualificationReport` with a unique `run_id`, the submitted lead, processing status, available evidence, score/tier when supported by evidence, and an execution trace. A handled tool or agent failure is still a persisted report with `needs_review` or `failed`; it is not represented as a fabricated qualification.

Responses:

- `200`: qualification report persisted and returned, including reviewable tool/agent failures.
- `422`: invalid request body.
- `429`: the client IP has reached 10 qualification submissions for the current UTC day.
- `503`: persistence or rate-limit dependencies are unavailable; qualification does not start and the submission is not reported as accepted.

Error responses use:

```json
{
  "error": {
    "code": "backend_not_ready",
    "message": "Backend is not ready yet. Please retry shortly."
  }
}
```

Rate-limit state is stored in Neon using a keyed HMAC of the resolved IP address and UTC date; raw IP addresses are not persisted. Forwarded client-IP headers are honored only when the direct peer matches `TRUSTED_PROXY_IPS`. Configure `RATE_LIMIT_HMAC_SECRET` before enabling qualification.

## `GET /api/v1/leads`

Returns paginated dashboard history, including all finalized processing outcomes. The dashboard highlights a run by matching its `run_id` from the URL.

Query parameters:

- `limit`: 1–100, default 50.
- `offset`: zero or greater, default 0.
- `tier`: optional `Hot`, `Warm`, or `Disqualified`.
- `status`: optional `completed`, `needs_review`, or `failed`.

## `GET /api/v1/leads/{run_id}`

Returns one finalized report by its UUID, for direct links/highlighting of a submission. Returns `404` with code `lead_not_found` if no finalized report exists for that ID.
