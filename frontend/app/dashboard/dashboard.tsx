"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import {
  ApiError,
  getLead,
  getLeads,
  LeadListResponse,
  ProcessingStatus,
  QualificationReport,
  Tier,
  TraceEntry,
} from "../lib/api";

const PAGE_SIZE = 20;

const TIER_OPTIONS: Array<{ value: Tier | ""; label: string }> = [
  { value: "", label: "All" },
  { value: "Hot", label: "Hot" },
  { value: "Warm", label: "Warm" },
  { value: "Disqualified", label: "Disqualified" },
];

const STATUS_OPTIONS: Array<{ value: ProcessingStatus; label: string }> = [
  { value: "completed", label: "Completed" },
  { value: "needs_review", label: "Needs review" },
  { value: "failed", label: "Failed" },
];

function pretty(value: string | null | undefined): string {
  if (!value) return "Not available";
  return value.replaceAll("_", " ");
}

function yesNo(value: boolean | null): string {
  if (value === null) return "Not available";
  return value ? "Yes" : "No";
}

function statusLabel(status: ProcessingStatus): string {
  return STATUS_OPTIONS.find((option) => option.value === status)?.label ?? status;
}

function StatusPill({ status }: { status: ProcessingStatus }) {
  return <span className={`pill status-${status}`}>{statusLabel(status)}</span>;
}

function TierBadge({ tier }: { tier: Tier | null }) {
  if (!tier) return <span className="muted">—</span>;
  return <span className={`tier-badge tier-${tier.toLowerCase()}`}>{tier}</span>;
}

function Trace({ entries }: { entries: TraceEntry[] }) {
  if (entries.length === 0) {
    return <p className="muted">No execution events were recorded.</p>;
  }

  return (
    <ol className="trace-list">
      {entries.map((entry, index) => (
        <li className="trace-entry" key={`${entry.occurred_at}-${entry.step}-${index}`}>
          <div className="trace-meta">
            <span className={`trace-status trace-${entry.status}`}>{entry.status}</span>
            <time dateTime={entry.occurred_at}>
              {new Date(entry.occurred_at).toLocaleString()}
            </time>
          </div>
          <strong>
            {entry.step}
            {entry.tool_name ? ` · ${entry.tool_name}` : ""}
          </strong>
          <p>{entry.message}</p>
        </li>
      ))}
    </ol>
  );
}

function CloseLink({ href }: { href: string }) {
  return (
    <Link aria-label="Close run details" className="icon-button" href={href} scroll={false}>
      <svg aria-hidden="true" fill="none" height="18" stroke="currentColor" strokeLinecap="round" strokeWidth="2" viewBox="0 0 24 24" width="18">
        <path d="M6 6l12 12M18 6L6 18" />
      </svg>
    </Link>
  );
}

