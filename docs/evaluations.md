# Offline evaluation

Run the versioned suite from the repository root:

```bash
uv run python -m evals.run
```

To save a machine-readable result:

```bash
uv run python -m evals.run --output evals/results/v1.json
```

The versioned dataset is `evals/datasets/v1.json`. It covers a Hot lead, a Warm
lead, hard disqualification, a duplicate, ambiguous evidence, a provider
failure, and a finalization failure caused by missing required enrichment.
Results are deterministic and require no Neon connection, DNS/HTTP calls, or
model API key.

The runner measures processing-status, tier, and score correctness; report
schema round-tripping; expected tool-evidence traces; review/failure handling;
the 10th/11th API quota boundary; and fail-closed behavior when Neon is
unavailable. The quota and backend-availability checks exercise the FastAPI
route with database/agent functions replaced by controlled fakes.

This is a **harness evaluation**, not a model-quality benchmark: tool results
and semantic assessments are scripted fixtures. It verifies deterministic
scoring, evidence requirements, report construction, API safeguards, and
failure contracts without making paid or nondeterministic provider calls.

## Recorded baseline

Dataset version `1.0.0`: **7/7 scenarios passed**.

| Metric | Result |
|---|---:|
| Processing-status accuracy | 100% |
| Tier accuracy | 100% |
| Score accuracy | 100% |
| Report schema validity | 100% |
| Tool-use behavior | 100% |
| Graceful review/failure handling | 100% |
| Quota: first 10 admitted, 11th returns 429 | Pass |
| Neon unavailable: 503, zero agent calls | Pass |

Regenerate the checked-in result after intentionally changing a fixture or
evaluation behavior, then review the dataset and metrics together.
