"""
Monitoring & Observability routes for AgentOps — Abyssal Intelligence.
Provides endpoints under /api/v1/monitoring.
"""

import logging
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import get_database
from app.models.monitoring import (
    ExecutionDetailMetricsResponse,
    ExecutionMetricsResponse,
    FailureStatsResponse,
    LatencyStatsResponse,
    LogLevel,
    MonitoringOverviewResponse,
    PaginatedLogsResponse,
    StepMetricItem,
    TokenUsageStatsResponse,
)
from app.repositories.monitoring_repository import MonitoringRepository
from app.services.monitoring_service import MonitoringService

logger = logging.getLogger("agentops.routes.monitoring")

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


def get_monitoring_service() -> MonitoringService:
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service unavailable. Ensure MongoDB Atlas is connected.",
        )
    return MonitoringService(repo=MonitoringRepository(db=db))


@router.get("/overview", response_model=MonitoringOverviewResponse)
def get_monitoring_overview(
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringOverviewResponse:
    return service.get_overview(
        workflow_id=workflow_id, start_date=start_date, end_date=end_date
    )


@router.get("/executions", response_model=ExecutionMetricsResponse)
def get_execution_metrics(
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=200),
    service: MonitoringService = Depends(get_monitoring_service),
) -> ExecutionMetricsResponse:
    return service.get_execution_metrics(
        workflow_id=workflow_id,
        status=status_filter,
        start_date=start_date,
        end_date=end_date,
        skip=skip,
        limit=limit,
    )


@router.get("/executions/{execution_id}", response_model=ExecutionDetailMetricsResponse)
def get_execution_detail_metrics(
    execution_id: str,
    service: MonitoringService = Depends(get_monitoring_service),
) -> ExecutionDetailMetricsResponse:
    detail = service.get_execution_detail(execution_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution '{execution_id}' not found.",
        )
    return detail


@router.get("/executions/{execution_id}/steps", response_model=List[StepMetricItem])
def get_execution_step_metrics(
    execution_id: str,
    service: MonitoringService = Depends(get_monitoring_service),
) -> List[StepMetricItem]:
    detail = service.get_execution_detail(execution_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution '{execution_id}' not found.",
        )
    return detail.steps


@router.get("/logs", response_model=PaginatedLogsResponse)
def get_execution_logs(
    execution_id: Optional[str] = Query(default=None, alias="executionId"),
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    level: Optional[LogLevel] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    service: MonitoringService = Depends(get_monitoring_service),
) -> PaginatedLogsResponse:
    return service.get_logs(
        execution_id=execution_id,
        workflow_id=workflow_id,
        level=level,
        start_date=start_date,
        end_date=end_date,
        skip=skip,
        limit=limit,
    )


@router.get("/failures", response_model=FailureStatsResponse)
def get_failure_stats(
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    service: MonitoringService = Depends(get_monitoring_service),
) -> FailureStatsResponse:
    return service.get_failure_stats(
        workflow_id=workflow_id, start_date=start_date, end_date=end_date
    )


@router.get("/latency", response_model=LatencyStatsResponse)
def get_latency_stats(
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    limit: int = Query(default=30, ge=1, le=200),
    service: MonitoringService = Depends(get_monitoring_service),
) -> LatencyStatsResponse:
    return service.get_latency_stats(
        workflow_id=workflow_id, start_date=start_date, end_date=end_date, limit=limit
    )


@router.get("/usage", response_model=TokenUsageStatsResponse)
def get_token_usage_stats(
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    start_date: Optional[datetime] = Query(default=None, alias="startDate"),
    end_date: Optional[datetime] = Query(default=None, alias="endDate"),
    service: MonitoringService = Depends(get_monitoring_service),
) -> TokenUsageStatsResponse:
    return service.get_token_usage_stats(
        workflow_id=workflow_id, start_date=start_date, end_date=end_date
    )
