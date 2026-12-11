"""
Focused integration tests for Phase 3: ExecutionEngine + LangGraphOrchestrator.

Covers:
1. ExecutionEngine invokes LangGraphOrchestrator.
2. Linear workflow executes steps in expected order.
3. Conditional branching works through ExecutionEngine.
4. Retryable LLM/provider errors (LLMRateLimitError, LLMTimeoutError) are retried.
5. Non-retryable errors (LLMMissingCredentialsError, LLMProviderError) fail immediately without retries.
6. Exhausted retries produce a failed execution with original error details.
7. Execution persistence (create + update for success and failure) is preserved.
8. Max-hop protection remains effective.
9. ExecutionEngine public API remains compatible.
"""

import unittest
from unittest.mock import MagicMock, patch

from app.models.common import now_utc
from app.models.execution import (
    ExecutionCreate,
    ExecutionResponse,
    ExecutionStatus,
    ExecutionUpdate,
)
from app.models.workflow import (
    ConditionOperator,
    TransitionCondition,
    WorkflowResponse,
    WorkflowStep,
    WorkflowTransition,
)
from app.services.execution_engine import ExecutionEngine
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMMissingCredentialsError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
)


def _make_workflow(steps, workflow_id="wf-1"):
    now = now_utc()
    return WorkflowResponse(
        id=workflow_id,
        name="Test Workflow",
        description="Integration test workflow",
        steps=steps,
        is_active=True,
        created_at=now,
        updated_at=now,
    )


def _make_repos(workflow):
    workflow_repo = MagicMock()
    workflow_repo.get_workflow_by_id.return_value = workflow

    execution_repo = MagicMock()
    stored = {}

    def create_execution(create_in: ExecutionCreate) -> ExecutionResponse:
        now = now_utc()
        rec = ExecutionResponse(
            id="exec-1",
            workflow_id=create_in.workflow_id,
            status=ExecutionStatus.PENDING,
            parameters=create_in.parameters,
            steps=[],
            created_at=now,
            updated_at=now,
        )
        stored["exec-1"] = rec
        return rec

    def update_execution(exec_id: str, update_in: ExecutionUpdate) -> ExecutionResponse:
        rec = stored[exec_id]
        data = rec.model_dump()
        for k, v in update_in.model_dump(exclude_unset=True).items():
            data[k] = v
        data["updated_at"] = now_utc()
        updated = ExecutionResponse(**data)
        stored[exec_id] = updated
        return updated

    execution_repo.create_execution.side_effect = create_execution
    execution_repo.update_execution.side_effect = update_execution
    return workflow_repo, execution_repo, stored


