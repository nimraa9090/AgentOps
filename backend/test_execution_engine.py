"""
Focused test suite for Phase 2.3 — Step 4: Workflow Execution Engine.
Tests:
- Successful workflow execution (ordered steps, statuses, UTC timestamps, outputs)
- Missing workflow
- Invalid workflow ID
- Empty workflow
- Failed step handling (execution marked failed, not stuck in running)
- Repository/database error handling
- POST /api/v1/executions/run endpoint
Uses an isolated test database and cleans up all test records.
"""

import asyncio
import json
import sys
import uuid
from unittest.mock import MagicMock
from bson import ObjectId

from app.main import app, lifespan
from app.config import settings
from app.database import get_mongo_client, close_database_connection
from app.models.execution import ExecutionStatus
from app.models.workflow import WorkflowCreate, WorkflowStep
from app.repositories.execution_repository import ExecutionRepository, ExecutionRepositoryError
from app.repositories.workflow_repository import WorkflowRepository
from app.services.execution_engine import (
    ExecutionEngine,
    ExecutionEngineError,
    InvalidWorkflowError,
    WorkflowNotFoundError,
)


async def make_request(method: str, path: str, body: dict = None):
    path_only, _, qs = path.partition("?")
    body_bytes = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = [
        (b"host", b"localhost"),
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body_bytes)).encode("ascii")),
    ]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path_only,
        "raw_path": path_only.encode("ascii"),
        "query_string": qs.encode("ascii"),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 80),
    }
    response_messages = []

    async def receive():
        return {"type": "http.request", "body": body_bytes, "more_body": False}

    async def send(message):
        response_messages.append(message)

    await app(scope, receive, send)
    status_code = None
    resp_body = b""
    for msg in response_messages:
        if msg["type"] == "http.response.start":
            status_code = msg["status"]
        elif msg["type"] == "http.response.body":
            resp_body += msg.get("body", b"")
    parsed = json.loads(resp_body.decode("utf-8")) if resp_body else None
    return status_code, parsed


