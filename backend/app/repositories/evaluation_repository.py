"""
MongoDB repository for AgentOps Evaluation Datasets, Runs, and Case Results (Phase 5).
"""

import logging
import uuid
from typing import Any, Dict, List, Optional
from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.models.common import now_utc
from app.models.evaluation import (
    DatasetCreate,
    DatasetResponse,
    DatasetUpdate,
    EvaluationCaseResult,
    EvaluationMetricsResponse,
    EvaluationRunResponse,
    EvaluationStatus,
    TestCase,
)

logger = logging.getLogger("agentops.repositories.evaluation")


class EvaluationRepositoryError(Exception):
    """Base exception for evaluation repository errors."""
    pass


class InvalidEvaluationIdError(EvaluationRepositoryError):
    """Raised when an evaluation or dataset ID is invalid."""
    pass


def _to_object_id_or_str(raw_id: str) -> Any:
    if not raw_id or not isinstance(raw_id, str):
        raise InvalidEvaluationIdError("Identifier must be a non-empty string.")
    try:
        return ObjectId(raw_id)
    except InvalidId:
        return raw_id


def init_evaluation_indexes(db: Database) -> Dict[str, List[str]]:
    """Create MongoDB indexes for evaluation collections."""
    datasets_col = db["evaluation_datasets"]
    runs_col = db["evaluation_runs"]
    results_col = db["evaluation_results"]

    ds_indexes = [
        datasets_col.create_index([("name", ASCENDING)]),
        datasets_col.create_index([("created_at", DESCENDING)]),
    ]
    run_indexes = [
        runs_col.create_index([("dataset_id", ASCENDING), ("created_at", DESCENDING)]),
        runs_col.create_index([("workflow_id", ASCENDING), ("created_at", DESCENDING)]),
        runs_col.create_index([("agent_id", ASCENDING), ("created_at", DESCENDING)]),
        runs_col.create_index([("status", ASCENDING), ("created_at", DESCENDING)]),
    ]
    res_indexes = [
        results_col.create_index([("evaluation_id", ASCENDING), ("created_at", ASCENDING)]),
        results_col.create_index([("case_id", ASCENDING)]),
    ]
    return {
        "evaluation_datasets": ds_indexes,
        "evaluation_runs": run_indexes,
        "evaluation_results": res_indexes,
    }


