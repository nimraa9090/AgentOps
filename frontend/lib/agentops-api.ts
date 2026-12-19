const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export type AgentStatus = "active" | "idle" | "computing" | "degraded";

export interface AgentRecord {
  id: string;
  name: string;
  role: string;
  provider?: string | null;
  model: string;
  status: AgentStatus;
  codenamedDepth?: string | null;
  currentTask: string;
  operationalDepthMeters: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface AgentCreatePayload {
  name: string;
  role: string;
  provider?: string | null;
  model: string;
  status?: AgentStatus;
  currentTask?: string;
  operationalDepthMeters?: number;
}

export interface AgentUpdatePayload {
  name?: string;
  role?: string;
  provider?: string | null;
  model?: string;
  status?: AgentStatus;
  currentTask?: string;
  operationalDepthMeters?: number;
}

export interface LLMProviderInfo {
  id: string;
  name: string;
  configured: boolean;
  defaultModel: string;
}

export type WorkflowStatus = "draft" | "active" | "paused" | "completed" | "failed";

export interface WorkflowStepPayload {
  stepId: string;
  name: string;
  description?: string | null;
  agentId?: string | null;
  actionType?: string;
  config?: Record<string, unknown>;
  order: number;
}

export interface WorkflowRecord {
  id: string;
  name: string;
  description?: string | null;
  status: WorkflowStatus;
  steps: WorkflowStepPayload[];
  tags: string[];
  createdAt?: string;
  updatedAt?: string;
}

export interface WorkflowCreatePayload {
  name: string;
  description?: string | null;
  status?: WorkflowStatus;
  steps: WorkflowStepPayload[];
  tags?: string[];
}

export interface WorkflowUpdatePayload {
  name?: string;
  description?: string | null;
  status?: WorkflowStatus;
  steps?: WorkflowStepPayload[];
  tags?: string[];
}

export interface ExecutionStepResult {
  stepId: string;
  name: string;
  status: string;
  agentId?: string | null;
  input?: unknown;
  output?: unknown;
  error?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  durationMs?: number | null;
  retryCount?: number;
}

export interface ExecutionRecord {
  id: string;
  workflowId: string;
  status: string;
  parameters?: Record<string, unknown>;
  stepResults?: ExecutionStepResult[];
  output?: unknown;
  error?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  durationMs?: number | null;
  createdAt?: string;
  updatedAt?: string;
}

export interface HealthResponse {
  status: string;
  service?: string;
  version?: string;
  environment?: string;
}

export interface DatabaseHealthResponse {
  status: string;
  database?: string;
  message?: string;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `API Error ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message =
          typeof data.detail === "string"
            ? data.detail
            : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(message);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json();
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/health`);
  return handleResponse<HealthResponse>(res);
}

export async function fetchDatabaseHealth(): Promise<DatabaseHealthResponse> {
  const res = await fetch(`${API_BASE}/health/database`);
  return handleResponse<DatabaseHealthResponse>(res);
}

// Agents
export async function listAgents(limit = 100): Promise<AgentRecord[]> {
  const res = await fetch(`${API_BASE}/agents?limit=${limit}`);
  return handleResponse<AgentRecord[]>(res);
}

export async function createAgent(payload: AgentCreatePayload): Promise<AgentRecord> {
  const res = await fetch(`${API_BASE}/agents`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AgentRecord>(res);
}

export async function updateAgent(
  id: string,
  payload: AgentUpdatePayload
): Promise<AgentRecord> {
  const res = await fetch(`${API_BASE}/agents/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AgentRecord>(res);
}

export async function deleteAgent(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/agents/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  return handleResponse<void>(res);
}

// Workflows
export async function listWorkflows(limit = 100): Promise<WorkflowRecord[]> {
  const res = await fetch(`${API_BASE}/workflows?limit=${limit}`);
  return handleResponse<WorkflowRecord[]>(res);
}

export async function createWorkflow(
  payload: WorkflowCreatePayload
): Promise<WorkflowRecord> {
  const res = await fetch(`${API_BASE}/workflows`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<WorkflowRecord>(res);
}

export async function updateWorkflow(
  id: string,
  payload: WorkflowUpdatePayload
): Promise<WorkflowRecord> {
  const res = await fetch(`${API_BASE}/workflows/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<WorkflowRecord>(res);
}

export async function deleteWorkflow(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/workflows/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  return handleResponse<void>(res);
}

// Executions
export async function listExecutions(limit = 50): Promise<ExecutionRecord[]> {
  const res = await fetch(`${API_BASE}/executions?limit=${limit}`);
  return handleResponse<ExecutionRecord[]>(res);
}

export async function runWorkflowExecution(
  workflowId: string,
  parameters: Record<string, unknown> = {}
): Promise<ExecutionRecord> {
  const res = await fetch(`${API_BASE}/executions/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workflowId, parameters }),
  });
  return handleResponse<ExecutionRecord>(res);
}

export async function deleteExecution(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/executions/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  return handleResponse<void>(res);
}

// LLM Providers & Model Discovery
export async function fetchLLMProviders(): Promise<{
  providers: LLMProviderInfo[];
  defaultProvider: string;
}> {
  const res = await fetch(`${API_BASE}/agents/providers`);
  return handleResponse<{ providers: LLMProviderInfo[]; defaultProvider: string }>(res);
}

export async function fetchLLMModels(
  provider: string
): Promise<{ provider: string; models: string[] }> {
  const res = await fetch(
    `${API_BASE}/agents/models?provider=${encodeURIComponent(provider)}`
  );
  return handleResponse<{ provider: string; models: string[] }>(res);
}