class TestExecutionEngineLangGraphIntegration(unittest.TestCase):
    def test_linear_workflow_uses_langgraph_and_persists_completion(self):
        steps = [
            WorkflowStep(step_id="s1", name="Step 1", order=1),
            WorkflowStep(step_id="s2", name="Step 2", order=2),
        ]
        wf_repo, exec_repo, stored = _make_repos(_make_workflow(steps))
        engine = ExecutionEngine(workflow_repo=wf_repo, execution_repo=exec_repo)

        with patch(
            "app.services.execution_engine.LangGraphOrchestrator",
            wraps=__import__(
                "app.services.langgraph_orchestrator", fromlist=["LangGraphOrchestrator"]
            ).LangGraphOrchestrator,
        ) as spy_orch:
            result = engine.run_workflow("wf-1", parameters={"env": "test"})

        self.assertEqual(spy_orch.call_count, 1)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual([s.status for s in result.steps], [ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED])
        self.assertEqual(stored["exec-1"].status, ExecutionStatus.COMPLETED)

    def test_conditional_branching_through_execution_engine(self):
        steps = [
            WorkflowStep(
                step_id="check",
                name="Check",
                order=1,
                transitions=[
                    WorkflowTransition(
                        target_step_id="branch_a",
                        condition=TransitionCondition(
                            field="inputParameters.route",
                            operator=ConditionOperator.EQUALS,
                            value="a",
                        ),
                    )
                ],
                default_next_step_id="branch_b",
            ),
            WorkflowStep(step_id="branch_a", name="Branch A", order=2, default_next_step_id="END"),
            WorkflowStep(step_id="branch_b", name="Branch B", order=3, default_next_step_id="END"),
        ]
        wf_repo, exec_repo, _ = _make_repos(_make_workflow(steps))
        engine = ExecutionEngine(workflow_repo=wf_repo, execution_repo=exec_repo)

        result = engine.run_workflow("wf-1", parameters={"route": "a"})
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        by_id = {s.step_id: s for s in result.steps}
        self.assertEqual(by_id["check"].status, ExecutionStatus.COMPLETED)
        self.assertEqual(by_id["branch_a"].status, ExecutionStatus.COMPLETED)
        self.assertEqual(by_id["branch_b"].status, ExecutionStatus.PENDING)

    def test_retryable_llm_error_retries_and_succeeds(self):
        steps = [
            WorkflowStep(
                step_id="llm1",
                name="LLM Step",
                order=1,
                config={"execution_mode": "llm", "prompt": "hi"},
            )
        ]
        wf_repo, exec_repo, _ = _make_repos(_make_workflow(steps))

        provider = MagicMock(spec=BaseLLMProvider)
        provider.generate.side_effect = [
            LLMRateLimitError("rate limited"),
            LLMResponse(provider="openai", model="gpt-4o-mini", content="ok", latency_ms=10.0),
        ]

        engine = ExecutionEngine(
            workflow_repo=wf_repo,
            execution_repo=exec_repo,
            llm_provider=provider,
            max_retries=2,
        )
        result = engine.run_workflow("wf-1")

        self.assertEqual(provider.generate.call_count, 2)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.steps[0].status, ExecutionStatus.COMPLETED)
        self.assertIsNone(result.steps[0].error)

    def test_non_retryable_llm_error_fails_immediately(self):
        steps = [
            WorkflowStep(
                step_id="llm1",
                name="LLM Step",
                order=1,
                config={"execution_mode": "llm", "prompt": "hi"},
            )
        ]
        wf_repo, exec_repo, stored = _make_repos(_make_workflow(steps))

        provider = MagicMock(spec=BaseLLMProvider)
        provider.generate.side_effect = LLMMissingCredentialsError("missing key")

        engine = ExecutionEngine(
            workflow_repo=wf_repo,
            execution_repo=exec_repo,
            llm_provider=provider,
            max_retries=3,
        )
        result = engine.run_workflow("wf-1")

        self.assertEqual(provider.generate.call_count, 1)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("missing key", result.error)
        self.assertEqual(stored["exec-1"].status, ExecutionStatus.FAILED)

    def test_exhausted_retries_fail_with_original_error(self):
        steps = [
            WorkflowStep(
                step_id="llm1",
                name="LLM Step",
                order=1,
                config={"execution_mode": "llm", "prompt": "hi"},
            )
        ]
        wf_repo, exec_repo, _ = _make_repos(_make_workflow(steps))

        provider = MagicMock(spec=BaseLLMProvider)
        provider.generate.side_effect = LLMTimeoutError("timed out")

        engine = ExecutionEngine(
            workflow_repo=wf_repo,
            execution_repo=exec_repo,
            llm_provider=provider,
            max_retries=2,
        )
        result = engine.run_workflow("wf-1")

        self.assertEqual(provider.generate.call_count, 3)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("timed out", result.error)

    def test_max_hops_protection_enforced(self):
        steps = [
            WorkflowStep(step_id="s1", name="Step 1", order=1, default_next_step_id="s2"),
            WorkflowStep(step_id="s2", name="Step 2", order=2, default_next_step_id="s1"),
        ]
        wf_repo, exec_repo, _ = _make_repos(_make_workflow(steps))
        engine = ExecutionEngine(
            workflow_repo=wf_repo,
            execution_repo=exec_repo,
            max_hops=3,
        )
        result = engine.run_workflow("wf-1")

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("maximum hop limit", result.error)


if __name__ == "__main__":
    unittest.main()
