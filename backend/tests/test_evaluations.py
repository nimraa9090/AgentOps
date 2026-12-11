
"""
Focused tests for Phase 5: Agent Evaluation.
Covers deterministic scoring, LLM-as-a-Judge error handling, dataset CRUD,
evaluation execution (with case failure isolation), and FastAPI endpoints.
Uses isolated in-memory collections and mocked LLM providers.
"""

from datetime import datetime, timezone
import faulthandler
import unittest
from unittest.mock import patch
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi.testclient import TestClient

from app.main import app
from app.models.evaluation import (
    CaseStatus,
    DatasetCreate,
    DatasetUpdate,
    EvaluationRunCreate,
    EvaluationStatus,
    ScoringMethod,
    TestCaseCreate,
)
from app.models.execution import ExecutionResponse, ExecutionStatus
from app.repositories.evaluation_repository import EvaluationRepository
from app.routes.evaluations import get_eval_engine, get_eval_repo
from app.services.evaluation_engine import EvaluationEngine
from app.services.llm_judge import LLMJudge
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMMissingCredentialsError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)
from app.services.scoring_engine import (
    compute_case_scores,
    score_exact_match,
    score_semantic_similarity,
    score_task_completion,
)


class _InsertResult:
    def __init__(self, inserted_id: ObjectId):
        self.inserted_id = inserted_id


