"""
Focused test suite for Phase 2.3 — Step 5: LLM Integration.
Mocks all external LLM HTTP calls (no real API requests).
Uses an isolated test database for ExecutionEngine + AgentRepository integration.
"""

import io
import json
import socket
import sys
import urllib.error
import uuid
from unittest.mock import MagicMock, patch
from bson import ObjectId

from app.config import settings
from app.database import close_database_connection, get_mongo_client
from app.models.agent import AgentCreate
from app.models.execution import ExecutionStatus
from app.models.workflow import WorkflowCreate, WorkflowStep
from app.repositories.agent_repository import AgentRepository
from app.repositories.execution_repository import ExecutionRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.services.execution_engine import ExecutionEngine
from app.services.llm_provider import (
    LLMInvalidResponseError,
    LLMMessage,
    LLMMissingCredentialsError,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
    OpenAIProvider,
)


def _mock_http_response(payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    cm = MagicMock()
    cm.__enter__.return_value = io.BytesIO(raw)
    cm.__exit__.return_value = False
    return cm


def run_tests():
    print("=" * 65)
    print("RUNNING PHASE 2.3 STEP 5: LLM INTEGRATION TESTS")
    print("=" * 65)

    passed = 0
    total = 5

    # 1. Provider request/response handling + token usage & latency
    print("1. Testing OpenAIProvider request/response, token usage, and latency...")
    provider = OpenAIProvider(api_key="test-key-not-real", default_model="gpt-4o-mini")
    mock_payload = {
        "model": "gpt-4o-mini",
        "choices": [{"message": {"content": "Sonar sweep complete."}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    }
    with patch("urllib.request.urlopen", return_value=_mock_http_response(mock_payload)) as mock_open:
        resp = provider.generate(
            LLMRequest(messages=[LLMMessage(role="user", content="Run sonar sweep")])
        )
        assert mock_open.called
        assert resp.provider == "openai"
        assert resp.model == "gpt-4o-mini"
        assert resp.content == "Sonar sweep complete."
        assert resp.usage is not None
        assert resp.usage.prompt_tokens == 12
        assert resp.usage.completion_tokens == 8
        assert resp.usage.total_tokens == 20
        assert resp.latency_ms >= 0.0
    passed += 1

    # 2. Missing API key
    print("2. Testing missing API credentials...")
    empty_provider = OpenAIProvider(api_key="")
    try:
        empty_provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
        raise AssertionError("Expected LLMMissingCredentialsError")
    except LLMMissingCredentialsError:
        pass
    passed += 1

    # 3. Provider errors and timeouts
    print("3. Testing provider timeout, rate limit, and invalid response...")
    with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
        try:
            provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
            raise AssertionError("Expected LLMTimeoutError")
        except LLMTimeoutError:
            pass

    http_429 = urllib.error.HTTPError(
        url="https://api.openai.com/v1/chat/completions",
        code=429,
        msg="Too Many Requests",
        hdrs=None,
        fp=None,
    )
    with patch("urllib.request.urlopen", side_effect=http_429):
        try:
            provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
            raise AssertionError("Expected LLMRateLimitError")
        except LLMRateLimitError:
            pass

    with patch("urllib.request.urlopen", return_value=_mock_http_response({"choices": []})):
        try:
            provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
            raise AssertionError("Expected LLMInvalidResponseError")
        except LLMInvalidResponseError:
            pass
    passed += 1

    # 4 & 5. ExecutionEngine LLM step success & failure with isolated DB
    test_db_name = f"{settings.DATABASE_NAME}_test_llm_integration"
    settings.DATABASE_NAME = test_db_name
    client = get_mongo_client()
    if client is None:
        print("[FATAL] Could not connect to MongoDB Atlas.")
        sys.exit(1)

    created_agent_ids = []
    created_wf_ids = []
    created_exec_ids = []

    try:
        db = client[test_db_name]
        agent_repo = AgentRepository(db=db)
        wf_repo = WorkflowRepository(db=db)
        exec_repo = ExecutionRepository(db=db)

        agent = agent_repo.create_agent(
            AgentCreate(
                name=f"LLM-Agent-{uuid.uuid4().hex[:8]}",
                role="Deep Sea Analyst",
                model="gpt-4o-mini",
                temperature=0.3,
                max_tokens=512,
                system_prompt="You are a concise subsea telemetry analyst.",
            )
        )
        created_agent_ids.append(agent.id)

        # 4. Successful LLM step execution + deterministic step in same workflow
        print("4. Testing ExecutionEngine LLM step + deterministic step...")
        wf_ok = wf_repo.create_workflow(
            WorkflowCreate(
                name=f"LLM WF {uuid.uuid4().hex[:8]}",
                steps=[
                    WorkflowStep(stepId="step-det", name="Prep", order=0),
                    WorkflowStep(
                        stepId="step-llm",
                        name="Analyze",
                        agentId=agent.id,
                        order=1,
                        config={"execution_mode": "llm", "prompt": "Summarize depth readings."},
                    ),
                ],
            )
        )
        created_wf_ids.append(wf_ok.id)

        engine = ExecutionEngine(
            workflow_repo=wf_repo,
            execution_repo=exec_repo,
            agent_repo=agent_repo,
            llm_provider=provider,
        )

        with patch("urllib.request.urlopen", return_value=_mock_http_response(mock_payload)):
            res_ok = engine.run_workflow(wf_ok.id, parameters={"depth": 4200})
            created_exec_ids.append(res_ok.id)
            assert res_ok.status == ExecutionStatus.COMPLETED
            assert res_ok.steps[0].output_data["message"].startswith("Executed step")
            llm_out = res_ok.steps[1].output_data
            assert llm_out["response"] == "Sonar sweep complete."
            assert llm_out["provider"] == "openai"
            assert llm_out["model"] == "gpt-4o-mini"
            assert llm_out["tokenUsage"]["total_tokens"] == 20
            assert "latencyMs" in llm_out
        passed += 1

        # 5. Failed LLM step execution
        print("5. Testing failed LLM step execution...")
        wf_fail = wf_repo.create_workflow(
            WorkflowCreate(
                name=f"LLM Fail WF {uuid.uuid4().hex[:8]}",
                steps=[
                    WorkflowStep(
                        stepId="step-llm-fail",
                        name="Analyze Fail",
                        agentId=agent.id,
                        order=0,
                        config={"execution_mode": "llm", "prompt": "Fail please."},
                    )
                ],
            )
        )
        created_wf_ids.append(wf_fail.id)

        with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
            res_fail = engine.run_workflow(wf_fail.id)
            created_exec_ids.append(res_fail.id)
            assert res_fail.status == ExecutionStatus.FAILED
            assert res_fail.completed_at is not None
            assert res_fail.steps[0].status == ExecutionStatus.FAILED
            assert "timed out" in (res_fail.steps[0].error or "").lower()
        passed += 1

        print(f"\nALL {passed}/{total} LLM INTEGRATION TESTS PASSED!")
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
            if created_agent_ids:
                db["agents"].delete_many(
                    {"_id": {"$in": [ObjectId(aid) for aid in created_agent_ids if ObjectId.is_valid(aid)]}}
                )
        close_database_connection()


if __name__ == "__main__":
    run_tests()