function ReportDetails({
  report,
  closeHref,
}: {
  report: QualificationReport;
  closeHref: string;
}) {
  const score = report.icp_score ?? 0;

  return (
    <>
      <div className="drawer-header">
        <div className="drawer-title">
          <p className="eyebrow">Run details</p>
          <h2 id="selected-report-heading">{report.lead.full_name}</h2>
          <p className="muted">
            {report.lead.job_title} · {report.lead.company_name}
          </p>
        </div>
        <CloseLink href={closeHref} />
      </div>

      <div className="drawer-body">
        <div className="drawer-summary">
          <StatusPill status={report.processing_status} />
          <TierBadge tier={report.tier} />
        </div>

        <div className="score-block">
          <div className="score-head">
            <span>ICP score</span>
            <strong>{report.icp_score === null ? "—" : `${report.icp_score}/100`}</strong>
          </div>
          <div
            aria-label="ICP score"
            aria-valuemax={100}
            aria-valuemin={0}
            aria-valuenow={score}
            className="score-track"
            role="meter"
          >
            <div className="score-fill" style={{ width: `${score}%` }} />
          </div>
        </div>

        <dl className="facts">
          <div>
            <dt>Email domain</dt>
            <dd>{report.extracted_domain ?? "Not available"}</dd>
          </div>
          <div>
            <dt>Domain verified</dt>
            <dd>{yesNo(report.domain_verified)}</dd>
          </div>
          <div>
            <dt>Duplicate</dt>
            <dd>{yesNo(report.is_duplicate)}</dd>
          </div>
          <div>
            <dt>Seniority</dt>
            <dd>{pretty(report.seniority)}</dd>
          </div>
          <div>
            <dt>Company fit</dt>
            <dd>{pretty(report.company_fit)}</dd>
          </div>
          <div>
            <dt>Buying intent</dt>
            <dd>{pretty(report.buying_intent)}</dd>
          </div>
        </dl>

        <section className="drawer-section">
          <h3>Submitted lead</h3>
          <dl className="facts">
            <div>
              <dt>Email</dt>
              <dd>{report.lead.email}</dd>
            </div>
          </dl>
          <p>{report.lead.message}</p>
        </section>

        {report.company_summary ? (
          <section className="drawer-section">
            <h3>Company summary</h3>
            <p>{report.company_summary}</p>
          </section>
        ) : null}
        {report.reasoning ? (
          <section className="drawer-section">
            <h3>Qualification summary</h3>
            <p>{report.reasoning}</p>
          </section>
        ) : null}
        {report.recommended_action ? (
          <section className="drawer-section">
            <h3>Recommended action</h3>
            <p>{report.recommended_action}</p>
          </section>
        ) : null}
        {report.error_message ? (
          <p className="alert alert-warning" role="status">
            {report.error_message}
          </p>
        ) : null}

        <details className="trace-details" open>
          <summary>Execution trace ({report.trace.length} events)</summary>
          <Trace entries={report.trace} />
        </details>
      </div>
    </>
  );
}

