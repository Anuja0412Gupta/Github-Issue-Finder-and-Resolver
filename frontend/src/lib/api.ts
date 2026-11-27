/**
 * API client — calls the Render backend.
 */

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface RunSummary {
  run_id: string;
  status: string;
  repo_url: string;
  issue_number: number;
  created_at: string;
  updated_at: string;
}

export interface RunDetail extends RunSummary {
  pinned_commit?: string;
  detected_language?: string;
  support_level?: string;
  patch?: string;
  regression_test?: string;
  verifier_feedback?: string;
  stop_reason?: string;
  runtime_seconds?: number;
  estimated_cost_usd?: number;
  agent_events?: AgentEvent[];
}

export interface AgentEvent {
  agent: string;
  event_type: string;
  message: string;
  timestamp: string;
}

export interface CreateRunRequest {
  repo_url: string;
  issue_number: number;
  branch?: string;
  setup_hints?: string;
}

export async function createRun(req: CreateRunRequest): Promise<RunSummary> {
  const res = await fetch(`${API_URL}/api/v1/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Failed to create run");
  }
  return res.json();
}

export async function listRuns(): Promise<RunSummary[]> {
  const res = await fetch(`${API_URL}/api/v1/runs`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to fetch runs");
  return res.json();
}

export async function getRun(runId: string): Promise<RunDetail> {
  const res = await fetch(`${API_URL}/api/v1/runs/${runId}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to fetch run");
  return res.json();
}

export async function cancelRun(runId: string): Promise<void> {
  await fetch(`${API_URL}/api/v1/runs/${runId}`, { method: "DELETE" });
}
