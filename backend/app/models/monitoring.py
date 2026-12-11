"""
Monitoring & Observability domain models for AgentOps — Abyssal Intelligence.

Defines Pydantic schemas for:
- Structured execution logs (ExecutionLogCreate, ExecutionLogInDB, ExecutionLogResponse)
- Token usage & cost tracking (TokenUsageRecord)
- Monitoring API responses (overview, execution metrics, step metrics, latency, failures, LLM usage)
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from app.models.common import now_utc
from app.models.execution import ExecutionStatus


class LogLevel(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class ErrorCategory(str, Enum):
    RETRYABLE = "retryable"
    NON_RETRYABLE = "non_retryable"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    VALIDATION = "validation"
    INTERNAL = "internal"
    UNKNOWN = "unknown"


class ExecutionLogCreate(BaseModel):
    execution_id: str = Field(..., alias="executionId", min_length=1)
    workflow_id: str = Field(..., alias="workflowId", min_length=1)
    step_id: Optional[str] = Field(default=None, alias="stepId")
    level: LogLevel = Field(default=LogLevel.INFO)
    event: str = Field(..., min_length=1, max_length=200)
    message: str = Field(..., min_length=1, max_length=2000)
    error_details: Optional[str] = Field(default=None, alias="errorDetails")
    error_category: Optional[ErrorCategory] = Field(default=None, alias="errorCategory")
    metadata: Optional[Dict[str, Any]] = Field(default=None)
    timestamp: datetime = Field(default_factory=now_utc)

    model_config = ConfigDict(populate_by_name=True)


class ExecutionLogInDB(ExecutionLogCreate):
    id: Optional[str] = Field(default=None, alias="_id")


class ExecutionLogResponse(BaseModel):
    id: str
    execution_id: str = Field(..., alias="executionId")
    workflow_id: str = Field(..., alias="workflowId")
    step_id: Optional[str] = Field(default=None, alias="stepId")
    level: LogLevel
    event: str
    message: str
    error_details: Optional[str] = Field(default=None, alias="errorDetails")
    error_category: Optional[ErrorCategory] = Field(default=None, alias="errorCategory")
    metadata: Optional[Dict[str, Any]] = Field(default=None)
    timestamp: datetime

    model_config = ConfigDict(populate_by_name=True)


class TokenUsageRecord(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    execution_id: str = Field(..., alias="executionId")
    workflow_id: str = Field(..., alias="workflowId")
    step_id: Optional[str] = Field(default=None, alias="stepId")
    provider: str
    model: str
    prompt_tokens: int = Field(default=0, alias="promptTokens", ge=0)
    completion_tokens: int = Field(default=0, alias="completionTokens", ge=0)
    total_tokens: int = Field(default=0, alias="totalTokens", ge=0)
    estimated_cost_usd: Optional[float] = Field(default=None, alias="estimatedCostUsd")
    is_estimated: bool = Field(default=True, alias="isEstimated")
    timestamp: datetime = Field(default_factory=now_utc)

    model_config = ConfigDict(populate_by_name=True)


class MonitoringOverviewResponse(BaseModel):
    total_executions: int = Field(default=0, alias="totalExecutions")
    successful_executions: int = Field(default=0, alias="successfulExecutions")
    failed_executions: int = Field(default=0, alias="failedExecutions")
    running_executions: int = Field(default=0, alias="runningExecutions")
    pending_executions: int = Field(default=0, alias="pendingExecutions")
    success_rate: float = Field(default=0.0, alias="successRate")
    avg_latency_ms: Optional[float] = Field(default=None, alias="avgLatencyMs")
    total_tokens: int = Field(default=0, alias="totalTokens")
    estimated_total_cost_usd: Optional[float] = Field(default=None, alias="estimatedTotalCostUsd")
    cost_available: bool = Field(default=False, alias="costAvailable")

    model_config = ConfigDict(populate_by_name=True)


class StepMetricItem(BaseModel):
    step_id: str = Field(..., alias="stepId")
    name: str
    agent_id: Optional[str] = Field(default=None, alias="agentId")
    order: int
    status: ExecutionStatus
    started_at: Optional[datetime] = Field(default=None, alias="startedAt")
    completed_at: Optional[datetime] = Field(default=None, alias="completedAt")
    duration_ms: Optional[float] = Field(default=None, alias="durationMs")
    retry_count: int = Field(default=0, alias="retryCount")
    error: Optional[str] = Field(default=None)
    prompt_tokens: Optional[int] = Field(default=None, alias="promptTokens")
    completion_tokens: Optional[int] = Field(default=None, alias="completionTokens")
    total_tokens: Optional[int] = Field(default=None, alias="totalTokens")
    estimated_cost_usd: Optional[float] = Field(default=None, alias="estimatedCostUsd")
    model: Optional[str] = Field(default=None)
    provider: Optional[str] = Field(default=None)

    model_config = ConfigDict(populate_by_name=True)


class ExecutionMetricItem(BaseModel):
    execution_id: str = Field(..., alias="executionId")
    workflow_id: str = Field(..., alias="workflowId")
    status: ExecutionStatus
    started_at: Optional[datetime] = Field(default=None, alias="startedAt")
    completed_at: Optional[datetime] = Field(default=None, alias="completedAt")
    duration_ms: Optional[float] = Field(default=None, alias="durationMs")
    total_steps: int = Field(default=0, alias="totalSteps")
    completed_steps: int = Field(default=0, alias="completedSteps")
    failed_steps: int = Field(default=0, alias="failedSteps")
    retry_count: int = Field(default=0, alias="retryCount")
    error: Optional[str] = Field(default=None)
    total_tokens: int = Field(default=0, alias="totalTokens")
    estimated_cost_usd: Optional[float] = Field(default=None, alias="estimatedCostUsd")

    model_config = ConfigDict(populate_by_name=True)


class ExecutionMetricsResponse(BaseModel):
    items: List[ExecutionMetricItem]
    total: int
    skip: int
    limit: int


class ExecutionDetailMetricsResponse(BaseModel):
    execution: ExecutionMetricItem
    steps: List[StepMetricItem]
    logs: List[ExecutionLogResponse]


class LatencyTrendPoint(BaseModel):
    execution_id: str = Field(..., alias="executionId")
    workflow_id: str = Field(..., alias="workflowId")
    status: ExecutionStatus
    duration_ms: float = Field(..., alias="durationMs")
    timestamp: datetime

    model_config = ConfigDict(populate_by_name=True)


class LatencyStatsResponse(BaseModel):
    avg_latency_ms: Optional[float] = Field(default=None, alias="avgLatencyMs")
    min_latency_ms: Optional[float] = Field(default=None, alias="minLatencyMs")
    max_latency_ms: Optional[float] = Field(default=None, alias="maxLatencyMs")
    sample_count: int = Field(default=0, alias="sampleCount")
    recent_trends: List[LatencyTrendPoint] = Field(default_factory=list, alias="recentTrends")

    model_config = ConfigDict(populate_by_name=True)


class ErrorCategoryCount(BaseModel):
    category: str
    count: int


class FailureTrendPoint(BaseModel):
    date: str
    failed_count: int = Field(..., alias="failedCount")

    model_config = ConfigDict(populate_by_name=True)


class FailureStatsResponse(BaseModel):
    total_failed_executions: int = Field(default=0, alias="totalFailedExecutions")
    total_failed_steps: int = Field(default=0, alias="totalFailedSteps")
    total_retries: int = Field(default=0, alias="totalRetries")
    retry_exhausted_count: int = Field(default=0, alias="retryExhaustedCount")
    categories: List[ErrorCategoryCount] = Field(default_factory=list)
    recent_failures: List[ExecutionMetricItem] = Field(default_factory=list, alias="recentFailures")
    trends: List[FailureTrendPoint] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class ModelUsageBreakdown(BaseModel):
    provider: str
    model: str
    prompt_tokens: int = Field(default=0, alias="promptTokens")
    completion_tokens: int = Field(default=0, alias="completionTokens")
    total_tokens: int = Field(default=0, alias="totalTokens")
    estimated_cost_usd: Optional[float] = Field(default=None, alias="estimatedCostUsd")
    call_count: int = Field(default=0, alias="callCount")

    model_config = ConfigDict(populate_by_name=True)


class TokenUsageStatsResponse(BaseModel):
    total_prompt_tokens: int = Field(default=0, alias="totalPromptTokens")
    total_completion_tokens: int = Field(default=0, alias="totalCompletionTokens")
    total_tokens: int = Field(default=0, alias="totalTokens")
    estimated_total_cost_usd: Optional[float] = Field(default=None, alias="estimatedTotalCostUsd")
    cost_available: bool = Field(default=False, alias="costAvailable")
    breakdown: List[ModelUsageBreakdown] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class PaginatedLogsResponse(BaseModel):
    items: List[ExecutionLogResponse]
    total: int
    skip: int
    limit: int