function Dashboard() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const runId = searchParams.get("run_id");
  const [tier, setTier] = useState<Tier | "">("");
  const [status, setStatus] = useState<ProcessingStatus | "">("");
  const [offset, setOffset] = useState(0);
  const [historyState, setHistoryState] = useState<{
    key: string;
    result: LeadListResponse | null;
    error: string;
  }>({ key: "", result: null, error: "" });
  const [detailState, setDetailState] = useState<{
    runId: string | null;
    report: QualificationReport | null;
    error: string;
  }>({ runId: null, report: null, error: "" });
  const queryKey = `${tier}:${status}:${offset}`;
  const history = historyState.key === queryKey ? historyState.result : null;
  const listError = historyState.key === queryKey ? historyState.error : "";
  const isLoadingHistory = historyState.key !== queryKey;
  const selectedReport = detailState.runId === runId ? detailState.report : null;
  const detailError = detailState.runId === runId ? detailState.error : "";
  const isLoadingDetail = Boolean(runId) && detailState.runId !== runId;

  useEffect(() => {
    let active = true;
    getLeads({
      limit: PAGE_SIZE,
      offset,
      tier: tier || undefined,
      status: status || undefined,
    })
      .then((result) => {
        if (active) setHistoryState({ key: queryKey, result, error: "" });
      })
      .catch((error: unknown) => {
        if (active) {
          setHistoryState({
            key: queryKey,
            result: null,
            error:
              error instanceof ApiError
                ? error.message
                : "Could not load the qualification history.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [offset, queryKey, status, tier]);

  useEffect(() => {
    let active = true;
    if (!runId) {
      return () => {
        active = false;
      };
    }

    getLead(runId)
      .then((report) => {
        if (active) setDetailState({ runId, report, error: "" });
      })
      .catch((error: unknown) => {
        if (active) {
          setDetailState({
            runId,
            report: null,
            error:
              error instanceof ApiError
                ? error.message
                : "Could not load this qualification report.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [runId]);

  function selectRun(selectedRunId: string) {
    const params = new URLSearchParams(searchParams.toString());
    params.set("run_id", selectedRunId);
    router.push(`${pathname}?${params.toString()}`, { scroll: false });
  }

  const closeParams = new URLSearchParams(searchParams.toString());
  closeParams.delete("run_id");
  const closeQuery = closeParams.toString();
  const closeHref = closeQuery ? `${pathname}?${closeQuery}` : pathname;

  const total = history?.total ?? 0;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const firstItem = total === 0 ? 0 : offset + 1;
  const lastItem = Math.min(offset + PAGE_SIZE, total);

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Qualification runs</h1>
          <p className="page-subtitle">
            Every demo submission with its score, tier and execution trace. Newest first.
          </p>
        </div>
        <Link className="button button-primary" href="/qualify">
          New submission
        </Link>
      </header>

      <section className="card" aria-labelledby="history-heading">
        <div className="toolbar">
          <h2 className="visually-hidden" id="history-heading">
            All qualification runs
          </h2>
          <div className="segmented" role="group" aria-label="Filter by business tier">
            {TIER_OPTIONS.map((option) => (
              <button
                aria-pressed={tier === option.value}
                className={`segmented-option${tier === option.value ? " is-active" : ""}`}
                key={option.label}
                onClick={() => {
                  setTier(option.value);
                  setOffset(0);
                }}
                type="button"
              >
                {option.label}
              </button>
            ))}
          </div>
          <label className="toolbar-select">
            <span>Status</span>
            <select
              onChange={(event) => {
                setStatus(event.target.value as ProcessingStatus | "");
                setOffset(0);
              }}
              value={status}
            >
              <option value="">All statuses</option>
              {STATUS_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {listError ? (
          <p className="alert alert-error card-alert" role="alert">
            {listError}
          </p>
        ) : null}

        {isLoadingHistory && !listError ? (
          <p className="muted card-alert">Loading submissions…</p>
        ) : null}

        {!isLoadingHistory && !listError && history?.items.length === 0 ? (
          <div className="empty-state">
            <p>No submissions match these filters yet.</p>
            <Link className="button button-secondary button-small" href="/qualify">
              Submit a sample lead
            </Link>
          </div>
        ) : null}

        {history && history.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Lead</th>
                  <th scope="col">Company</th>
                  <th scope="col">Tier</th>
                  <th className="num" scope="col">
                    Score
                  </th>
                  <th scope="col">Status</th>
                  <th scope="col">Submitted</th>
                </tr>
              </thead>
              <tbody>
                {history.items.map((report) => {
                  const isSelected = runId === report.run_id;
                  return (
                    <tr
                      aria-selected={isSelected}
                      className={isSelected ? "is-selected" : undefined}
                      key={report.run_id}
                      onClick={() => selectRun(report.run_id)}
                    >
                      <td>
                        <button
                          aria-pressed={isSelected}
                          className="row-button"
                          type="button"
                        >
                          <span className="cell-primary">{report.lead.full_name}</span>
                          <span className="cell-secondary">{report.lead.job_title}</span>
                        </button>
                      </td>
                      <td>{report.lead.company_name}</td>
                      <td>
                        <TierBadge tier={report.tier} />
                      </td>
                      <td className="num">{report.icp_score ?? "—"}</td>
                      <td>
                        <StatusPill status={report.processing_status} />
                      </td>
                      <td>
                        <time dateTime={report.created_at}>
                          {new Date(report.created_at).toLocaleDateString()}
                        </time>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}

        <footer className="table-footer">
          <span className="muted">
            {total === 0 ? "No results" : `Showing ${firstItem}–${lastItem} of ${total}`}
          </span>
          <nav aria-label="Dashboard pages" className="pagination">
            <button
              className="button button-secondary button-small"
              disabled={offset === 0 || isLoadingHistory}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              type="button"
            >
              Previous
            </button>
            <span className="muted">
              Page {Math.min(currentPage, pageCount)} of {pageCount}
            </span>
            <button
              className="button button-secondary button-small"
              disabled={offset + PAGE_SIZE >= total || isLoadingHistory}
              onClick={() => setOffset(offset + PAGE_SIZE)}
              type="button"
            >
              Next
            </button>
          </nav>
        </footer>
      </section>

      {runId ? (
        <aside className="drawer" aria-labelledby="selected-report-heading" aria-live="polite">
          {selectedReport ? (
            <ReportDetails closeHref={closeHref} report={selectedReport} />
          ) : (
            <>
              <div className="drawer-header">
                <div className="drawer-title">
                  <h2 id="selected-report-heading">
                    {isLoadingDetail ? "Loading run…" : "Run unavailable"}
                  </h2>
                </div>
                <CloseLink href={closeHref} />
              </div>
              {detailError ? (
                <div className="drawer-body">
                  <p className="alert alert-error" role="alert">
                    {detailError}
                  </p>
                </div>
              ) : null}
            </>
          )}
        </aside>
      ) : null}
    </div>
  );
}

export default Dashboard;
