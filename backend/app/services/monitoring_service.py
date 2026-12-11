"""
Monitoring & Observability service for AgentOps — Abyssal Intelligence.

Provides:
- Centralized, configurable LLM pricing table (returns None if unavailable)
- Secret-safe structured logging
- Execution, step, latency, failure, and token usage metrics aggregation
"""

import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.models.execution import ExecutionStatus
from app.models.monitoring import (
    ErrorCategory,
    ErrorCategoryCount,
    ExecutionDetailMetricsResponse,
    ExecutionLogCreate,
    ExecutionLogResponse,
    ExecutionMetricItem,
    ExecutionMetricsResponse,
    FailureStatsResponse,
    FailureTrendPoint,
    LatencyStatsResponse,
    LatencyTrendPoint,
    LogLevel,
    ModelUsageBreakdown,
    MonitoringOverviewResponse,
    PaginatedLogsResponse,
    StepMetricItem,
    TokenUsageRecord,
    TokenUsageStatsResponse,
)
from app.repositories.monitoring_repository import MonitoringRepository
from app.services.langgraph_orchestrator import RetryableStepError
from app.services.llm_provider import LLMRateLimitError, LLMTimeoutError

logger = logging.getLogger("agentops.services.monitoring")

# Centralized configurable pricing (USD per 1,000,000 tokens).
# Only models with known, configured pricing are included; unknown models return None.
MODEL_PRICING_PER_1M_TOKENS: Dict[str, Dict[str, Tuple[float, float]]] = {
    "openai": {
        "gpt-4o": (2.50, 10.00),
        "gpt-4o-mini": (0.15, 0.60),
        "gpt-4-turbo": (10.00, 30.00),
        "gpt-3.5-turbo": (0.50, 1.50),
    }
}

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{10,}|Bearer\s+[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)


