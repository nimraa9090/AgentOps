"""
Evaluation routes for AgentOps — Abyssal Intelligence (Phase 5).
Provides endpoints under /api/v1/evaluations.
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import get_database
from app.models.evaluation import (
    DatasetCreate,
    DatasetResponse,
    DatasetUpdate,
    EvaluationCaseResult,
    EvaluationMetricsResponse,
    EvaluationRunCreate,
    EvaluationRunResponse,
)
from app.repositories.agent_repository import AgentRepository
from app.repositories.evaluation_repository import (
    EvaluationRepository,
    InvalidEvaluationIdError,
)
from app.repositories.execution_repository import ExecutionRepository
from app.repositories.monitoring_repository import MonitoringRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.services.evaluation_engine import (
    DatasetNotFoundError,
    EvaluationEngine,
    EvaluationEngineError,
)
from app.services.execution_engine import ExecutionEngine
from app.services.llm_provider import LLMProviderError, get_llm_provider
from app.services.monitoring_service import MonitoringService

logger = logging.getLogger("agentops.routes.evaluations")

router = APIRouter(prefix="/evaluations", tags=["Evaluations"])


def get_eval_repo() -> EvaluationRepository:
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service unavailable. Ensure MongoDB Atlas is connected.",
        )
    return EvaluationRepository(db=db)


def get_eval_engine(repo: EvaluationRepository = Depends(get_eval_repo)) -> EvaluationEngine:
    db = repo.db
    workflow_repo = WorkflowRepository(db=db)
    execution_repo = ExecutionRepository(db=db)
    agent_repo = AgentRepository(db=db)
    monitoring_service = MonitoringService(repo=MonitoringRepository(db=db))
    try:
        llm_provider = get_llm_provider()
    except LLMProviderError as exc:
        logger.warning("LLM provider unavailable for evaluation engine: %s", str(exc))
        llm_provider = None
    execution_engine = ExecutionEngine(
        workflow_repo=workflow_repo,
        execution_repo=execution_repo,
        agent_repo=agent_repo,
        llm_provider=llm_provider,
        monitoring_service=monitoring_service,
    )
    return EvaluationEngine(
        eval_repo=repo,
        execution_engine=execution_engine,
        agent_repo=agent_repo,
    )


# ------------------------------------------------------------------
# Dataset CRUD
# ------------------------------------------------------------------
@router.post("/datasets", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
def create_dataset(
    payload: DatasetCreate,
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> DatasetResponse:
    return repo.create_dataset(payload)


@router.get("/datasets", response_model=List[DatasetResponse])
def list_datasets(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> List[DatasetResponse]:
    return repo.list_datasets(skip=skip, limit=limit)


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: str,
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> DatasetResponse:
    try:
        ds = repo.get_dataset(dataset_id)
    except InvalidEvaluationIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if ds is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    return ds


@router.put("/datasets/{dataset_id}", response_model=DatasetResponse)
def update_dataset(
    dataset_id: str,
    payload: DatasetUpdate,
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> DatasetResponse:
    try:
        ds = repo.update_dataset(dataset_id, payload)
    except InvalidEvaluationIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if ds is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    return ds


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    dataset_id: str,
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> None:
    try:
        deleted = repo.delete_dataset(dataset_id)
    except InvalidEvaluationIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")


# ------------------------------------------------------------------
# Evaluation Runs, Results, and Metrics
# ------------------------------------------------------------------
@router.post("/run", response_model=EvaluationRunResponse, status_code=status.HTTP_201_CREATED)
def start_evaluation(
    payload: EvaluationRunCreate,
    engine: EvaluationEngine = Depends(get_eval_engine),
) -> EvaluationRunResponse:
    try:
        return engine.run_evaluation(payload)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EvaluationEngineError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/metrics", response_model=EvaluationMetricsResponse)
def get_evaluation_metrics(
    dataset_id: Optional[str] = Query(default=None, alias="datasetId"),
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    agent_id: Optional[str] = Query(default=None, alias="agentId"),
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> EvaluationMetricsResponse:
    return repo.get_aggregate_metrics(
        dataset_id=dataset_id,
        workflow_id=workflow_id,
        agent_id=agent_id,
    )


@router.get("", response_model=List[EvaluationRunResponse])
def list_evaluations(
    dataset_id: Optional[str] = Query(default=None, alias="datasetId"),
    workflow_id: Optional[str] = Query(default=None, alias="workflowId"),
    agent_id: Optional[str] = Query(default=None, alias="agentId"),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> List[EvaluationRunResponse]:
    return repo.list_runs(
        dataset_id=dataset_id,
        workflow_id=workflow_id,
        agent_id=agent_id,
        status=status_filter,
        skip=skip,
        limit=limit,
    )


@router.get("/{evaluation_id}", response_model=EvaluationRunResponse)
def get_evaluation(
    evaluation_id: str,
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> EvaluationRunResponse:
    try:
        run = repo.get_run(evaluation_id)
    except InvalidEvaluationIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found.")
    return run


@router.get("/{evaluation_id}/results", response_model=List[EvaluationCaseResult])
def get_evaluation_results(
    evaluation_id: str,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    repo: EvaluationRepository = Depends(get_eval_repo),
) -> List[EvaluationCaseResult]:
    try:
        run = repo.get_run(evaluation_id)
    except InvalidEvaluationIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found.")
    return repo.list_case_results(evaluation_id=evaluation_id, skip=skip, limit=limit)
