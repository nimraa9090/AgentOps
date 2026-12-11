const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export interface MonitoringOverview {
  totalExecutions: number;
  successfulExecutions: number;
  failedExecutions: number;
  runningExecutions: number;
  pendingExecutions: number;
  successRate: number;
  avgLatencyMs: number | null;
  totalTokens: number;
  estimatedTotalCostUsd: number | null;
  costAvailable: boolean;
}

export interface ExecutionMetricItem {
  executionId: string;
  workflowId: string;
  status: string;
  startedAt: string | null;
  completedAt: string | null;
  durationMs: number | null;
  totalSteps: number;
  completedSteps: number;
  failedSteps: number;
  retryCount: number;
  error: string | null;
  totalTokens: number;
  estimatedCostUsd: number | null;
}

export interface ExecutionMetricsResponse {
  items: ExecutionMetricItem[];
  total: number;
  skip: number;
  limit: number;
}

export interface LatencyTrendPoint {
  executionId: string;
  workflowId: string;
  status: string;
  durationMs: number;
  timestamp: string;
}

export interface LatencyStats {
  avgLatencyMs: number | null;
  minLatencyMs: number | null;
  maxLatencyMs: number | null;
  sampleCount: number;
  recentTrends: LatencyTrendPoint[];
}

export interface FailureStats {
  totalFailedExecutions: number;
  totalFailedSteps: number;
  totalRetries: number;
  retryExhaustedCount: number;
  categories: { category: string; count: number }[];
  recentFailures: ExecutionMetricItem[];
  trends: { date: string; failedCount: number }[];
}

export interface ExecutionLogItem {
  id: string;
  executionId: string;
  workflowId: string;
  stepId: string | null;
  level: "INFO" | "WARNING" | "ERROR";
  event: string;
  message: string;
  errorDetails: string | null;
  errorCategory: string | null;
  timestamp: string;
}

export interface PaginatedLogsResponse {
  items: ExecutionLogItem[];
  total: number;
  skip: number;
  limit: number;
}

export interface ModelUsageBreakdown {
  provider: string;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  estimatedCostUsd: number | null;
  callCount: number;
}

export interface TokenUsageStats {
  totalPromptTokens: number;
  totalCompletionTokens: number;
  totalTokens: number;
  estimatedTotalCostUsd: number | null;
  costAvailable: boolean;
  breakdown: ModelUsageBreakdown[];
}

async function fetchJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { cache: "no-store" });
  if (!res.ok) {
    throw new Error(`Monitoring API error (${res.status}): ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const monitoringApi = {
  getOverview: () => fetchJson<MonitoringOverview>("/monitoring/overview"),
  getExecutions: (limit = 15) =>
    fetchJson<ExecutionMetricsResponse>(`/monitoring/executions?limit=${limit}`),
  getLatency: (limit = 20) =>
    fetchJson<LatencyStats>(`/monitoring/latency?limit=${limit}`),
  getFailures: () => fetchJson<FailureStats>("/monitoring/failures"),
  getLogs: (params?: { level?: string; executionId?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.level) qs.set("level", params.level);
    if (params?.executionId) qs.set("executionId", params.executionId);
    qs.set("limit", String(params?.limit ?? 30));
    return fetchJson<PaginatedLogsResponse>(`/monitoring/logs?${qs.toString()}`);
  },
  getUsage: () => fetchJson<TokenUsageStats>("/monitoring/usage"),
};