class _DeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class _InMemoryCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = list(docs)

    def sort(self, key: str, direction: int) -> "_InMemoryCursor":
        reverse = direction < 0
        self._docs.sort(
            key=lambda d: d.get(key)
            or datetime.min.replace(tzinfo=timezone.utc),
            reverse=reverse,
        )
        return self

    def skip(self, n: int) -> "_InMemoryCursor":
        self._docs = self._docs[n:]
        return self

    def limit(self, n: int) -> "_InMemoryCursor":
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class InMemoryCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    def create_index(self, *args, **kwargs):
        return "mock_index"

    def insert_one(self, doc: Dict[str, Any]) -> _InsertResult:
        oid = ObjectId()
        stored = dict(doc)
        stored["_id"] = oid
        self.docs.append(stored)
        return _InsertResult(oid)

    def find(
        self,
        query: Optional[Dict[str, Any]] = None,
    ) -> _InMemoryCursor:
        query = query or {}
        matched = [
            dict(d)
            for d in self.docs
            if all(d.get(k) == v for k, v in query.items())
        ]
        return _InMemoryCursor(matched)

    def find_one(
        self,
        query: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                return dict(d)
        return None

    def find_one_and_update(
        self,
        query: Dict[str, Any],
        update: Dict[str, Any],
        return_document: bool = True,
    ) -> Optional[Dict[str, Any]]:
        for idx, d in enumerate(self.docs):
            if all(d.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    d.update(update["$set"])
                self.docs[idx] = d
                return dict(d)
        return None

    def delete_one(
        self,
        query: Dict[str, Any],
    ) -> _DeleteResult:
        for idx, d in enumerate(self.docs):
            if all(d.get(k) == v for k, v in query.items()):
                self.docs.pop(idx)
                return _DeleteResult(1)
        return _DeleteResult(0)


class InMemoryDB:
    def __init__(self):
        self._cols: Dict[str, InMemoryCollection] = {}

    def __getitem__(self, name: str) -> InMemoryCollection:
        if name not in self._cols:
            self._cols[name] = InMemoryCollection()
        return self._cols[name]


class MockLLMProvider(BaseLLMProvider):
    provider_name = "mock"

    def __init__(
        self,
        response_text: str = (
            '{"score": 90, "reasoning": "Accurate", '
            '"feedback": "Good job"}'
        ),
        error: Optional[Exception] = None,
    ):
        self.response_text = response_text
        self.error = error

    def generate(self, request: LLMRequest) -> LLMResponse:
        if self.error:
            raise self.error

        return LLMResponse(
            provider="mock",
            model="mock-gpt",
            content=self.response_text,
            latency_ms=12.5,
        )


class MockExecutionEngine:
    def __init__(self, fail_on_input: Optional[str] = None):
        self.fail_on_input = fail_on_input

    def run_workflow(
        self,
        workflow_id: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> ExecutionResponse:
        user_input = (parameters or {}).get("input", "")

        if self.fail_on_input and self.fail_on_input in str(user_input):
            raise RuntimeError("Simulated workflow step failure")

        now = datetime.now(timezone.utc)

        return ExecutionResponse(
            id=f"exec-{ObjectId()}",
            workflow_id=workflow_id,
            status=ExecutionStatus.COMPLETED,
            steps=[
                {
                    "step_id": "mock-step",
                    "name": "Mock Execution",
                    "order": 0,
                    "status": ExecutionStatus.COMPLETED,
                    "started_at": now,
                    "completed_at": now,
                    "output_data": {
                        "result": f"Echo: {user_input}"
                    },
                }
            ],
            started_at=now,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )


class TestScoringEngine(unittest.TestCase):
    def test_exact_and_semantic_and_completion_scores(self):
        self.assertEqual(
            score_exact_match("Hello World", "  hello   world "),
            100.0,
        )
        self.assertEqual(score_exact_match("Hello", "World"), 0.0)
        self.assertIsNone(score_exact_match(None, "Anything"))

        sem = score_semantic_similarity(
            "The quick brown fox",
            "The fast brown fox",
        )
        self.assertIsNotNone(sem)
        self.assertGreater(sem, 60.0)

        comp = score_task_completion(
            "The capital of France is Paris.",
            criteria="Include Paris",
            execution_succeeded=True,
        )
        self.assertEqual(comp, 100.0)
        self.assertEqual(
            score_task_completion("", execution_succeeded=False),
            0.0,
        )

    def test_hybrid_score_without_judge(self):
        breakdown = compute_case_scores(
            method=ScoringMethod.HYBRID,
            expected="Paris",
            actual="Paris",
            criteria=None,
            execution_succeeded=True,
            judge_score=None,
        )
        self.assertEqual(breakdown.exact_match, 100.0)
        self.assertEqual(breakdown.overall_score, 100.0)


class TestLLMJudge(unittest.TestCase):
    def test_judge_parses_valid_json(self):
        judge = LLMJudge(llm_provider=MockLLMProvider())
        fb = judge.evaluate("Q", "A", "A")

        self.assertTrue(fb.available)
        self.assertEqual(fb.score, 90.0)
        self.assertEqual(fb.reasoning, "Accurate")

    def test_judge_handles_missing_credentials_and_timeout(self):
        judge_missing = LLMJudge(
            llm_provider=MockLLMProvider(
                error=LLMMissingCredentialsError("No key")
            )
        )
        fb1 = judge_missing.evaluate("Q", "A", "A")

        self.assertFalse(fb1.available)
        self.assertIsNone(fb1.score)

        judge_timeout = LLMJudge(
            llm_provider=MockLLMProvider(
                error=LLMTimeoutError("Timed out")
            )
        )
        fb2 = judge_timeout.evaluate("Q", "A", "A")

        self.assertFalse(fb2.available)
        self.assertIsNone(fb2.score)


class TestEvaluationEngineAndAPI(unittest.TestCase):
    def setUp(self):
        self.db = InMemoryDB()
        self.repo = EvaluationRepository(
            db=self.db
        )  # type: ignore[arg-type]

        self.engine = EvaluationEngine(
            eval_repo=self.repo,
            execution_engine=MockExecutionEngine(
                fail_on_input="CRASH"
            ),  # type: ignore[arg-type]
            llm_provider=MockLLMProvider(),
        )

        app.dependency_overrides[get_eval_repo] = lambda: self.repo
        app.dependency_overrides[get_eval_engine] = lambda: self.engine

        self._db_patcher = patch(
            "app.main.get_database",
            return_value=None,
        )
        self._db_patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self._db_patcher.stop()
        app.dependency_overrides.clear()

    def test_dataset_crud_and_evaluation_api_with_case_failure_isolation(self):
        faulthandler.dump_traceback_later(15, repeat=True)

        try:
            print("[STEP 1] POST /datasets", flush=True)

            create_resp = self.client.post(
                "/api/v1/evaluations/datasets",
                json={
                    "name": "Core QA",
                    "description": "Basic test suite",
                    "test_cases": [
                        {
                            "input": "hi",
                            "expected_output": "Echo: hi",
                        },
                        {
                            "input": "CRASH",
                            "expected_output": "Echo: CRASH",
                        },
                    ],
                },
            )

            print(
                f"[STEP 1 DONE] status={create_resp.status_code}",
                flush=True,
            )
            self.assertEqual(create_resp.status_code, 201)

            ds = create_resp.json()
            ds_id = ds["id"]
            self.assertEqual(len(ds["test_cases"]), 2)

            print("[STEP 2] GET/PUT /datasets", flush=True)

            self.assertEqual(
                len(
                    self.client.get(
                        "/api/v1/evaluations/datasets"
                    ).json()
                ),
                1,
            )

            self.assertEqual(
                self.client.get(
                    f"/api/v1/evaluations/datasets/{ds_id}"
                ).status_code,
                200,
            )

            upd_resp = self.client.put(
                f"/api/v1/evaluations/datasets/{ds_id}",
                json={"name": "Core QA Updated"},
            )

            print(
                f"[STEP 2 DONE] status={upd_resp.status_code}",
                flush=True,
            )
            self.assertEqual(upd_resp.status_code, 200)
            self.assertEqual(
                upd_resp.json()["name"],
                "Core QA Updated",
            )

            print("[STEP 3] POST /evaluations/run", flush=True)

            run_resp = self.client.post(
                "/api/v1/evaluations/run",
                json={
                    "dataset_id": ds_id,
                    "workflow_id": "wf-123",
                    "scoring_method": "hybrid",
                    "pass_threshold": 70,
                    "use_llm_judge": True,
                },
            )

            print(
                f"[STEP 3 DONE] status={run_resp.status_code}",
                flush=True,
            )
            self.assertEqual(run_resp.status_code, 201)

            run = run_resp.json()
            self.assertEqual(
                run["status"],
                EvaluationStatus.PARTIAL.value,
            )
            self.assertEqual(run["total_cases"], 2)
            self.assertEqual(run["passed_cases"], 1)
            self.assertEqual(run["error_cases"], 1)

            print("[STEP 4] GET runs/results/metrics", flush=True)

            self.assertEqual(
                len(self.client.get("/api/v1/evaluations").json()),
                1,
            )

            self.assertEqual(
                self.client.get(
                    f"/api/v1/evaluations/{run['id']}"
                ).status_code,
                200,
            )

            results = self.client.get(
                f"/api/v1/evaluations/{run['id']}/results"
            ).json()

            self.assertEqual(len(results), 2)
            self.assertEqual(
                results[0]["status"],
                CaseStatus.PASSED.value,
            )
            self.assertEqual(
                results[1]["status"],
                CaseStatus.ERROR.value,
            )

            metrics = self.client.get(
                "/api/v1/evaluations/metrics"
            ).json()

            print(
                f"[STEP 4 DONE] total_runs={metrics['total_runs']}",
                flush=True,
            )
            self.assertEqual(metrics["total_runs"], 1)
            self.assertEqual(metrics["total_errors"], 1)

            print("[STEP 5] DELETE /datasets", flush=True)

            del_resp = self.client.delete(
                f"/api/v1/evaluations/datasets/{ds_id}"
            )

            print(
                f"[STEP 5 DONE] status={del_resp.status_code}",
                flush=True,
            )
            self.assertEqual(del_resp.status_code, 204)

        finally:
            faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    unittest.main()