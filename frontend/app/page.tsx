import Link from "next/link";

const PIPELINE = [
  {
    title: "Submit",
    detail: "A visitor sends five fields: name, work email, company, job title and message. Pydantic validates every field.",
  },
  {
    title: "Reserve and persist",
    detail: "One Neon transaction reserves the visitor's daily slot and saves the run. If the database is down, the API returns 503 and no model is called.",
  },
  {
    title: "Investigate",
    detail: "A bounded agent (at most six turns) checks the CRM, verifies MX records and, for verified domains, reads the homepage.",
  },
  {
    title: "Classify",
    detail: "The agent submits semantic labels only: seniority, company fit and buying intent, plus an optional grounded summary.",
  },
  {
    title: "Score",
    detail: "calculate_icp_score runs in Python. The harness recomputes the score from validated evidence; the model never sets it.",
  },
  {
    title: "Validate and save",
    detail: "The harness checks each claim against tool output, applies hard disqualifiers and stores the report with its trace.",
  },
  {
    title: "Review",
    detail: "The dashboard shows the report, the tool trace and every past submission, including duplicates and failures.",
  },
];

const TOOLS = [
  {
    name: "check_crm_database",
    kind: "Lookup",
    detail: "Matches the lead's email or domain against CRM accounts and prior runs. Returns is_duplicate and the matching account, if any.",
  },
  {
    name: "verify_email_and_domain",
    kind: "DNS",
    detail: "Checks the email domain's MX records with a short DNS timeout. Returns verified or unverified.",
  },
  {
    name: "enrich_company_website",
    kind: "HTTP",
    detail: "Reads the homepage title and description. Only public hosts are allowed, responses are capped at 1 MB and redirects at five.",
  },
  {
    name: "calculate_icp_score",
    kind: "Deterministic",
    detail: "Adds up the rubric in Python and assigns the tier. Returns the points for each category so the score can be audited.",
  },
  {
    name: "submit_assessment",
    kind: "Typed output",
    detail: "Hands the semantic labels to the harness and ends the run. Invalid or unsupported labels become null, not guesses.",
  },
];

const SCORE_RUBRIC = [
  { label: "Verified corporate domain", points: "+20" },
  { label: "Executive", points: "+35", group: "Seniority" },
  { label: "Director", points: "+25", group: "Seniority" },
  { label: "Manager", points: "+15", group: "Seniority" },
  { label: "Individual contributor or student", points: "+5", group: "Seniority" },
  { label: "Strong company fit", points: "+25", group: "Company fit" },
  { label: "Moderate company fit", points: "+15", group: "Company fit" },
  { label: "Poor company fit", points: "+0", group: "Company fit" },
  { label: "High buying intent", points: "+20", group: "Buying intent" },
  { label: "Medium buying intent", points: "+10", group: "Buying intent" },
  { label: "Low buying intent", points: "+0", group: "Buying intent" },
];

const TIERS = [
  { label: "Hot", range: "75–100", className: "tier-hot", note: "Route to sales for prompt follow-up." },
  { label: "Warm", range: "45–74", className: "tier-warm", note: "Worth nurturing; review the evidence." },
  {
    label: "Disqualified",
    range: "0–44",
    className: "tier-disqualified",
    note: "Includes duplicates and unverified domains, which are capped at 10 points.",
  },
];

const SAMPLE_OUTCOMES = [
  { input: "Executive, poor fit, high intent, verified domain", tier: "Hot", score: 75 },
  { input: "Director, poor fit, low intent, verified domain", tier: "Warm", score: 45 },
  { input: "Existing CRM match with an unverified domain", tier: "Disqualified", score: 10 },
];

const TRUST_POINTS = [
  "Scores are Python arithmetic. The model returns labels and cannot override a score or tier.",
  "Lead text is untrusted. Prompt injection in the message is treated as data, and the evaluation suite tests it.",
  "The public trace records tool events only. Model reasoning and chain-of-thought are never stored or shown.",
  "Rate limits use a keyed HMAC of the client IP, so raw addresses are not stored. Forwarded IPs are trusted only from the configured proxy.",
  "Neon outages fail closed with 503 backend_not_ready before any qualification starts.",
];

const STACK = [
  { group: "Backend", items: "Python 3.12 · FastAPI · Pydantic v2 · OpenAI Agents SDK · LiteLLM" },
  { group: "Model access", items: "OpenRouter (free model by default, configurable)" },
  { group: "Data", items: "Neon PostgreSQL · psycopg" },
  { group: "Frontend", items: "Next.js 16 · React 19 · TypeScript" },
  { group: "Tooling", items: "uv · Docker · pytest · ruff · offline evaluation suite" },
];