async def run_tests():
    print("=" * 65)
    print("RUNNING PHASE 2.3 STEP 4: WORKFLOW EXECUTION ENGINE TESTS")
    print("=" * 65)

    test_db_name = f"{settings.DATABASE_NAME}_test_exec_engine"
    settings.DATABASE_NAME = test_db_name

    client = get_mongo_client()
    if client is None:
        print("[FATAL] Could not connect to MongoDB Atlas.")
        sys.exit(1)

    created_wf_ids = []
    created_exec_ids = []
    passed = 0
    total = 7

    try:
        async with lifespan(app):
            db = client[test_db_name]
            wf_repo = WorkflowRepository(db=db)
            exec_repo = ExecutionRepository(db=db)
            engine = ExecutionEngine(workflow_repo=wf_repo, execution_repo=exec_repo)

            # 1. Successful workflow execution (with out-of-order steps sorted by order)
            print("1. Testing successful workflow execution...")
            wf_ok = wf_repo.create_workflow(
                WorkflowCreate(
                    name=f"Engine Success WF {uuid.uuid4().hex[:8]}",
                    steps=[
                        WorkflowStep(stepId="step-2", name="Second Step", order=1),
                        WorkflowStep(stepId="step-1", name="First Step", order=0),
                    ],
                )
            )
            created_wf_ids.append(wf_ok.id)

            result = engine.run_workflow(wf_ok.id, parameters={"depth": 1200})
            created_exec_ids.append(result.id)
            assert result.status == ExecutionStatus.COMPLETED
            assert result.started_at is not None and result.started_at.tzinfo is not None
            assert result.completed_at is not None and result.completed_at.tzinfo is not None
            assert result.completed_at >= result.started_at
            assert [s.step_id for s in result.steps] == ["step-1", "step-2"]
            assert all(s.status == ExecutionStatus.COMPLETED for s in result.steps)
            assert result.steps[0].output_data["previousStepCount"] == 0
            assert result.steps[1].output_data["previousStepCount"] == 1
            passed += 1

            # 2. Missing workflow
            print("2. Testing missing workflow...")
            try:
                engine.run_workflow(str(ObjectId()))
                raise AssertionError("Expected WorkflowNotFoundError")
            except WorkflowNotFoundError:
                pass
            passed += 1

            # 3. Invalid workflow ID
            print("3. Testing invalid workflow ID...")
            try:
                engine.run_workflow("   ")
                raise AssertionError("Expected InvalidWorkflowError")
            except InvalidWorkflowError:
                pass
            passed += 1

            # 4. Empty workflow
            print("4. Testing empty workflow...")
            wf_empty = wf_repo.create_workflow(
                WorkflowCreate(name=f"Engine Empty WF {uuid.uuid4().hex[:8]}", steps=[])
            )
            created_wf_ids.append(wf_empty.id)
            try:
                engine.run_workflow(wf_empty.id)
                raise AssertionError("Expected InvalidWorkflowError for empty workflow")
            except InvalidWorkflowError:
                pass
            passed += 1

            # 5. Failed step handling
            print("5. Testing failed step handling...")
            wf_fail = wf_repo.create_workflow(
                WorkflowCreate(
                    name=f"Engine Fail WF {uuid.uuid4().hex[:8]}",
                    steps=[
                        WorkflowStep(stepId="step-1", name="Init", order=0),
                        WorkflowStep(
                            stepId="step-2",
                            name="Failing Step",
                            order=1,
                            config={"simulate_failure": True, "error_message": "Sensor offline"},
                        ),
                        WorkflowStep(stepId="step-3", name="Aftermath", order=2),
                    ],
                )
            )
            created_wf_ids.append(wf_fail.id)

            failed_res = engine.run_workflow(wf_fail.id)
            created_exec_ids.append(failed_res.id)
            assert failed_res.status == ExecutionStatus.FAILED
            assert failed_res.completed_at is not None
            assert "Sensor offline" in (failed_res.error or "")
            assert failed_res.steps[0].status == ExecutionStatus.COMPLETED
            assert failed_res.steps[1].status == ExecutionStatus.FAILED
            assert failed_res.steps[1].error == "Sensor offline"
            assert failed_res.steps[2].status == ExecutionStatus.PENDING
            passed += 1

            # 6. Repository/database error handling
            print("6. Testing repository/database error handling...")
            mock_exec_repo = MagicMock(spec=ExecutionRepository)
            mock_exec_repo.create_execution.side_effect = ExecutionRepositoryError("Simulated DB failure")
            err_engine = ExecutionEngine(workflow_repo=wf_repo, execution_repo=mock_exec_repo)
            try:
                err_engine.run_workflow(wf_ok.id)
                raise AssertionError("Expected ExecutionEngineError")
            except ExecutionEngineError as exc:
                assert "Database error" in str(exc)
            passed += 1

            # 7. POST /api/v1/executions/run endpoint
            print("7. Testing POST /api/v1/executions/run endpoint...")
            status_code, data = await make_request(
                "POST",
                "/api/v1/executions/run",
                {"workflowId": wf_ok.id, "parameters": {"mode": "auto"}},
            )
            assert status_code == 201, f"Expected 201, got {status_code}: {data}"
            assert data["status"] == "completed"
            created_exec_ids.append(data["id"])

            status_code, _ = await make_request(
                "POST",
                "/api/v1/executions/run",
                {"workflowId": str(ObjectId())},
            )
            assert status_code == 404

            status_code, _ = await make_request(
                "POST",
                "/api/v1/executions/run",
                {"workflowId": wf_empty.id},
            )
            assert status_code == 422
            passed += 1

            print(f"\nALL {passed}/{total} WORKFLOW EXECUTION ENGINE TESTS PASSED!")
    finally:
        cleanup_client = get_mongo_client()
        if cleanup_client is not None:
            db = cleanup_client[test_db_name]
            if created_exec_ids:
                db["executions"].delete_many(
                    {"_id": {"$in": [ObjectId(cid) for cid in created_exec_ids if ObjectId.is_valid(cid)]}}
                )
            if created_wf_ids:
                db["workflows"].delete_many(
                    {"_id": {"$in": [ObjectId(wid) for wid in created_wf_ids if ObjectId.is_valid(wid)]}}
                )
        close_database_connection()


if __name__ == "__main__":
    asyncio.run(run_tests())
