import LeadForm from "./lead-form";

const STEPS = [
  {
    title: "Check the CRM",
    tool: "check_crm_database",
    body: "Looks for duplicate leads and existing accounts for the same person or company.",
  },
  {
    title: "Verify the email domain",
    tool: "verify_email_and_domain",
    body: "Confirms the work email domain publishes MX records.",
  },
  {
    title: "Enrich the company",
    tool: "enrich_company_website",
    body: "Reads homepage metadata from the corporate domain for company context.",
  },
  {
    title: "Score the fit",
    tool: "calculate_icp_score",
    body: "Applies a deterministic score for domain, seniority, company fit and buying intent.",
  },
];

const TIERS = [
  { label: "Hot", range: "75–100", className: "tier-hot" },
  { label: "Warm", range: "45–74", className: "tier-warm" },
  { label: "Disqualified", range: "0–44", className: "tier-disqualified" },
];

export default function Home() {
  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Qualify a lead</h1>
          <p className="page-subtitle">
            Submit an inbound B2B lead. An agent checks the evidence with tools and applies a
            deterministic ICP score.
          </p>
        </div>
      </header>

      <div className="notice notice-warning" role="note">
        <strong>Public demo.</strong> Use synthetic information only. Do not submit real
        personal or confidential data. Submissions appear on the public runs dashboard.
      </div>

      <div className="split-layout">
        <LeadForm />

        <aside className="card side-card" aria-labelledby="how-heading">
          <h2 id="how-heading">How qualification works</h2>
          <ol className="steps">
            {STEPS.map((step) => (
              <li className="step" key={step.tool}>
                <span className="step-title">{step.title}</span>
                <code className="step-tool">{step.tool}</code>
                <p>{step.body}</p>
              </li>
            ))}
          </ol>

          <h3 className="side-subheading">Score tiers</h3>
          <ul className="tier-legend">
            {TIERS.map((tier) => (
              <li key={tier.label}>
                <span className={`tier-badge ${tier.className}`}>{tier.label}</span>
                <span className="muted">{tier.range}</span>
              </li>
            ))}
          </ul>
          <p className="muted side-note">
            Duplicate leads and unverified domains are capped at 10 points and marked
            Disqualified.
          </p>
        </aside>
      </div>
    </div>
  );
}
