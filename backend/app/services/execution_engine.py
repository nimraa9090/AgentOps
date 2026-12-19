"""
Workflow Execution Engine for AgentOps — Abyssal Intelligence.

Provides a deterministic, extensible execution engine that:
- Validates and loads a workflow via WorkflowRepository
- Creates and tracks an Execution record via ExecutionRepository
- Executes workflow steps in defined order
- Records step-level and execution-level statuses, outputs, errors, and UTC timestamps
"""

import json
import logging
from typing import Any, Callable, Dict, List, Optional

from app.config import settings
from app.models.common import now_utc
from app.models.execution import (
    ExecutionCreate,
    ExecutionResponse,
    ExecutionStatus,
    ExecutionStep,
    ExecutionUpdate,
)
from app.models.workflow import WorkflowResponse, WorkflowStep
from app.repositories.agent_repository import AgentRepository
from app.repositories.execution_repository import (
    ExecutionRepository,
    ExecutionRepositoryError,
)
from app.repositories.workflow_repository import (
    InvalidWorkflowIdError,
    WorkflowRepository,
    WorkflowRepositoryError,
)
from app.services.langgraph_orchestrator import (
    LangGraphOrchestrator,
    RetryableStepError,
)
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMMessage,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
)
from app.models.monitoring import LogLevel
from app.services.monitoring_service import MonitoringService, classify_error

logger = logging.getLogger("agentops.services.execution_engine")

StepExecutor = Callable[
    [WorkflowStep, Optional[Dict[str, Any]], Dict[str, Any]],
    Dict[str, Any],
]


class ExecutionEngineError(Exception):
    """Base exception for workflow execution engine errors."""
    pass


class WorkflowNotFoundError(ExecutionEngineError):
    """Raised when the target workflow does not exist."""
    pass


class InvalidWorkflowError(ExecutionEngineError):
    """Raised when the workflow ID is invalid or the workflow has no executable steps."""
    pass


