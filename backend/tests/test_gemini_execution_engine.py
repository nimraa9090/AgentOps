"""
Focused unit tests for ExecutionEngine Gemini model selection,
LLM vs deterministic step execution, and provider failure recording.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.config import settings
from app.models.execution import ExecutionStatus
from app.models.workflow import WorkflowStep
from app.services.execution_engine import ExecutionEngine
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMTokenUsage,
)


class _FakeGeminiProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.fail:
            raise LLMProviderError("Gemini API failure")
        return LLMResponse(
            provider="gemini",
            model=request.model or settings.GEMINI_MODEL,
            content="Gemini output",
            usage=LLMTokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            latency_ms=42.0,
        )


def _make_engine(llm_provider, workflow_steps, agent_model="gpt-4o-mini"):
    workflow = SimpleNamespace(id="wf-1", name="Test WF", steps=workflow_steps)
    workflow_repo = MagicMock()
    workflow_repo.get_workflow_by_id.return_value = workflow

    execution_repo = MagicMock()
    execution_repo.create_execution.return_value = SimpleNamespace(
        id="exec-1",
        workflow_id="wf-1",
        status=ExecutionStatus.PENDING,
        steps=[],
        output_data=None,
        error=None,
    )
    execution_repo.update_execution.side_effect = lambda exec_id, upd: SimpleNamespace(
        id=exec_id,
        workflow_id="wf-1",
        status=upd.status,
        steps=upd.steps,
        output_data=getattr(upd, "output", None),
        error=upd.error,
    )

    agent_repo = MagicMock()
    agent_repo.get_agent_by_id.return_value = SimpleNamespace(
        id="agent-1",
        model=agent_model,
        temperature=0.7,
        max_tokens=2048,
        system_prompt="You are a helpful agent.",
    )

    return ExecutionEngine(
        workflow_repo=workflow_repo,
        execution_repo=execution_repo,
        agent_repo=agent_repo,
        llm_provider=llm_provider,
    )


class TestGeminiExecutionEngine(unittest.TestCase):
    def test_llm_step_calls_gemini_with_gemini_model_not_gpt4o_mini(self):
        provider = _FakeGeminiProvider()
        steps = [
            WorkflowStep(
                step_id="step-1",
                name="Initial Step",
                order=1,
                agent_id="agent-1",
                config={"execution_mode": "llm"},
            )
        ]
        engine = _make_engine(provider, steps, agent_model="gpt-4o-mini")
        result = engine.run_workflow("wf-1", parameters={"input": "Hello"})

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(len(provider.requests), 1)
        self.assertEqual(provider.requests[0].model, settings.GEMINI_MODEL)
        self.assertEqual(result.steps[0].output_data["provider"], "gemini")
        self.assertEqual(result.steps[0].output_data["response"], "Gemini output")

    def test_deterministic_step_still_works_without_calling_provider(self):
        provider = _FakeGeminiProvider()
        steps = [
            WorkflowStep(
                step_id="step-1",
                name="Det Step",
                order=1,
                agent_id="agent-1",
                config={"execution_mode": "deterministic"},
            )
        ]
        engine = _make_engine(provider, steps)
        result = engine.run_workflow("wf-1")

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(len(provider.requests), 0)
        self.assertIn("deterministically", result.steps[0].output_data["message"])

    def test_provider_failure_is_recorded_on_execution(self):
        provider = _FakeGeminiProvider(fail=True)
        steps = [
            WorkflowStep(
                step_id="step-1",
                name="Failing Step",
                order=1,
                agent_id="agent-1",
                config={"execution_mode": "llm"},
            )
        ]
        engine = _make_engine(provider, steps)
        result = engine.run_workflow("wf-1")

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIsNotNone(result.error)
        self.assertIn("Gemini API failure", result.error)


if __name__ == "__main__":
    unittest.main()
