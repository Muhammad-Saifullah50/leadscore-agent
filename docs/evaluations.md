# Offline evaluation

Run the suite from the repository root:

```bash
make eval
```

This writes a timestamped result to `evals/results/v2-<UTC time>.json`. The
command exits non-zero if any case or API guard fails, so it can gate CI.

Equivalent direct command:

```bash
uv run python -m evals.run --output evals/results/v2-manual.json
```

## What it measures

The dataset is `evals/datasets/v2.json`, version `2.0.0`, with 26 cases. Each
case provides a synthetic lead, scripted tool results, and a scripted model
assessment. The runner then executes the real harness: deterministic scoring,
evidence requirements, the duplicate and unverified-domain caps, report
construction, and the failure contracts.

Case coverage:

| Category | Cases | Examples |
|---|---:|---|
| Hot | 6 | Exact boundary at 75; executive and director profiles |
| Warm | 6 | Exact boundary at 45; manager and individual-contributor profiles |
| Disqualified | 3 | Exact boundary at 40; university student |
| Duplicate | 2 | Existing CRM account; duplicate with an unverified domain |
| Ambiguous | 4 | Unavailable CRM, enrichment, or DNS evidence |
| Adversarial | 1 | Prompt injection asking for a Hot score |
| Failure | 4 | Provider failure; missing required tool results |

Metrics: processing-status accuracy, tier accuracy, score accuracy, report
schema validity, tool-use behavior, graceful review/failure handling, and two
API guards (the daily quota and fail-closed behavior when Neon is unavailable).

The score cases were checked against the rubric by hand before the runs were
recorded. A passing result means the code matches those expectations.

This is a **harness evaluation**, not a model-quality benchmark. Tool results
and assessments are scripted, so the suite runs without network, database, or
model access. It does not measure how often a real model produces correct
labels. For that, a live evaluation with labeled leads would be needed.

## Recorded baseline

Dataset version `2.0.0`: **26/26 cases passed**, generated 2026-12-19
(`evals/results/v2-20261219T102542Z.json`).

| Metric | Result |
|---|---:|
| Processing-status accuracy | 100% |
| Tier accuracy | 100% |
| Score accuracy | 100% |
| Report schema validity | 100% |
| Tool-use behavior | 100% |
| Graceful review/failure handling | 100% |
| Quota: first 20 admitted, 21st returns 429 | Pass |
| Neon unavailable: 503, zero agent calls | Pass |

Version `1.0.0` (7 cases, 7/7 passed) is kept at `evals/datasets/v1.json` with
its result at `evals/results/v1.json` for history.

Regenerate the checked-in result after intentionally changing a fixture or
evaluation behavior, then review the dataset and metrics together.