def sanitize_text(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return _SECRET_PATTERN.sub("[REDACTED]", text)


def estimate_cost_usd(
    provider: Optional[str],
    model: Optional[str],
    prompt_tokens: int,
    completion_tokens: int,
) -> Optional[float]:
    """
    Calculates estimated API cost in USD from configured pricing.
    Returns None if pricing for the provider/model is not configured.
    """
    if not provider or not model:
        return None
    provider_prices = MODEL_PRICING_PER_1M_TOKENS.get(provider.lower())
    if not provider_prices:
        return None
    model_key = model.lower()
    pricing = provider_prices.get(model_key)
    if pricing is None:
        return None
    input_rate, output_rate = pricing
    cost = (prompt_tokens / 1_000_000.0) * input_rate + (
        completion_tokens / 1_000_000.0
    ) * output_rate
    return round(cost, 8)


def classify_error(exc: BaseException) -> ErrorCategory:
    if isinstance(exc, LLMRateLimitError):
        return ErrorCategory.RATE_LIMIT
    if isinstance(exc, LLMTimeoutError):
        return ErrorCategory.TIMEOUT
    if isinstance(exc, RetryableStepError):
        return ErrorCategory.RETRYABLE
    if isinstance(exc, ValueError):
        return ErrorCategory.VALIDATION
    return ErrorCategory.NON_RETRYABLE


def _compute_duration_ms(
    started_at: Optional[datetime], completed_at: Optional[datetime]
) -> Optional[float]:
    if started_at and completed_at:
        delta = (completed_at - started_at).total_seconds() * 1000.0
        return round(max(0.0, delta), 2)
    return None


class MonitoringService:
    """
    Coordinates structured logging, token usage persistence, and observability queries.
    """

    def __init__(self, repo: MonitoringRepository):
        self.repo = repo

    def record_log(
        self,
        execution_id: str,
        workflow_id: str,
        event: str,
        message: str,
        level: LogLevel = LogLevel.INFO,
        step_id: Optional[str] = None,
        error_details: Optional[str] = None,
        error_category: Optional[ErrorCategory] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[ExecutionLogResponse]:
        try:
            log_in = ExecutionLogCreate(
                execution_id=execution_id,
                workflow_id=workflow_id,
                step_id=step_id,
                level=level,
                event=event,
                message=sanitize_text(message) or "",
                error_details=sanitize_text(error_details),
                error_category=error_category,
                metadata=metadata,
            )
            return self.repo.insert_log(log_in)
        except Exception as exc:
            logger.warning("Failed to persist execution log: %s", str(exc))
            return None

    def record_token_usage(
        self,
        execution_id: str,
        workflow_id: str,
        step_id: Optional[str],
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
    ) -> Optional[TokenUsageRecord]:
        try:
            cost = estimate_cost_usd(provider, model, prompt_tokens, completion_tokens)
            record = TokenUsageRecord(
                execution_id=execution_id,
                workflow_id=workflow_id,
                step_id=step_id,
                provider=provider,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                estimated_cost_usd=cost,
                is_estimated=True,
            )
            return self.repo.insert_token_usage(record)
        except Exception as exc:
            logger.warning("Failed to persist token usage: %s", str(exc))
            return None

    def _doc_to_execution_metric(
        self, doc: Dict[str, Any], usage_map: Optional[Dict[str, Tuple[int, Optional[float]]]] = None
    ) -> ExecutionMetricItem:
        exec_id = str(doc.get("_id") or doc.get("id") or "")
        steps = doc.get("steps") or []
        completed_steps = sum(1 for s in steps if s.get("status") == ExecutionStatus.COMPLETED.value)
        failed_steps = sum(1 for s in steps if s.get("status") == ExecutionStatus.FAILED.value)
        retry_count = sum(int(s.get("retryCount") or s.get("retry_count") or 0) for s in steps)
        started_at = doc.get("startedAt") or doc.get("started_at")
        completed_at = doc.get("completedAt") or doc.get("completed_at")
        duration_ms = _compute_duration_ms(started_at, completed_at)

        total_tokens = 0
        estimated_cost: Optional[float] = None
        if usage_map and exec_id in usage_map:
            total_tokens, estimated_cost = usage_map[exec_id]

        return ExecutionMetricItem(
            execution_id=exec_id,
            workflow_id=str(doc.get("workflowId") or doc.get("workflow_id") or ""),
            status=ExecutionStatus(doc.get("status", ExecutionStatus.PENDING.value)),
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            total_steps=len(steps),
            completed_steps=completed_steps,
            failed_steps=failed_steps,
            retry_count=retry_count,
            error=doc.get("error"),
            total_tokens=total_tokens,
            estimated_cost_usd=estimated_cost,
        )

    def get_overview(
        self,
        workflow_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> MonitoringOverviewResponse:
        docs, total = self.repo.query_executions(
            workflow_id=workflow_id,
            start_date=start_date,
            end_date=end_date,
            skip=0,
            limit=200,
        )
        successful = sum(1 for d in docs if d.get("status") == ExecutionStatus.COMPLETED.value)
        failed = sum(1 for d in docs if d.get("status") == ExecutionStatus.FAILED.value)
        running = sum(1 for d in docs if d.get("status") == ExecutionStatus.RUNNING.value)
        pending = sum(1 for d in docs if d.get("status") == ExecutionStatus.PENDING.value)

        finished = successful + failed
        success_rate = round((successful / finished) * 100.0, 2) if finished > 0 else 0.0

        durations = [
            d_ms
            for d in docs
            if (d_ms := _compute_duration_ms(d.get("startedAt"), d.get("completedAt"))) is not None
        ]
        avg_latency = round(sum(durations) / len(durations), 2) if durations else None

        usage_agg = self.repo.aggregate_token_usage(
            workflow_id=workflow_id, start_date=start_date, end_date=end_date
        )
        total_tokens = sum(int(u.get("totalTokens", 0)) for u in usage_agg)
        has_cost = any(int(u.get("hasCostCount", 0)) > 0 for u in usage_agg)
        total_cost = (
            round(sum(float(u.get("estimatedCostUsd", 0.0)) for u in usage_agg), 6)
            if has_cost
            else None
        )

        return MonitoringOverviewResponse(
            total_executions=total,
            successful_executions=successful,
            failed_executions=failed,
            running_executions=running,
            pending_executions=pending,
            success_rate=success_rate,
            avg_latency_ms=avg_latency,
            total_tokens=total_tokens,
            estimated_total_cost_usd=total_cost,
            cost_available=has_cost,
        )

    def get_execution_metrics(
        self,
        workflow_id: Optional[str] = None,
        status: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 25,
    ) -> ExecutionMetricsResponse:
        docs, total = self.repo.query_executions(
            workflow_id=workflow_id,
            status=status,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        items = [self._doc_to_execution_metric(d) for d in docs]
        return ExecutionMetricsResponse(items=items, total=total, skip=skip, limit=limit)

    def get_execution_detail(self, execution_id: str) -> Optional[ExecutionDetailMetricsResponse]:
        doc = self.repo.get_execution_by_id(execution_id)
        if doc is None:
            return None

        usage_records = self.repo.get_token_usage_by_execution(execution_id)
        usage_by_step: Dict[str, TokenUsageRecord] = {
            u.step_id: u for u in usage_records if u.step_id
        }
        total_tokens = sum(u.total_tokens for u in usage_records)
        costs = [u.estimated_cost_usd for u in usage_records if u.estimated_cost_usd is not None]
        total_cost = round(sum(costs), 6) if costs else None

        exec_metric = self._doc_to_execution_metric(
            doc, usage_map={str(doc.get("_id")): (total_tokens, total_cost)}
        )

        steps: List[StepMetricItem] = []
        for s in doc.get("steps") or []:
            step_id = s.get("stepId") or s.get("step_id") or ""
            u = usage_by_step.get(step_id)
            s_start = s.get("startedAt") or s.get("started_at")
            s_end = s.get("completedAt") or s.get("completed_at")
            steps.append(
                StepMetricItem(
                    step_id=step_id,
                    name=s.get("name", ""),
                    agent_id=s.get("agentId") or s.get("agent_id"),
                    order=int(s.get("order", 0)),
                    status=ExecutionStatus(s.get("status", ExecutionStatus.PENDING.value)),
                    started_at=s_start,
                    completed_at=s_end,
                    duration_ms=_compute_duration_ms(s_start, s_end),
                    retry_count=int(s.get("retryCount") or s.get("retry_count") or 0),
                    error=s.get("error"),
                    prompt_tokens=u.prompt_tokens if u else None,
                    completion_tokens=u.completion_tokens if u else None,
                    total_tokens=u.total_tokens if u else None,
                    estimated_cost_usd=u.estimated_cost_usd if u else None,
                    model=u.model if u else None,
                    provider=u.provider if u else None,
                )
            )

        logs, _ = self.repo.query_logs(execution_id=execution_id, skip=0, limit=100)
        return ExecutionDetailMetricsResponse(execution=exec_metric, steps=steps, logs=logs)

    def get_logs(
        self,
        execution_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        level: Optional[LogLevel] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> PaginatedLogsResponse:
        items, total = self.repo.query_logs(
            execution_id=execution_id,
            workflow_id=workflow_id,
            level=level,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        return PaginatedLogsResponse(items=items, total=total, skip=skip, limit=limit)

    def get_latency_stats(
        self,
        workflow_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 30,
    ) -> LatencyStatsResponse:
        docs, _ = self.repo.query_executions(
            workflow_id=workflow_id,
            start_date=start_date,
            end_date=end_date,
            skip=0,
            limit=limit,
        )
        trends: List[LatencyTrendPoint] = []
        for d in docs:
            dur = _compute_duration_ms(d.get("startedAt"), d.get("completedAt"))
            if dur is not None:
                ts = d.get("completedAt") or d.get("startedAt") or d.get("created_at")
                trends.append(
                    LatencyTrendPoint(
                        execution_id=str(d.get("_id")),
                        workflow_id=str(d.get("workflowId") or ""),
                        status=ExecutionStatus(d.get("status", ExecutionStatus.COMPLETED.value)),
                        duration_ms=dur,
                        timestamp=ts,
                    )
                )
        durations = [t.duration_ms for t in trends]
        return LatencyStatsResponse(
            avg_latency_ms=round(sum(durations) / len(durations), 2) if durations else None,
            min_latency_ms=round(min(durations), 2) if durations else None,
            max_latency_ms=round(max(durations), 2) if durations else None,
            sample_count=len(durations),
            recent_trends=list(reversed(trends)),
        )

    def get_failure_stats(
        self,
        workflow_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> FailureStatsResponse:
        docs, total_failed = self.repo.query_executions(
            workflow_id=workflow_id,
            status=ExecutionStatus.FAILED.value,
            start_date=start_date,
            end_date=end_date,
            skip=0,
            limit=50,
        )
        recent_failures = [self._doc_to_execution_metric(d) for d in docs[:10]]
        total_failed_steps = sum(m.failed_steps for m in recent_failures)

        logs, _ = self.repo.query_logs(
            workflow_id=workflow_id,
            level=LogLevel.ERROR,
            start_date=start_date,
            end_date=end_date,
            skip=0,
            limit=200,
        )
        cat_counts: Dict[str, int] = {}
        retry_exhausted = 0
        for log in logs:
            cat = log.error_category.value if log.error_category else ErrorCategory.UNKNOWN.value
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
            if "exhausted" in log.event.lower() or "retry" in log.event.lower():
                retry_exhausted += 1

        trend_map: Dict[str, int] = {}
        for m in recent_failures:
            ts = m.completed_at or m.started_at
            if ts:
                day = ts.strftime("%Y-%m-%d")
                trend_map[day] = trend_map.get(day, 0) + 1

        return FailureStatsResponse(
            total_failed_executions=total_failed,
            total_failed_steps=total_failed_steps,
            total_retries=sum(m.retry_count for m in recent_failures),
            retry_exhausted_count=retry_exhausted,
            categories=[ErrorCategoryCount(category=k, count=v) for k, v in cat_counts.items()],
            recent_failures=recent_failures,
            trends=[
                FailureTrendPoint(date=k, failed_count=v)
                for k, v in sorted(trend_map.items())
            ],
        )

    def get_token_usage_stats(
        self,
        workflow_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> TokenUsageStatsResponse:
        agg = self.repo.aggregate_token_usage(
            workflow_id=workflow_id, start_date=start_date, end_date=end_date
        )
        breakdown: List[ModelUsageBreakdown] = []
        total_prompt = 0
        total_completion = 0
        total_tokens = 0
        has_any_cost = False
        total_cost = 0.0

        for row in agg:
            ident = row.get("_id") or {}
            p_tok = int(row.get("promptTokens", 0))
            c_tok = int(row.get("completionTokens", 0))
            t_tok = int(row.get("totalTokens", 0))
            has_cost = int(row.get("hasCostCount", 0)) > 0
            cost = round(float(row.get("estimatedCostUsd", 0.0)), 6) if has_cost else None

            total_prompt += p_tok
            total_completion += c_tok
            total_tokens += t_tok
            if cost is not None:
                has_any_cost = True
                total_cost += cost

            breakdown.append(
                ModelUsageBreakdown(
                    provider=str(ident.get("provider", "unknown")),
                    model=str(ident.get("model", "unknown")),
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=t_tok,
                    estimated_cost_usd=cost,
                    call_count=int(row.get("callCount", 0)),
                )
            )

        return TokenUsageStatsResponse(
            total_prompt_tokens=total_prompt,
            total_completion_tokens=total_completion,
            total_tokens=total_tokens,
            estimated_total_cost_usd=round(total_cost, 6) if has_any_cost else None,
            cost_available=has_any_cost,
            breakdown=breakdown,
        )