def default_step_executor(
    step: WorkflowStep,
    parameters: Optional[Dict[str, Any]],
    previous_outputs: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Deterministic step executor for Phase 2.3 Step 4.
    Extensible placeholder until LangGraph / real agent invocation is integrated.
    """
    config = step.config or {}
    if config.get("simulate_failure") is True:
        error_msg = config.get("error_message") or f"Simulated failure in step '{step.step_id}'."
        raise RuntimeError(str(error_msg))

    return {
        "stepId": step.step_id,
        "name": step.name,
        "agentId": step.agent_id,
        "status": "completed",
        "message": f"Executed step '{step.name}' deterministically.",
        "inputParameters": parameters or {},
        "previousStepCount": len(previous_outputs),
    }


class ExecutionEngine:
    """
    Orchestrates sequential execution of workflow steps using existing repositories.
    """

    def __init__(
        self,
        workflow_repo: WorkflowRepository,
        execution_repo: ExecutionRepository,
        step_executor: Optional[StepExecutor] = None,
        agent_repo: Optional[AgentRepository] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
        max_hops: int = 100,
        max_retries: int = 0,
        monitoring_service: Optional[MonitoringService] = None,
    ):
        self.workflow_repo = workflow_repo
        self.execution_repo = execution_repo
        self.agent_repo = agent_repo
        self.llm_provider = llm_provider
        self.step_executor = step_executor or self._execute_step
        self.max_hops = max_hops
        self.max_retries = max_retries
        self.monitoring_service = monitoring_service

    @staticmethod
    def _is_llm_step(step: WorkflowStep) -> bool:
        config = step.config or {}
        return (
            config.get("execution_mode") == "llm"
            or config.get("use_llm") is True
            or config.get("llm") is True
        )

    def _execute_step(
        self,
        step: WorkflowStep,
        parameters: Optional[Dict[str, Any]],
        previous_outputs: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not self._is_llm_step(step):
            return default_step_executor(step, parameters, previous_outputs)

        config = step.config or {}
        provider_name: Optional[str] = config.get("provider")
        model: Optional[str] = config.get("model")
        temperature: float = float(config.get("temperature", 0.7))
        max_tokens: int = int(config.get("max_tokens", 4096))
        system_prompt: Optional[str] = config.get("system_prompt")

        if step.agent_id and self.agent_repo is not None:
            agent = self.agent_repo.get_agent_by_id(step.agent_id)
            if agent is not None:
                provider_name = provider_name or getattr(agent, "provider", None)
                model = model or agent.model
                temperature = config.get("temperature", agent.temperature)
                max_tokens = config.get("max_tokens", agent.max_tokens)
                system_prompt = system_prompt or agent.system_prompt

        active_provider = self.llm_provider
        if provider_name and provider_name.strip():
            from app.services.llm_provider import get_llm_provider
            active_provider = get_llm_provider(provider_name.strip())

        if active_provider is None:
            raise RuntimeError(
                "No LLM provider is configured for LLM step execution. "
                "Set LLM_PROVIDER and its API key, or configure a provider on the agent/step."
            )

        if getattr(active_provider, "provider_name", None) == "gemini":
            if not model or not str(model).strip().lower().startswith("gemini-"):
                model = settings.GEMINI_MODEL

        messages: List[LLMMessage] = []
        if system_prompt and system_prompt.strip():
            messages.append(LLMMessage(role="system", content=system_prompt.strip()))

        if parameters:
            if isinstance(parameters, dict) and any(
                k in parameters for k in ("input", "prompt", "query", "task")
            ):
                base_input = (
                    parameters.get("input")
                    or parameters.get("prompt")
                    or parameters.get("query")
                    or parameters.get("task")
                )
            else:
                base_input = json.dumps(parameters)
            if config.get("prompt"):
                user_prompt = f"{config['prompt']}\n\nInput:\n{base_input}"
            else:
                user_prompt = str(base_input)
        else:
            user_prompt = (
                config.get("prompt")
                or step.description
                or f"Execute step '{step.name}'."
            )

        if previous_outputs:
            context_sections: List[str] = []
            for prev_step_id, prev_output in previous_outputs.items():
                if isinstance(prev_output, dict):
                    step_label = prev_output.get("name") or prev_step_id
                    content = (
                        prev_output.get("response")
                        if prev_output.get("response") is not None
                        else prev_output.get("message")
                    )
                    if content is None:
                        content = json.dumps(prev_output)
                else:
                    step_label = prev_step_id
                    content = str(prev_output)
                context_sections.append(f"[{step_label} ({prev_step_id})]\n{content}")
            previous_context = "\n\n".join(context_sections)
            user_prompt = f"{user_prompt}\n\nPrevious Step Outputs:\n{previous_context}"

        messages.append(LLMMessage(role="user", content=str(user_prompt)))

        llm_response = active_provider.generate(
            LLMRequest(
                messages=messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        )

        return {
            "stepId": step.step_id,
            "name": step.name,
            "agentId": step.agent_id,
            "status": "completed",
            "response": llm_response.content,
            "provider": llm_response.provider,
            "model": llm_response.model,
            "latencyMs": llm_response.latency_ms,
            "tokenUsage": llm_response.usage.model_dump() if llm_response.usage else None,
        }

    def _load_and_validate_workflow(self, workflow_id: str) -> WorkflowResponse:
        if not workflow_id or not isinstance(workflow_id, str) or not workflow_id.strip():
            raise InvalidWorkflowError("Workflow ID must be a non-empty string.")

        clean_id = workflow_id.strip()
        try:
            workflow = self.workflow_repo.get_workflow_by_id(clean_id)
        except InvalidWorkflowIdError as exc:
            raise InvalidWorkflowError(f"Invalid workflow ID '{clean_id}'.") from exc
        except WorkflowRepositoryError as exc:
            logger.error("Repository error loading workflow '%s': %s", clean_id, str(exc))
            raise ExecutionEngineError("Database error occurred while loading workflow.") from exc

        if workflow is None:
            raise WorkflowNotFoundError(f"Workflow with ID '{clean_id}' was not found.")

        if not workflow.steps:
            raise InvalidWorkflowError(f"Workflow '{clean_id}' has no steps to execute.")

        return workflow

    def run_workflow(
        self,
        workflow_id: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> ExecutionResponse:
        """
        Validates the workflow, creates an Execution record, runs steps in order,
        and updates execution state to COMPLETED or FAILED.
        """
        workflow = self._load_and_validate_workflow(workflow_id)
        sorted_steps = sorted(workflow.steps, key=lambda s: s.order)

        # Create initial PENDING execution record
        try:
            execution = self.execution_repo.create_execution(
                ExecutionCreate(workflow_id=workflow.id, parameters=parameters)
            )
        except ExecutionRepositoryError as exc:
            logger.error("Failed to create execution for workflow '%s': %s", workflow.id, str(exc))
            raise ExecutionEngineError("Database error occurred while creating execution.") from exc

        execution_steps: List[ExecutionStep] = [
            ExecutionStep(
                step_id=step.step_id,
                name=step.name,
                agent_id=step.agent_id,
                order=step.order,
                status=ExecutionStatus.PENDING,
            )
            for step in sorted_steps
        ]

        started_at = now_utc()
        try:
            updated = self.execution_repo.update_execution(
                execution.id,
                ExecutionUpdate(
                    status=ExecutionStatus.RUNNING,
                    started_at=started_at,
                    steps=execution_steps,
                ),
            )
            if updated is not None:
                execution = updated
        except ExecutionRepositoryError as exc:
            logger.error("Failed to mark execution '%s' as running: %s", execution.id, str(exc))
            raise ExecutionEngineError("Database error occurred while starting execution.") from exc

        if self.monitoring_service is not None:
            self.monitoring_service.record_log(
                execution_id=execution.id,
                workflow_id=workflow.id,
                event="execution_started",
                message=f"Execution '{execution.id}' started for workflow '{workflow.id}' ({len(execution_steps)} steps).",
                level=LogLevel.INFO,
            )

        step_state_map: Dict[str, ExecutionStep] = {
            s.step_id: s for s in execution_steps
        }

        def _tracked_step_executor(
            step: WorkflowStep,
            step_parameters: Optional[Dict[str, Any]],
            previous_outputs: Dict[str, Any],
        ) -> Dict[str, Any]:
            nonlocal execution
            step_state = step_state_map[step.step_id]
            if step_state.status == ExecutionStatus.FAILED:
                step_state.retry_count += 1
                if self.monitoring_service is not None:
                    self.monitoring_service.record_log(
                        execution_id=execution.id,
                        workflow_id=workflow.id,
                        step_id=step.step_id,
                        event="step_retried",
                        message=f"Retrying step '{step.name}' (attempt #{step_state.retry_count + 1}).",
                        level=LogLevel.WARNING,
                    )
            step_state.status = ExecutionStatus.RUNNING
            step_state.started_at = step_state.started_at or now_utc()
            step_state.input_data = step_parameters

            try:
                output = self.step_executor(step, step_parameters, previous_outputs)
            except Exception as exc:
                step_state.status = ExecutionStatus.FAILED
                step_state.completed_at = now_utc()
                step_state.error = str(exc)
                if self.monitoring_service is not None:
                    self.monitoring_service.record_log(
                        execution_id=execution.id,
                        workflow_id=workflow.id,
                        step_id=step.step_id,
                        event="step_failed",
                        message=f"Step '{step.name}' failed.",
                        level=LogLevel.ERROR,
                        error_details=str(exc),
                        error_category=classify_error(exc),
                    )
                raise

            step_state.status = ExecutionStatus.COMPLETED
            step_state.completed_at = now_utc()
            step_state.output_data = output
            step_state.error = None

            if self.monitoring_service is not None:
                self.monitoring_service.record_log(
                    execution_id=execution.id,
                    workflow_id=workflow.id,
                    step_id=step.step_id,
                    event="step_completed",
                    message=f"Step '{step.name}' completed.",
                    level=LogLevel.INFO,
                )
                usage_data = output.get("usage") or output.get("tokenUsage") if isinstance(output, dict) else None
                if isinstance(usage_data, dict):
                    usage = usage_data
                    self.monitoring_service.record_token_usage(
                        execution_id=execution.id,
                        workflow_id=workflow.id,
                        step_id=step.step_id,
                        provider=str(output.get("provider") or "unknown"),
                        model=str(output.get("model") or "unknown"),
                        prompt_tokens=int(usage.get("prompt_tokens") or 0),
                        completion_tokens=int(usage.get("completion_tokens") or 0),
                        total_tokens=int(usage.get("total_tokens") or 0),
                    )

            try:
                updated_step_exec = self.execution_repo.update_execution(
                    execution.id,
                    ExecutionUpdate(steps=execution_steps),
                )
                if updated_step_exec is not None:
                    execution = updated_step_exec
            except ExecutionRepositoryError as exc:
                logger.error(
                    "Repository error updating step '%s' in execution '%s': %s",
                    step.step_id,
                    execution.id,
                    str(exc),
                )
                raise ExecutionEngineError(
                    "Database error occurred while recording step progress."
                ) from exc

            return output

        try:
            orchestrator = LangGraphOrchestrator(
                steps=sorted_steps,
                step_executor=_tracked_step_executor,
                max_hops=self.max_hops,
                max_retries=self.max_retries,
                retryable_exceptions=(
                    RetryableStepError,
                    LLMRateLimitError,
                    LLMTimeoutError,
                ),
            )
            orchestrator.invoke(
                workflow_id=workflow.id,
                execution_id=execution.id,
                parameters=parameters,
            )
        except ExecutionEngineError:
            raise
        except Exception as exc:
            failed_step = next(
                (s for s in execution_steps if s.status == ExecutionStatus.FAILED),
                None,
            )
            error_message = (
                f"Step '{failed_step.step_id}' failed: {str(exc)}"
                if failed_step is not None
                else str(exc)
            )
            logger.warning(
                "Execution '%s' failed%s: %s",
                execution.id,
                f" at step '{failed_step.step_id}'" if failed_step is not None else "",
                str(exc),
            )
            if self.monitoring_service is not None:
                self.monitoring_service.record_log(
                    execution_id=execution.id,
                    workflow_id=workflow.id,
                    step_id=failed_step.step_id if failed_step is not None else None,
                    event="execution_failed",
                    message=f"Execution '{execution.id}' failed.",
                    level=LogLevel.ERROR,
                    error_details=error_message,
                    error_category=classify_error(exc),
                )

            try:
                failed_exec = self.execution_repo.update_execution(
                    execution.id,
                    ExecutionUpdate(
                        status=ExecutionStatus.FAILED,
                        completed_at=now_utc(),
                        steps=execution_steps,
                        error=error_message,
                    ),
                )
                if failed_exec is not None:
                    return failed_exec
            except ExecutionRepositoryError as repo_exc:
                logger.error(
                    "Failed to mark execution '%s' as failed: %s",
                    execution.id,
                    str(repo_exc),
                )
                raise ExecutionEngineError(
                    "Database error occurred while recording execution failure."
                ) from repo_exc

            return execution

        # All steps completed
        try:
            completed_exec = self.execution_repo.update_execution(
                execution.id,
                ExecutionUpdate(
                    status=ExecutionStatus.COMPLETED,
                    completed_at=now_utc(),
                    steps=execution_steps,
                ),
            )
            if self.monitoring_service is not None:
                self.monitoring_service.record_log(
                    execution_id=execution.id,
                    workflow_id=workflow.id,
                    event="execution_completed",
                    message=f"Execution '{execution.id}' completed successfully.",
                    level=LogLevel.INFO,
                )
            return completed_exec if completed_exec is not None else execution
        except ExecutionRepositoryError as exc:
            logger.error("Failed to mark execution '%s' as completed: %s", execution.id, str(exc))
            raise ExecutionEngineError("Database error occurred while completing execution.") from exc
