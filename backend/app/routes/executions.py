"""
Execution management routes for AgentOps — Abyssal Intelligence.
Provides CRUD API endpoints under /api/v1/executions.
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.database import get_database
from app.models.execution import (
    ExecutionCreate,
    ExecutionResponse,
    ExecutionStatus,
    ExecutionUpdate,
)
from app.repositories.agent_repository import AgentRepository
from app.repositories.execution_repository import (
    ExecutionRepository,
    ExecutionRepositoryError,
    InvalidExecutionIdError,
)
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.monitoring_repository import MonitoringRepository
from app.services.monitoring_service import MonitoringService
from app.services.execution_engine import (
    ExecutionEngine,
    ExecutionEngineError,
    InvalidWorkflowError,
    WorkflowNotFoundError,
)
from app.services.llm_provider import get_llm_provider

logger = logging.getLogger("agentops.routes.executions")

router = APIRouter(prefix="/executions", tags=["Executions"])


def get_execution_repository() -> ExecutionRepository:
    """
    FastAPI dependency injecting an initialized ExecutionRepository instance.
    Raises HTTP 503 if the database is disconnected or unconfigured.
    """
    db = get_database()
    if db is None:
        logger.error("Failed to inject ExecutionRepository: MongoDB is not connected.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service unavailable. Ensure MongoDB Atlas is connected.",
        )
    return ExecutionRepository(db=db)


def get_execution_engine() -> ExecutionEngine:
    """
    FastAPI dependency injecting an initialized ExecutionEngine instance.
    Raises HTTP 503 if the database is disconnected or unconfigured.
    """
    db = get_database()
    if db is None:
        logger.error("Failed to inject ExecutionEngine: MongoDB is not connected.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service unavailable. Ensure MongoDB Atlas is connected.",
        )
    return ExecutionEngine(
        workflow_repo=WorkflowRepository(db=db),
        execution_repo=ExecutionRepository(db=db),
        agent_repo=AgentRepository(db=db),
        llm_provider=get_llm_provider(),
        monitoring_service=MonitoringService(MonitoringRepository(db=db)),
    )


@router.post(
    "/run",
    response_model=ExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run Workflow Execution",
    description="Validates a workflow, creates an execution record, and runs all steps deterministically.",
)
def run_workflow_execution(
    execution_in: ExecutionCreate,
    engine: ExecutionEngine = Depends(get_execution_engine),
) -> ExecutionResponse:
    """
    Executes a workflow by ID using the ExecutionEngine.

    - Returns 201 Created with the final ExecutionResponse (completed or failed).
    - Returns 404 Not Found if the target workflow does not exist.
    - Returns 422 Unprocessable Entity if the workflow is invalid or has no steps.
    - Returns 500 Internal Server Error on unexpected database failures.
    """
    try:
        return engine.run_workflow(
            workflow_id=execution_in.workflow_id,
            parameters=execution_in.parameters,
        )
    except WorkflowNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidWorkflowError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ExecutionEngineError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post(
    "",
    response_model=ExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Execution",
    description="Creates a new workflow execution record initialized in PENDING state.",
)
def create_execution(
    execution_in: ExecutionCreate,
    repo: ExecutionRepository = Depends(get_execution_repository),
) -> ExecutionResponse:
    """
    Creates a new execution in MongoDB.

    - Returns 201 Created with the serialized ExecutionResponse.
    - Returns 422 Unprocessable Entity for invalid request payloads.
    - Returns 500 Internal Server Error on database failures.
    """
    try:
        created_execution = repo.create_execution(execution_in)
        logger.info(
            "Successfully created execution '%s' for workflow '%s'",
            created_execution.id,
            created_execution.workflow_id,
        )
        return created_execution
    except ExecutionRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create execution: {str(exc)}",
        ) from exc


@router.get(
    "",
    response_model=List[ExecutionResponse],
    status_code=status.HTTP_200_OK,
    summary="List Executions",
    description="Retrieves a paginated list of executions with optional status and workflowId filtering. Sets X-Total-Count header.",
)
def list_executions(
    response: Response,
    skip: int = Query(default=0, ge=0, description="Offset: number of records to skip"),
    limit: int = Query(default=50, ge=1, le=100, description="Page size: maximum records to return"),
    status: Optional[ExecutionStatus] = Query(default=None, description="Filter by execution status"),
    workflow_id: Optional[str] = Query(
        default=None,
        alias="workflowId",
        description="Filter by associated workflow ID",
    ),
    repo: ExecutionRepository = Depends(get_execution_repository),
) -> List[ExecutionResponse]:
    """
    Fetches paginated executions from MongoDB with optional status and workflowId filtering.

    - Returns 200 OK with list of ExecutionResponse items.
    - Populates 'X-Total-Count' header with total matching records.
    """
    try:
        executions, total_count = repo.get_all_executions(
            skip=skip,
            limit=limit,
            status=status,
            workflow_id=workflow_id,
        )
        response.headers["X-Total-Count"] = str(total_count)
        return executions
    except ExecutionRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch executions: {str(exc)}",
        ) from exc


@router.get(
    "/{execution_id}",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Execution by ID",
    description="Retrieves a single execution by its unique identifier or ObjectId.",
)
def get_execution(
    execution_id: str,
    repo: ExecutionRepository = Depends(get_execution_repository),
) -> ExecutionResponse:
    """
    Retrieves an execution by ID.

    - Returns 200 OK with ExecutionResponse.
    - Returns 404 Not Found if no execution matches the supplied ID or ID is malformed.
    """
    try:
        execution = repo.get_execution_by_id(execution_id)
        if not execution:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution with ID '{execution_id}' was not found.",
            )
        return execution
    except InvalidExecutionIdError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution with ID '{execution_id}' was not found.",
        )
    except HTTPException:
        raise
    except ExecutionRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving execution: {str(exc)}",
        ) from exc


@router.patch(
    "/{execution_id}",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Execution",
    description="Applies partial updates to an existing execution.",
)
def update_execution(
    execution_id: str,
    execution_update: ExecutionUpdate,
    repo: ExecutionRepository = Depends(get_execution_repository),
) -> ExecutionResponse:
    """
    Updates an execution with partial fields.

    - Returns 200 OK with updated ExecutionResponse.
    - Returns 404 Not Found if the execution does not exist or ID is malformed.
    """
    try:
        updated = repo.update_execution(execution_id, execution_update)
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution with ID '{execution_id}' was not found.",
            )
        logger.info("Updated execution '%s'", execution_id)
        return updated
    except InvalidExecutionIdError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution with ID '{execution_id}' was not found.",
        )
    except HTTPException:
        raise
    except ExecutionRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error updating execution: {str(exc)}",
        ) from exc


@router.delete(
    "/{execution_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Execution",
    description="Deletes an execution from MongoDB.",
)
def delete_execution(
    execution_id: str,
    repo: ExecutionRepository = Depends(get_execution_repository),
) -> Response:
    """
    Deletes an execution by ID.

    - Returns 204 No Content on successful deletion.
    - Returns 404 Not Found if the execution does not exist or ID is malformed.
    """
    try:
        deleted = repo.delete_execution(execution_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Execution with ID '{execution_id}' was not found.",
            )
        logger.info("Deleted execution with id: %s", execution_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except InvalidExecutionIdError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution with ID '{execution_id}' was not found.",
        )
    except HTTPException:
        raise
    except ExecutionRepositoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting execution: {str(exc)}",
        ) from exc
