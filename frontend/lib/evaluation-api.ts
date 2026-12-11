const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export type ScoringMethod = "exact_match" | "semantic" | "task_completion" | "hybrid";

export interface TestCase {
  id: string;
  input: unknown;
  expected_output?: unknown;
  criteria?: string | null;
  tags: string[];
}

export interface TestCaseCreate {
  id?: string;
  input: unknown;
  expected_output?: unknown;
  criteria?: string | null;
  tags?: string[];
}

export interface EvaluationDataset {
  id: string;
  name: string;
  description?: string | null;
  test_cases: TestCase[];
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface JudgeFeedback {
  score: number | null;
  reasoning: string;
  feedback: string;
  model?: string | null;
  available: boolean;
  error?: string | null;
}

export interface CaseScoreBreakdown {
  exact_match: number | null;
  semantic_score: number | null;
  task_completion: number | null;
  overall_score: number | null;
}

export interface EvaluationCaseResult {
  id: string;
  evaluation_id: string;
  case_id: string;
  input: unknown;
  expected_output?: unknown;
  actual_output?: unknown;
  criteria?: string | null;
  status: "pending" | "passed" | "failed" | "error";
  passed: boolean;
  execution_id?: string | null;
  scores: CaseScoreBreakdown;
  judge_feedback?: JudgeFeedback | null;
  error?: string | null;
  duration_ms?: number | null;
  created_at: string;
}

export interface EvaluationRun {
  id: string;
  name?: string | null;
  dataset_id: string;
  dataset_name?: string | null;
  workflow_id?: string | null;
  agent_id?: string | null;
  scoring_method: ScoringMethod;
  pass_threshold: number;
  use_llm_judge: boolean;
  status: "pending" | "running" | "completed" | "partial" | "failed";
  total_cases: number;
  completed_cases: number;
  passed_cases: number;
  failed_cases: number;
  error_cases: number;
  overall_score: number | null;
  pass_rate: number | null;
  started_at?: string | null;
  completed_at?: string | null;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluationMetrics {
  total_runs: number;
  completed_runs: number;
  average_score: number | null;
  average_pass_rate: number | null;
  total_cases_evaluated: number;
  total_passed: number;
  total_failed: number;
  total_errors: number;
  recent_runs: EvaluationRun[];
}

export interface AgentOption {
  id: string;
  name: string;
}

export interface WorkflowOption {
  id: string;
  name: string;
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export async function listDatasets(): Promise<EvaluationDataset[]> {
  const res = await fetch(`${API_BASE}/evaluations/datasets`, { cache: "no-store" });
  return handleJson<EvaluationDataset[]>(res);
}

export async function createDataset(payload: {
  name: string;
  description?: string;
  test_cases: TestCaseCreate[];
  tags?: string[];
}): Promise<EvaluationDataset> {
  const res = await fetch(`${API_BASE}/evaluations/datasets`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<EvaluationDataset>(res);
}

export async function updateDataset(
  datasetId: string,
  payload: {
    name?: string;
    description?: string;
    test_cases?: TestCaseCreate[];
    tags?: string[];
  }
): Promise<EvaluationDataset> {
  const res = await fetch(`${API_BASE}/evaluations/datasets/${datasetId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<EvaluationDataset>(res);
}

export async function deleteDataset(datasetId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/evaluations/datasets/${datasetId}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Delete failed (${res.status})`);
  }
}

export async function startEvaluation(payload: {
  dataset_id: string;
  workflow_id?: string;
  agent_id?: string;
  scoring_method?: ScoringMethod;
  pass_threshold?: number;
  use_llm_judge?: boolean;
  name?: string;
}): Promise<EvaluationRun> {
  const res = await fetch(`${API_BASE}/evaluations/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<EvaluationRun>(res);
}

export async function listEvaluations(): Promise<EvaluationRun[]> {
  const res = await fetch(`${API_BASE}/evaluations`, { cache: "no-store" });
  return handleJson<EvaluationRun[]>(res);
}

export async function getEvaluationResults(
  evaluationId: string
): Promise<EvaluationCaseResult[]> {
  const res = await fetch(`${API_BASE}/evaluations/${evaluationId}/results`, {
    cache: "no-store",
  });
  return handleJson<EvaluationCaseResult[]>(res);
}

export async function getEvaluationMetrics(): Promise<EvaluationMetrics> {
  const res = await fetch(`${API_BASE}/evaluations/metrics`, { cache: "no-store" });
  return handleJson<EvaluationMetrics>(res);
}

export async function listWorkflowOptions(): Promise<WorkflowOption[]> {
  const res = await fetch(`${API_BASE}/workflows`, { cache: "no-store" });
  if (!res.ok) return [];
  const data = await res.json();
  return Array.isArray(data) ? data : [];
}

export async function listAgentOptions(): Promise<AgentOption[]> {
  const res = await fetch(`${API_BASE}/agents`, { cache: "no-store" });
  if (!res.ok) return [];
  const data = await res.json();
  return Array.isArray(data) ? data : [];
}
