"""
Focused regression tests for P0 Critical Execution Fixes:
1. Multi-Agent Context Handoff in ExecutionEngine._execute_step
2. Evaluation LLM Provider Wiring in routes/evaluations.py
"""

from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

from app.models.common import now_utc
from app.models.execution import ExecutionCreate, ExecutionResponse, ExecutionStatus, ExecutionUpdate
from app.models.workflow import WorkflowResponse, WorkflowStep
from app.routes.evaluations import get_eval_engine
from app.services.execution_engine import ExecutionEngine
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
)


class _RecordingLLMProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, responses: List[str]):
        self._responses = list(responses)
        self.requests: List[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        content = self._responses.pop(0) if self._responses else "ok"
        return LLMResponse(
            content=content,
            provider="gemini",
            model=request.model or "gemini-2.5-flash",
            usage=None,
            latency_ms=12,
        )


class _InMemoryExecutionRepo:
    def __init__(self):
        self.records: Dict[str, ExecutionResponse] = {}

    def create_execution(self, payload: ExecutionCreate) -> ExecutionResponse:
        now = now_utc()
        rec = ExecutionResponse(
            id="exec-1",
            workflow_id=payload.workflow_id,
            status=ExecutionStatus.PENDING,
            parameters=payload.parameters,
            steps=[],
            started_at=now,
            created_at=now,
            updated_at=now,
        )
        self.records[rec.id] = rec
        return rec

    def update_execution(self, execution_id: str, payload: ExecutionUpdate) -> Optional[ExecutionResponse]:
        rec = self.records[execution_id]
        data = rec.model_dump()
        for k, v in payload.model_dump(exclude_unset=True).items():
            data[k] = v
        updated = ExecutionResponse(**data)
        self.records[execution_id] = updated
        return updated


def test_multi_agent_context_handoff_propagates_previous_outputs():
    """Research -> Coding -> Evaluation agents receive preceding step outputs."""
    now = now_utc()
    workflow = WorkflowResponse(
        id="wf-multi-agent",
        name="Multi-Agent Pipeline",
        description="Research, code, evaluate",
        steps=[
            WorkflowStep(
                step_id="research",
                name="Research Agent",
                order=1,
                config={"execution_mode": "llm", "system_prompt": "You are a researcher."},
            ),
            WorkflowStep(
                step_id="coding",
                name="Coding Agent",
                order=2,
                config={"execution_mode": "llm", "system_prompt": "You are a coder."},
            ),
            WorkflowStep(
                step_id="evaluation",
                name="Evaluation Agent",
                order=3,
                config={"execution_mode": "llm", "system_prompt": "You are an evaluator."},
            ),
        ],
        created_at=now,
        updated_at=now,
    )

    workflow_repo = MagicMock()
    workflow_repo.get_workflow_by_id.return_value = workflow
    execution_repo = _InMemoryExecutionRepo()
    provider = _RecordingLLMProvider(
        [
            "Research findings: use async queue.",
            "Code implementation: async def run(): pass",
            "Evaluation: PASS",
        ]
    )

    engine = ExecutionEngine(
        workflow_repo=workflow_repo,
        execution_repo=execution_repo,
        llm_provider=provider,
    )

    result = engine.run_workflow("wf-multi-agent", parameters={"input": "Build a queue"})

    assert result.status == ExecutionStatus.COMPLETED
    assert len(provider.requests) == 3

    # Step 1: Research Agent
    req1_user = provider.requests[0].messages[-1].content
    assert "Build a queue" in req1_user
    assert "Previous Step Outputs:" not in req1_user
    assert provider.requests[0].messages[0].content == "You are a researcher."

    # Step 2: Coding Agent receives Research output
    req2_user = provider.requests[1].messages[-1].content
    assert "Build a queue" in req2_user
    assert "Previous Step Outputs:" in req2_user
    assert "Research findings: use async queue." in req2_user
    assert provider.requests[1].messages[0].content == "You are a coder."

    # Step 3: Evaluation Agent receives Research + Coding outputs without noisy metadata
    req3_user = provider.requests[2].messages[-1].content
    assert "Build a queue" in req3_user
    assert "Research findings: use async queue." in req3_user
    assert "Code implementation: async def run(): pass" in req3_user
    assert "tokenUsage" not in req3_user
    assert "latencyMs" not in req3_user
    assert provider.requests[2].messages[0].content == "You are an evaluator."


def test_get_eval_engine_wires_configured_llm_provider():
    """get_eval_engine passes the configured LLM provider to ExecutionEngine."""
    mock_provider = _RecordingLLMProvider(["LLM eval output"])
    mock_eval_repo = MagicMock()
    mock_eval_repo.db = MagicMock()

    with patch("app.routes.evaluations.get_llm_provider", return_value=mock_provider):
        eval_engine = get_eval_engine(repo=mock_eval_repo)

    assert eval_engine.execution_engine.llm_provider is mock_provider


def test_get_eval_engine_handles_missing_provider_gracefully():
    """get_eval_engine falls back to llm_provider=None when provider config is missing."""
    mock_eval_repo = MagicMock()
    mock_eval_repo.db = MagicMock()

    with patch(
        "app.routes.evaluations.get_llm_provider",
        side_effect=LLMProviderError("GEMINI_API_KEY is not configured."),
    ):
        eval_engine = get_eval_engine(repo=mock_eval_repo)

    assert eval_engine.execution_engine.llm_provider is None


def test_get_llm_provider_never_silently_defaults_to_openai():
    """When LLM_PROVIDER is unset and no keys are set, raise a clear configuration error."""
    import pytest
    from app.services.llm_provider import LLMMissingCredentialsError, get_llm_provider

    with (
        patch("app.services.llm_provider.settings.LLM_PROVIDER", None),
        patch("app.services.llm_provider.settings.GEMINI_API_KEY", None),
        patch("app.services.llm_provider.settings.FREEAI_API_KEY", None),
        patch("app.services.llm_provider.settings.OPENAI_API_KEY", None),
    ):
        with pytest.raises(LLMMissingCredentialsError, match="No LLM provider is configured"):
            get_llm_provider()


def test_get_llm_provider_infers_configured_key_when_llm_provider_unset():
    """When LLM_PROVIDER is unset, infer the provider whose API key is configured."""
    from app.services.llm_provider import FreeAIProvider, GeminiProvider, get_llm_provider

    with (
        patch("app.services.llm_provider.settings.LLM_PROVIDER", None),
        patch("app.services.llm_provider.settings.GEMINI_API_KEY", "test-gemini-key"),
        patch("app.services.llm_provider.settings.FREEAI_API_KEY", None),
        patch("app.services.llm_provider.settings.OPENAI_API_KEY", None),
    ):
        assert isinstance(get_llm_provider(), GeminiProvider)

    with (
        patch("app.services.llm_provider.settings.LLM_PROVIDER", None),
        patch("app.services.llm_provider.settings.GEMINI_API_KEY", None),
        patch("app.services.llm_provider.settings.FREEAI_API_KEY", "test-freeai-key"),
        patch("app.services.llm_provider.settings.OPENAI_API_KEY", None),
    ):
        assert isinstance(get_llm_provider(), FreeAIProvider)


def test_get_llm_provider_respects_explicit_llm_provider_setting():
    """Explicit settings.LLM_PROVIDER always takes precedence over key inference."""
    from app.services.llm_provider import FreeAIProvider, get_llm_provider

    with (
        patch("app.services.llm_provider.settings.LLM_PROVIDER", "freeai"),
        patch("app.services.llm_provider.settings.GEMINI_API_KEY", "test-gemini-key"),
        patch("app.services.llm_provider.settings.FREEAI_API_KEY", "test-freeai-key"),
    ):
        assert isinstance(get_llm_provider(), FreeAIProvider)


def test_agent_with_null_provider_inherits_default_and_preserves_model():
    """Existing agents with provider=None inherit the engine's configured default provider."""
    now = now_utc()
    workflow = WorkflowResponse(
        id="wf-inherit",
        name="Inherit Default Provider",
        steps=[
            WorkflowStep(
                step_id="step_1",
                name="Research Step",
                agent_id="agt-qa-1",
                order=1,
                config={"execution_mode": "llm", "prompt": "Research AI agents."},
            )
        ],
        created_at=now,
        updated_at=now,
    )

    mock_agent = MagicMock()
    mock_agent.provider = None
    mock_agent.model = "gemini-3.5-flash-lite"
    mock_agent.temperature = 0.7
    mock_agent.max_tokens = 2048
    mock_agent.system_prompt = "You are a researcher."

    workflow_repo = MagicMock()
    workflow_repo.get_workflow_by_id.return_value = workflow
    agent_repo = MagicMock()
    agent_repo.get_agent_by_id.return_value = mock_agent
    default_provider = _RecordingLLMProvider(["Gemini answer"])

    engine = ExecutionEngine(
        workflow_repo=workflow_repo,
        execution_repo=_InMemoryExecutionRepo(),
        agent_repo=agent_repo,
        llm_provider=default_provider,
    )

    result = engine.run_workflow("wf-inherit", parameters={"input": "test"})
    assert result.status == ExecutionStatus.COMPLETED
    assert len(default_provider.requests) == 1
    assert default_provider.requests[0].model == "gemini-3.5-flash-lite"


def test_workflow_step_inherits_explicit_agent_provider_and_model():
    """Explicit per-agent provider and model override the global default provider."""
    now = now_utc()
    workflow = WorkflowResponse(
        id="wf-explicit",
        name="Explicit Agent Provider",
        steps=[
            WorkflowStep(
                step_id="step_1",
                name="Coding Step",
                agent_id="agt-freeai-1",
                order=1,
                config={"execution_mode": "llm", "prompt": "Write code."},
            )
        ],
        created_at=now,
        updated_at=now,
    )

    mock_agent = MagicMock()
    mock_agent.provider = "freeai"
    mock_agent.model = "auto/coding:free"
    mock_agent.temperature = 0.2
    mock_agent.max_tokens = 4096
    mock_agent.system_prompt = "You are a coder."

    workflow_repo = MagicMock()
    workflow_repo.get_workflow_by_id.return_value = workflow
    agent_repo = MagicMock()
    agent_repo.get_agent_by_id.return_value = mock_agent

    default_provider = _RecordingLLMProvider(["should not be used"])
    explicit_provider = _RecordingLLMProvider(["FreeAI code output"])
    explicit_provider.provider_name = "freeai"

    engine = ExecutionEngine(
        workflow_repo=workflow_repo,
        execution_repo=_InMemoryExecutionRepo(),
        agent_repo=agent_repo,
        llm_provider=default_provider,
    )

    with patch("app.services.llm_provider.get_llm_provider", return_value=explicit_provider) as mock_get:
        result = engine.run_workflow("wf-explicit", parameters={"input": "Write hello world"})

    assert result.status == ExecutionStatus.COMPLETED
    mock_get.assert_called_once_with("freeai")
    assert len(default_provider.requests) == 0
    assert len(explicit_provider.requests) == 1
    assert explicit_provider.requests[0].model == "auto/coding:free"