export default function Home() {
  return (
    <div className="landing">
      <header className="landing-nav">
        <Link className="landing-brand" href="/" aria-label="LeadScore home">
          <span className="landing-brand-mark" aria-hidden="true">LS</span>
          <span>LeadScore<span className="landing-brand-dot">.</span></span>
        </Link>
        <nav className="landing-nav-links" aria-label="Main">
          <a href="#workflow">How it works</a>
          <a href="#scoring">Scoring</a>
          <a href="#stack">Stack</a>
        </nav>
        <Link className="landing-nav-cta" href="/qualify">
          Try the demo <span aria-hidden="true">↗</span>
        </Link>
      </header>

      <section className="landing-hero">
        <div className="landing-hero-inner">
          <div className="landing-hero-copy">
            <span className="landing-eyebrow"><span className="eyebrow-pulse" /> AI qualification, made auditable</span>
            <h1 className="landing-title">
              Not just a score.
              <span> The evidence behind it.</span>
            </h1>
            <p className="landing-lead">
              Meet a bounded AI agent that investigates inbound B2B leads with real tools, then
              lets deterministic code make the call. Every result comes with a trace you can inspect.
            </p>
            <div className="landing-actions">
              <Link className="button button-primary button-large" href="/qualify">
                Explore the live demo <span aria-hidden="true">↗</span>
              </Link>
              <Link className="landing-text-link" href="/dashboard">
                Browse qualification runs <span aria-hidden="true">→</span>
              </Link>
            </div>
            <p className="landing-notice" role="note">
              Demo only · Use synthetic information. Every submission is public.
            </p>
          </div>

          <div className="landing-preview" aria-label="Illustration of an auditable lead qualification report">
            <div className="preview-window-bar">
              <span className="preview-window-dots"><i /><i /><i /></span>
              <span>qualification.run</span>
              <span className="preview-live"><i /> SAMPLE RUN</span>
            </div>
            <div className="preview-content">
              <div className="preview-report-head">
                <div>
                  <span className="preview-kicker">ILLUSTRATIVE ASSESSMENT</span>
                  <strong>Acme Robotics</strong>
                  <span className="preview-email">maya@acmerobotics.example · synthetic</span>
                </div>
                <div className="preview-score">
                  <strong>75</strong><span>/ 100</span>
                  <b>HOT LEAD</b>
                </div>
              </div>
              <div className="preview-score-track"><span className="preview-score-75" /></div>
              <div className="preview-steps">
                <div className="preview-step is-done">
                  <span className="preview-check">✓</span>
                  <div><strong>CRM lookup</strong><small>No duplicate found</small></div>
                  <code>check_crm_database</code>
                </div>
                <div className="preview-step is-done">
                  <span className="preview-check">✓</span>
                  <div><strong>Domain verified</strong><small>MX records confirmed</small></div>
                  <code>verify_email_and_domain</code>
                </div>
                <div className="preview-step is-done">
                  <span className="preview-check">✓</span>
                  <div><strong>Company enriched</strong><small>Homepage evidence captured</small></div>
                  <code>enrich_company_website</code>
                </div>
                <div className="preview-step is-final">
                  <span className="preview-check">✓</span>
                  <div><strong>Score recomputed</strong><small>Deterministic · Python harness</small></div>
                  <code>calculate_icp_score</code>
                </div>
              </div>
              <div className="preview-foot"><span>SYNTHETIC SAMPLE</span><span>4 evidence tools · trace view</span></div>
            </div>
            <span className="preview-glow" aria-hidden="true" />
          </div>
        </div>

        <dl className="landing-stats">
          <div>
            <dt>≤6</dt>
            <dd>bounded agent turns</dd>
          </div>
          <div>
            <dt>5</dt>
            <dd>typed tools, four for evidence</dd>
          </div>
          <div>
            <dt>100</dt>
            <dd>points, computed in Python</dd>
          </div>
          <div>
            <dt>3</dt>
            <dd>outcome tiers</dd>
          </div>
        </dl>
      </section>

      <section className="landing-section" aria-labelledby="workflow-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow" id="workflow">01 / Workflow</span>
          <h2 id="workflow-heading">From submission to scored report</h2>
          <p className="muted">
            Each run follows the same path. The request is synchronous, so expect the response to
            take roughly 12 to 50 seconds.
          </p>
        </div>
        <ol className="landing-pipeline">
          {PIPELINE.map((step, index) => (
            <li className="landing-step" key={step.title}>
              <span className="landing-step-number">{String(index + 1).padStart(2, "0")}</span>
              <h3 className="landing-step-title">{step.title}</h3>
              <p>{step.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="landing-section" aria-labelledby="harness-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow">02 / Harness</span>
          <h2 id="harness-heading">The model classifies. The harness decides.</h2>
          <p className="muted">
            The agent runs on the OpenAI Agents SDK. The harness wraps it: it validates every tool
            result, recomputes the score and assembles the report. Nothing from the model is saved
            unchecked.
          </p>
        </div>
        <div className="landing-split">
          <article className="card landing-panel">
            <h3 className="landing-panel-title">The model may</h3>
            <ul className="landing-list">
              <li>Read the job title and classify seniority.</li>
              <li>Classify company fit from retrieved homepage metadata.</li>
              <li>Classify buying intent from the inquiry message.</li>
              <li>Paraphrase the homepage title and description into one sentence.</li>
            </ul>
          </article>
          <article className="card landing-panel">
            <h3 className="landing-panel-title">The harness does</h3>
            <ul className="landing-list">
              <li>Requires the mandatory tool calls before accepting any assessment.</li>
              <li>Recomputes the ICP score and tier, then checks them again before saving.</li>
              <li>Caps duplicates and unverified domains at 10 points.</li>
              <li>Drops any summary that uses words not found in the source metadata.</li>
              <li>Saves the run as needs_review when the output is invalid, not as a guess.</li>
            </ul>
          </article>
        </div>
      </section>

      <section className="landing-section" aria-labelledby="tools-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow">03 / Tools</span>
          <h2 id="tools-heading">Five tools, each with a typed result</h2>
        </div>
        <ul className="landing-tools">
          {TOOLS.map((tool) => (
            <li className="card landing-tool" key={tool.name}>
              <div className="landing-tool-header">
                <code className="step-tool">{tool.name}</code>
                <span className="landing-tool-kind">{tool.kind}</span>
              </div>
              <p>{tool.detail}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="landing-section" aria-labelledby="scoring-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow" id="scoring">04 / Scoring</span>
          <h2 id="scoring-heading">A rubric you can audit by hand</h2>
          <p className="muted">
            Points add up to a maximum of 100. Duplicate leads and unverified domains skip the
            rubric entirely and are capped at 10 points.
          </p>
        </div>
        <div className="landing-split">
          <article className="card landing-panel">
            <h3 className="landing-panel-title">Points</h3>
            <table className="landing-table">
              <tbody>
                {SCORE_RUBRIC.map((row) => (
                  <tr key={row.label}>
                    <td>
                      {row.group ? <span className="landing-group">{row.group}</span> : null}
                      {row.label}
                    </td>
                    <td className="landing-points">{row.points}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
          <article className="card landing-panel">
            <h3 className="landing-panel-title">Tiers</h3>
            <ul className="landing-tiers">
              {TIERS.map((tier) => (
                <li key={tier.label}>
                  <span className={`tier-badge ${tier.className}`}>{tier.label}</span>
                  <span className="landing-tier-range">{tier.range}</span>
                  <p className="muted">{tier.note}</p>
                </li>
              ))}
            </ul>
            <h3 className="landing-panel-title landing-subtitle">Sample outcomes</h3>
            <p className="muted landing-sample-note">
              From the recorded offline evaluation run. Each case uses scripted evidence.
            </p>
            <ul className="landing-samples">
              {SAMPLE_OUTCOMES.map((sample) => (
                <li key={sample.input}>
                  <span>{sample.input}</span>
                  <span className="landing-sample-result">
                    <span className={`tier-badge ${TIERS.find((t) => t.label === sample.tier)?.className ?? ""}`}>
                      {sample.tier}
                    </span>
                    <strong>{sample.score}</strong>
                  </span>
                </li>
              ))}
            </ul>
          </article>
        </div>
      </section>

      <section className="landing-section" aria-labelledby="trust-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow">05 / Trust and safety</span>
          <h2 id="trust-heading">Designed around what the model can get wrong</h2>
        </div>
        <ul className="landing-trust">
          {TRUST_POINTS.map((point) => (
            <li className="card landing-trust-item" key={point}>
              {point}
            </li>
          ))}
        </ul>
      </section>

      <section className="landing-section" aria-labelledby="stack-heading">
        <div className="landing-section-header">
          <span className="landing-eyebrow" id="stack">06 / Stack</span>
          <h2 id="stack-heading">How it is built</h2>
        </div>
        <dl className="card landing-stack">
          {STACK.map((row) => (
            <div key={row.group}>
              <dt>{row.group}</dt>
              <dd>{row.items}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="landing-cta">
        <h2>Ready to see it run?</h2>
        <p className="muted">Submit a synthetic lead, then watch the trace on the dashboard.</p>
        <div className="landing-actions">
          <Link className="button button-primary button-large" href="/qualify">
            Qualify a lead
          </Link>
        </div>
      </section>
    </div>
  );
}
