"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

import { ApiError, LeadInput, submitLead } from "./lib/api";

const EMPTY_LEAD: LeadInput = {
  full_name: "",
  email: "",
  company_name: "",
  job_title: "",
  message: "",
};

const SAMPLE_LEADS: Array<{ label: string; lead: LeadInput }> = [
  {
    label: "Known CRM account",
    lead: {
      full_name: "Taylor Sample",
      email: "taylor@northstar.example",
      company_name: "Northstar Systems",
      job_title: "VP of Engineering",
      message:
        "We are evaluating developer infrastructure for a growing engineering team and would like to discuss options.",
    },
  },
  {
    label: "Student inquiry",
    lead: {
      full_name: "Jordan Demo",
      email: "jordan@university.example",
      company_name: "Example University",
      job_title: "Student Researcher",
      message: "I am researching developer tools for a class project.",
    },
  },
  {
    label: "Verified corporate domain (synthetic)",
    lead: {
      full_name: "Alex Demo",
      email: "alex.demo@microsoft.com",
      company_name: "Microsoft (synthetic test only)",
      job_title: "Vice President of Engineering",
      message:
        "Synthetic evaluation scenario only; no real employee or company request is represented. A hypothetical engineering organization has approved budget, plans to select a developer platform this month, and requests pricing and implementation details.",
    },
  },
  {
    label: "Director, high intent (Datadog)",
    lead: {
      full_name: "Jordan Reyes",
      email: "jordan.reyes.eng@datadoghq.com",
      company_name: "Datadog",
      job_title: "Director of Engineering",
      message:
        "Our engineering team has approved budget and plans to select an observability platform this quarter. Please send pricing and implementation details.",
    },
  },
];

export default function LeadForm() {
  const router = useRouter();
  const [lead, setLead] = useState<LeadInput>(EMPTY_LEAD);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");

  function updateField(field: keyof LeadInput, value: string) {
    setLead((current) => ({ ...current, [field]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setIsSubmitting(true);
    try {
      const report = await submitLead(lead);
      router.push(`/dashboard?run_id=${encodeURIComponent(report.run_id)}`);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="card form-card" aria-labelledby="form-heading">
      <div className="card-header">
        <div>
          <h2 id="form-heading">Lead details</h2>
          <p className="muted">Fields marked with * are required.</p>
        </div>
        <div className="sample-loader">
          <span className="sample-label">Load sample</span>
          {SAMPLE_LEADS.map((sample) => (
            <button
              className="button button-ghost button-small"
              key={sample.label}
              onClick={() => {
                setLead(sample.lead);
                setError("");
              }}
              type="button"
            >
              {sample.label}
            </button>
          ))}
        </div>
      </div>

      <form className="lead-form" onSubmit={handleSubmit}>
        <div className="form-grid">
          <label className="field">
            <span>Full name *</span>
            <input
              autoComplete="off"
              maxLength={120}
              minLength={2}
              name="full_name"
              onChange={(event) => updateField("full_name", event.target.value)}
              required
              value={lead.full_name}
            />
          </label>
          <label className="field">
            <span>Work email *</span>
            <input
              autoComplete="off"
              name="email"
              onChange={(event) => updateField("email", event.target.value)}
              required
              type="email"
              value={lead.email}
            />
          </label>
          <label className="field">
            <span>Company *</span>
            <input
              maxLength={200}
              name="company_name"
              onChange={(event) => updateField("company_name", event.target.value)}
              required
              value={lead.company_name}
            />
          </label>
          <label className="field">
            <span>Job title *</span>
            <input
              maxLength={120}
              minLength={2}
              name="job_title"
              onChange={(event) => updateField("job_title", event.target.value)}
              required
              value={lead.job_title}
            />
          </label>
        </div>

        <label className="field">
          <span>
            Message <span className="field-optional">(optional)</span>
          </span>
          <textarea
            maxLength={2000}
            name="message"
            onChange={(event) => updateField("message", event.target.value)}
            rows={4}
            value={lead.message}
          />
        </label>

        {error ? (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        ) : null}

        <div className="form-actions">
          <p className="muted">Up to 10 submissions per IP address each UTC day.</p>
          <button className="button button-primary" disabled={isSubmitting} type="submit">
            {isSubmitting ? "Qualifying…" : "Qualify lead"}
          </button>
        </div>
      </form>
    </section>
  );
}
