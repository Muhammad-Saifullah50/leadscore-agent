# Architecture and trade-offs

## Constraints

- A public portfolio demo, not a production CRM: no accounts, no tenant isolation, synthetic data only.
- The model is a free OpenRouter model by default, so its output must be validated, never trusted.
- Scores and tiers must be reproducible, so arithmetic lives in Python.
- The database is the system of record for quota and history; if it is down, the API refuses work rather than guessing.
- Deployed on one Oracle VM behind a reverse proxy, with a Neon PostgreSQL database.

## Request path

```text
Browser
  ├─ POST /api/v1/qualify ──> FastAPI
  │                            ├─ resolve client IP; trust forwarding only from configured proxy
  │                            ├─ Neon transaction: reserve UTC quota + persist started run
  │                            ├─ bounded Agents SDK tool loop
  │                            └─ validate evidence, recompute score, persist final report
  └─ GET /api/v1/leads ─────> FastAPI ──> Neon (paginated public report history)
```

The Next.js UI is a client of the FastAPI contract. The qualification response
includes a run ID; `/dashboard?run_id=...` makes the highlighted result
refreshable and shareable. Lead history is intentionally public demo data and
always includes finalized outcomes, including duplicates, disqualified leads,
review cases, and failures.

## Boundaries and trust

- Pydantic validates inbound leads and report shapes.
- The Agents SDK classifies semantic labels and may paraphrase sourced metadata.
  The Python harness validates tool evidence, recomputes all score arithmetic,
  and assembles the report.
- The LLM may paraphrase retrieved homepage metadata for `company_summary`.
  The harness checks content words against the source metadata and omits the
  paraphrase if unsupported; it never asks the model to add outside company facts.
- Tool events—not model-authored chain-of-thought—form the public trace.
- PostgreSQL stores qualification runs and rate-limit buckets. A single
  transaction reserves a daily slot and inserts the initial run, so a failed
  insert rolls back the quota increment.
- The rate-limit key is an HMAC of the resolved IP; raw addresses are not
  persisted. Forwarded addresses are ignored unless the direct peer is in the
  configured trusted-proxy ranges.
- The frontend contains only the public API origin. Neon and provider secrets
  are supplied to the backend at runtime.

## Deliberate trade-offs

| Choice | Benefit | Cost or limitation |
|---|---|---|
| Synchronous qualification response | Simple demo flow; submitter immediately receives the persisted report and trace | Slow provider calls keep an HTTP request open; a queue would be appropriate at production scale |
| Neon PostgreSQL for state and quota | Durable across restarts; atomic quota/run admission | Database availability is required before qualification; API fails closed with 503 |
| Public demo dashboard | Recruiters can inspect the complete workflow without accounts | Only synthetic information is appropriate; no authentication or tenant isolation is provided |
| HMAC-based IP buckets | Enforces per-client quotas without storing raw IPs | Secret rotation starts new buckets; proxy configuration must match the actual network path |
| Scripted offline evaluation set | Repeatable, fast, and free of provider/network variance | Does not estimate real-world model classification accuracy |
| One API and one frontend container | Small operational footprint for a portfolio demo | Not intended for horizontal scaling, automated failover, or high-volume traffic |

## Rejected approaches

- **Model-generated scores or tiers.** Rejected: arithmetic must be reproducible and auditable. The model submits labels; Python computes the score and checks it again before saving.
- **Provider JSON-schema structured output (`output_type`).** Rejected: not every provider supports it. The assessment is a typed tool call instead, which also stops the run cleanly.
- **Free-text reasoning in the report.** Rejected: it's unverifiable and could leak chain-of-thought. The public trace records tool events only.
- **SQLite for state.** Superseded by Neon PostgreSQL, as recorded in `SPECIFICATION-UPDATE.md`: the quota and history need to survive restarts and be shared.
- **In-memory rate limiting.** Rejected: restarts would reset every quota.
- **A live model in the evaluation suite.** Rejected: results would vary between runs and cost money on every check. Evals use scripted evidence and test the harness.
- **Rule-based classification only.** Rejected for seniority, fit, and intent: keyword rules miss most real job titles and messages. The model handles only these labels, and the code still owns everything exact.

## Observability

- Each qualification run writes one JSON log line (`event: qualification_run`) to standard output. It records the run ID, model, outcome, error code, tool calls, model requests, token counts, and latency.
- The line never includes lead fields, email addresses, or raw model text.
- Logs go to container or process output. There's no separate log file or external tracing service.
- Cost is not calculated. OpenRouter prices vary by model, so token counts are recorded for you to price separately.

## Known limitations

- Classification quality depends on the model, which can return invalid output. Those runs are saved as `needs_review` rather than scored.
- Evaluations check the harness, not the model. There is no measured live accuracy for seniority, fit, or intent.
- The synchronous request path keeps the browser waiting 12–50 seconds per submission.
- The daily quota is per IP hash, so users behind a shared NAT share one quota.