class EvaluationRepository:
    """Repository for evaluation_datasets, evaluation_runs, and evaluation_results."""

    def __init__(self, db: Database):
        self.db = db
        self.datasets = db["evaluation_datasets"]
        self.runs = db["evaluation_runs"]
        self.results = db["evaluation_results"]

    # ------------------------------------------------------------------
    # Datasets CRUD
    # ------------------------------------------------------------------
    def create_dataset(self, payload: DatasetCreate) -> DatasetResponse:
        now = now_utc()
        cases = [
            TestCase(
                id=tc.id or f"tc-{uuid.uuid4().hex[:10]}",
                input=tc.input,
                expected_output=tc.expected_output,
                criteria=tc.criteria,
                tags=tc.tags,
            ).model_dump()
            for tc in payload.test_cases
        ]
        doc = {
            "name": payload.name,
            "description": payload.description,
            "test_cases": cases,
            "tags": payload.tags,
            "created_at": now,
            "updated_at": now,
        }
        try:
            res = self.datasets.insert_one(doc)
            doc["_id"] = res.inserted_id
            return DatasetResponse.model_validate(doc)
        except PyMongoError as exc:
            logger.error("Failed to create dataset: %s", exc)
            raise EvaluationRepositoryError(f"Database error creating dataset: {exc}") from exc

    def list_datasets(self, skip: int = 0, limit: int = 50) -> List[DatasetResponse]:
        try:
            cursor = self.datasets.find().sort("created_at", DESCENDING).skip(skip).limit(limit)
            return [DatasetResponse.model_validate(doc) for doc in cursor]
        except PyMongoError as exc:
            logger.error("Failed to list datasets: %s", exc)
            raise EvaluationRepositoryError(f"Database error listing datasets: {exc}") from exc

    def get_dataset(self, dataset_id: str) -> Optional[DatasetResponse]:
        oid = _to_object_id_or_str(dataset_id)
        try:
            doc = self.datasets.find_one({"_id": oid})
            if doc is None and isinstance(oid, ObjectId):
                doc = self.datasets.find_one({"_id": dataset_id})
            return DatasetResponse.model_validate(doc) if doc else None
        except PyMongoError as exc:
            logger.error("Failed to get dataset %s: %s", dataset_id, exc)
            raise EvaluationRepositoryError(f"Database error fetching dataset: {exc}") from exc

    def update_dataset(self, dataset_id: str, payload: DatasetUpdate) -> Optional[DatasetResponse]:
        oid = _to_object_id_or_str(dataset_id)
        updates: Dict[str, Any] = {}
        if payload.name is not None:
            updates["name"] = payload.name
        if payload.description is not None:
            updates["description"] = payload.description
        if payload.tags is not None:
            updates["tags"] = payload.tags
        if payload.test_cases is not None:
            updates["test_cases"] = [
                TestCase(
                    id=tc.id or f"tc-{uuid.uuid4().hex[:10]}",
                    input=tc.input,
                    expected_output=tc.expected_output,
                    criteria=tc.criteria,
                    tags=tc.tags,
                ).model_dump()
                for tc in payload.test_cases
            ]
        if not updates:
            return self.get_dataset(dataset_id)

        updates["updated_at"] = now_utc()
        try:
            doc = self.datasets.find_one_and_update(
                {"_id": oid},
                {"$set": updates},
                return_document=True,
            )
            return DatasetResponse.model_validate(doc) if doc else None
        except PyMongoError as exc:
            logger.error("Failed to update dataset %s: %s", dataset_id, exc)
            raise EvaluationRepositoryError(f"Database error updating dataset: {exc}") from exc

    def delete_dataset(self, dataset_id: str) -> bool:
        oid = _to_object_id_or_str(dataset_id)
        try:
            res = self.datasets.delete_one({"_id": oid})
            return res.deleted_count > 0
        except PyMongoError as exc:
            logger.error("Failed to delete dataset %s: %s", dataset_id, exc)
            raise EvaluationRepositoryError(f"Database error deleting dataset: {exc}") from exc

    # ------------------------------------------------------------------
    # Evaluation Runs & Case Results
    # ------------------------------------------------------------------
    def create_run(self, run_doc: Dict[str, Any]) -> EvaluationRunResponse:
        try:
            res = self.runs.insert_one(run_doc)
            run_doc["_id"] = res.inserted_id
            return EvaluationRunResponse.model_validate(run_doc)
        except PyMongoError as exc:
            logger.error("Failed to create evaluation run: %s", exc)
            raise EvaluationRepositoryError(f"Database error creating evaluation run: {exc}") from exc

    def update_run(self, evaluation_id: str, updates: Dict[str, Any]) -> Optional[EvaluationRunResponse]:
        oid = _to_object_id_or_str(evaluation_id)
        updates["updated_at"] = now_utc()
        try:
            doc = self.runs.find_one_and_update(
                {"_id": oid},
                {"$set": updates},
                return_document=True,
            )
            return EvaluationRunResponse.model_validate(doc) if doc else None
        except PyMongoError as exc:
            logger.error("Failed to update evaluation run %s: %s", evaluation_id, exc)
            raise EvaluationRepositoryError(f"Database error updating evaluation run: {exc}") from exc

    def get_run(self, evaluation_id: str) -> Optional[EvaluationRunResponse]:
        oid = _to_object_id_or_str(evaluation_id)
        try:
            doc = self.runs.find_one({"_id": oid})
            return EvaluationRunResponse.model_validate(doc) if doc else None
        except PyMongoError as exc:
            logger.error("Failed to get evaluation run %s: %s", evaluation_id, exc)
            raise EvaluationRepositoryError(f"Database error fetching evaluation run: {exc}") from exc

    def list_runs(
        self,
        dataset_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        status: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[EvaluationRunResponse]:
        query: Dict[str, Any] = {}
        if dataset_id:
            query["dataset_id"] = dataset_id
        if workflow_id:
            query["workflow_id"] = workflow_id
        if agent_id:
            query["agent_id"] = agent_id
        if status:
            query["status"] = status
        try:
            cursor = self.runs.find(query).sort("created_at", DESCENDING).skip(skip).limit(limit)
            return [EvaluationRunResponse.model_validate(doc) for doc in cursor]
        except PyMongoError as exc:
            logger.error("Failed to list evaluation runs: %s", exc)
            raise EvaluationRepositoryError(f"Database error listing evaluation runs: {exc}") from exc

    def create_case_result(self, result: EvaluationCaseResult) -> EvaluationCaseResult:
        doc = result.model_dump(exclude={"id"})
        try:
            res = self.results.insert_one(doc)
            doc["_id"] = res.inserted_id
            return EvaluationCaseResult.model_validate(doc)
        except PyMongoError as exc:
            logger.error("Failed to store case result: %s", exc)
            raise EvaluationRepositoryError(f"Database error storing case result: {exc}") from exc

    def list_case_results(
        self,
        evaluation_id: str,
        skip: int = 0,
        limit: int = 200,
    ) -> List[EvaluationCaseResult]:
        try:
            cursor = (
                self.results.find({"evaluation_id": evaluation_id})
                .sort("created_at", ASCENDING)
                .skip(skip)
                .limit(limit)
            )
            return [EvaluationCaseResult.model_validate(doc) for doc in cursor]
        except PyMongoError as exc:
            logger.error("Failed to list case results for %s: %s", evaluation_id, exc)
            raise EvaluationRepositoryError(f"Database error listing case results: {exc}") from exc

    def get_aggregate_metrics(
        self,
        dataset_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        recent_limit: int = 10,
    ) -> EvaluationMetricsResponse:
        runs = self.list_runs(
            dataset_id=dataset_id,
            workflow_id=workflow_id,
            agent_id=agent_id,
            skip=0,
            limit=200,
        )
        total_runs = len(runs)
        completed_runs = sum(
            1 for r in runs if r.status in (EvaluationStatus.COMPLETED, EvaluationStatus.PARTIAL)
        )
        scores = [r.overall_score for r in runs if r.overall_score is not None]
        pass_rates = [r.pass_rate for r in runs if r.pass_rate is not None]

        avg_score = round(sum(scores) / len(scores), 2) if scores else None
        avg_pass_rate = round(sum(pass_rates) / len(pass_rates), 2) if pass_rates else None

        return EvaluationMetricsResponse(
            total_runs=total_runs,
            completed_runs=completed_runs,
            average_score=avg_score,
            average_pass_rate=avg_pass_rate,
            total_cases_evaluated=sum(r.completed_cases for r in runs),
            total_passed=sum(r.passed_cases for r in runs),
            total_failed=sum(r.failed_cases for r in runs),
            total_errors=sum(r.error_cases for r in runs),
            recent_runs=runs[:recent_limit],
        )
