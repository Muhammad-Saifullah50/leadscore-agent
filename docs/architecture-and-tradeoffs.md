# Architecture and trade-offs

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
