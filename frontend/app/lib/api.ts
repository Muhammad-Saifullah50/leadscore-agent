export type LeadInput = {
  full_name: string;
  email: string;
  company_name: string;
  job_title: string;
  message: string;
};

export type ProcessingStatus = "completed" | "needs_review" | "failed";
export type Tier = "Hot" | "Warm" | "Disqualified";

export type TraceEntry = {
  occurred_at: string;
  step: string;
  tool_name: string | null;
  status: "started" | "completed" | "failed" | "skipped";
  message: string;
};

export type QualificationReport = {
  run_id: string;
  created_at: string;
  lead: LeadInput;
  processing_status: ProcessingStatus;
  extracted_domain: string | null;
  is_duplicate: boolean | null;
  domain_verified: boolean | null;
  seniority: "executive" | "director" | "manager" | "ic_or_student" | null;
  company_fit: "strong" | "moderate" | "poor" | null;
  buying_intent: "high" | "medium" | "low" | null;
  company_summary: string | null;
  icp_score: number | null;
  tier: Tier | null;
  reasoning: string;
  recommended_action: string;
  error_code: string | null;
  error_message: string | null;
  trace: TraceEntry[];
};

export type LeadListResponse = {
  items: QualificationReport[];
  total: number;
  limit: number;
  offset: number;
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "The qualification API could not be reached. Check the backend URL and that CORS allows this frontend origin.",
      0,
    );
  }

  if (!response.ok) {
    let message = `The request could not be completed (HTTP ${response.status}).`;
    try {
      const body = (await response.json()) as {
        error?: { message?: string };
        detail?: Array<{
          loc?: Array<string | number>;
          msg?: string;
        }>;
      };
      if (body.error?.message) {
        message = body.error.message;
      } else if (response.status === 422 && Array.isArray(body.detail)) {
        const issues = body.detail
          .map((issue) => {
            const field = issue.loc?.slice(1).join(".");
            return field && issue.msg ? `${field}: ${issue.msg}` : issue.msg;
          })
          .filter((issue): issue is string => Boolean(issue));
        if (issues.length > 0) {
          message = `Please check the form: ${issues.join("; ")}`;
        }
      }
    } catch {
      // Keep the HTTP status in the fallback when the response is not JSON.
    }

    if (response.status === 429) {
      message = "The daily demo submission limit has been reached. Please try again tomorrow.";
    } else if (response.status === 503) {
      message = "The backend is not ready yet. Please retry shortly.";
    }
    throw new ApiError(message, response.status);
  }

  return (await response.json()) as T;
}

export function submitLead(lead: LeadInput): Promise<QualificationReport> {
  return requestJson<QualificationReport>("/api/v1/qualify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(lead),
  });
}

export function getLeads(params: {
  limit: number;
  offset: number;
  tier?: string;
  status?: string;
}): Promise<LeadListResponse> {
  const query = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  });
  if (params.tier) query.set("tier", params.tier);
  if (params.status) query.set("status", params.status);
  return requestJson<LeadListResponse>(`/api/v1/leads?${query.toString()}`);
}

export function getLead(runId: string): Promise<QualificationReport> {
  return requestJson<QualificationReport>(
    `/api/v1/leads/${encodeURIComponent(runId)}`,
  );
}
