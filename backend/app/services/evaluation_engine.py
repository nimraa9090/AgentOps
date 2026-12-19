
"""
Evaluation Engine for AgentOps — Abyssal Intelligence (Phase 5).
Runs evaluation datasets against existing workflows (via ExecutionEngine + LangGraph)
or individual agents, computes deterministic + LLM-as-a-Judge scores, and persists
all run and case-level results to MongoDB.
"""

import logging
import time
from typing import Any, Dict, List, Optional

from app.models.common import now_utc
from app.models.evaluation import (
    CaseStatus,
    EvaluationCaseResult,
    EvaluationRunCreate,
    EvaluationRunResponse,
    EvaluationStatus,
    JudgeFeedback,
)
from app.models.execution import ExecutionStatus
from app.repositories.agent_repository import AgentRepository
from app.repositories.evaluation_repository import EvaluationRepository
from app.services.execution_engine import ExecutionEngine
from app.services.llm_judge import LLMJudge
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMMessage,
    LLMRequest,
    OpenAIProvider,
    get_llm_provider,
)
from app.services.scoring_engine import compute_case_scores, normalize_text

logger = logging.getLogger("agentops.services.evaluation_engine")


class EvaluationEngineError(Exception):
    """Base exception for evaluation engine errors."""
    pass


class DatasetNotFoundError(EvaluationEngineError):
    """Raised when the target evaluation dataset does not exist."""
    pass


class EvaluationEngine:
    """Orchestrates dataset evaluation runs against workflows or agents."""

    def __init__(
        self,
        eval_repo: EvaluationRepository,
        execution_engine: Optional[ExecutionEngine] = None,
        agent_repo: Optional[AgentRepository] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
        judge: Optional[LLMJudge] = None,
    ):
        self.eval_repo = eval_repo
        self.execution_engine = execution_engine
        self.agent_repo = agent_repo
        self.llm_provider = llm_provider or get_llm_provider()
        self.judge = judge or LLMJudge(llm_provider=self.llm_provider)

    def run_evaluation(self, request: EvaluationRunCreate) -> EvaluationRunResponse:
        """
        Execute an evaluation run synchronously over all test cases in the dataset.
        Individual case failures are recorded without aborting the remaining cases.
        """
        if not request.workflow_id and not request.agent_id:
            raise EvaluationEngineError(
                "Either 'workflow_id' or 'agent_id' must be provided."
            )

        dataset = self.eval_repo.get_dataset(request.dataset_id)
        if dataset is None:
            raise DatasetNotFoundError(
                f"Dataset '{request.dataset_id}' not found."
            )

        now = now_utc()
        total_cases = len(dataset.test_cases)

        run_doc: Dict[str, Any] = {
            "name": request.name or f"Eval: {dataset.name}",
            "dataset_id": dataset.id or request.dataset_id,
            "dataset_name": dataset.name,
            "workflow_id": request.workflow_id,
            "agent_id": request.agent_id,
            "scoring_method": request.scoring_method.value,
            "pass_threshold": request.pass_threshold,
            "use_llm_judge": request.use_llm_judge,
            "status": EvaluationStatus.RUNNING.value,
            "total_cases": total_cases,
            "completed_cases": 0,
            "passed_cases": 0,
            "failed_cases": 0,
            "error_cases": 0,
            "overall_score": None,
            "pass_rate": None,
            "started_at": now,
            "completed_at": None,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }

        run = self.eval_repo.create_run(run_doc)
        evaluation_id = run.id or ""

        passed_cases = 0
        failed_cases = 0
        error_cases = 0
        completed_cases = 0
        case_scores: List[float] = []

        for tc in dataset.test_cases:
            case_start = time.perf_counter()
            execution_id: Optional[str] = None
            actual_output: Any = None
            case_error: Optional[str] = None
            execution_succeeded = False

            try:
                if request.workflow_id:
                    if self.execution_engine is None:
                        raise EvaluationEngineError(
                            "ExecutionEngine is not configured for workflow evaluation."
                        )

                    params = (
                        tc.input
                        if isinstance(tc.input, dict)
                        else {"input": tc.input}
                    )

                    execution = self.execution_engine.run_workflow(
                        workflow_id=request.workflow_id,
                        parameters=params,
                    )

                    execution_id = execution.id

                    # ExecutionResponse stores results in step.output_data,
                    # not in an execution.output attribute.
                    if execution.steps:
                        successful_steps = [
                            step
                            for step in execution.steps
                            if step.status == ExecutionStatus.COMPLETED
                        ]

                        raw_output = (
                            successful_steps[-1].output_data
                            if successful_steps
                            else None
                        )
                        if (
                            isinstance(raw_output, dict)
                            and not isinstance(tc.expected_output, dict)
                        ):
                            extracted = None
                            for key in ("response", "output", "result", "content", "text", "answer"):
                                if key in raw_output and raw_output[key] is not None:
                                    extracted = raw_output[key]
                                    break
                            actual_output = extracted if extracted is not None else raw_output
                        else:
                            actual_output = raw_output
                    else:
                        actual_output = None

                    execution_succeeded = (
                        execution.status == ExecutionStatus.COMPLETED
                    )

                    if not execution_succeeded:
                        case_error = (
                            execution.error
                            or (
                                "Workflow execution ended with status "
                                f"'{execution.status.value}'."
                            )
                        )

                else:
                    actual_output = self._run_agent_case(
                        request.agent_id or "",
                        tc.input,
                    )
                    execution_succeeded = True

            except Exception as exc:
                logger.warning(
                    "Case '%s' failed during execution: %s",
                    tc.id,
                    exc,
                )
                case_error = str(exc)
                execution_succeeded = False

            judge_feedback: Optional[JudgeFeedback] = None
            judge_score: Optional[float] = None

            if request.use_llm_judge and execution_succeeded:
                judge_feedback = self.judge.evaluate(
                    input_data=tc.input,
                    expected_output=tc.expected_output,
                    actual_output=actual_output,
                    criteria=tc.criteria,
                    model=request.judge_model,
                )
                judge_score = judge_feedback.score

            scores = compute_case_scores(
                method=request.scoring_method,
                expected=tc.expected_output,
                actual=actual_output,
                criteria=tc.criteria,
                execution_succeeded=execution_succeeded,
                judge_score=judge_score,
            )

            duration_ms = round(
                (time.perf_counter() - case_start) * 1000.0,
                2,
            )

            if not execution_succeeded:
                case_status = CaseStatus.ERROR
                passed = False
                error_cases += 1

            elif (
                scores.overall_score is not None
                and scores.overall_score >= request.pass_threshold
            ):
                case_status = CaseStatus.PASSED
                passed = True
                passed_cases += 1

            else:
                case_status = CaseStatus.FAILED
                passed = False
                failed_cases += 1

            completed_cases += 1

            if scores.overall_score is not None:
                case_scores.append(scores.overall_score)

            case_result = EvaluationCaseResult(
                evaluation_id=evaluation_id,
                case_id=tc.id,
                input=tc.input,
                expected_output=tc.expected_output,
                actual_output=actual_output,
                criteria=tc.criteria,
                status=case_status,
                passed=passed,
                execution_id=execution_id,
                scores=scores,
                judge_feedback=judge_feedback,
                error=case_error,
                duration_ms=duration_ms,
                created_at=now_utc(),
            )

            self.eval_repo.create_case_result(case_result)

        overall_score = (
            round(sum(case_scores) / len(case_scores), 2)
            if case_scores
            else None
        )

        pass_rate = (
            round((passed_cases / total_cases) * 100.0, 2)
            if total_cases > 0
            else None
        )

        if total_cases > 0 and error_cases == total_cases:
            final_status = EvaluationStatus.FAILED
        elif error_cases > 0:
            final_status = EvaluationStatus.PARTIAL
        else:
            final_status = EvaluationStatus.COMPLETED

        updated = self.eval_repo.update_run(
            evaluation_id,
            {
                "status": final_status.value,
                "completed_cases": completed_cases,
                "passed_cases": passed_cases,
                "failed_cases": failed_cases,
                "error_cases": error_cases,
                "overall_score": overall_score,
                "pass_rate": pass_rate,
                "completed_at": now_utc(),
            },
        )

        return updated or run

    def _run_agent_case(self, agent_id: str, case_input: Any) -> str:
        """Execute a single test case directly against an agent using the LLM provider."""
        system_prompt = "You are a helpful AI agent."
        model: Optional[str] = None

        if self.agent_repo is not None:
            agent = self.agent_repo.get_by_id(agent_id)

            if agent is not None:
                if getattr(agent, "system_prompt", None):
                    system_prompt = agent.system_prompt
                elif getattr(agent, "description", None):
                    system_prompt = f"You are {agent.name}. {agent.description}"

                if getattr(agent, "model", None):
                    model = agent.model

        req = LLMRequest(
            messages=[
                LLMMessage(role="system", content=system_prompt),
                LLMMessage(
                    role="user",
                    content=normalize_text(case_input),
                ),
            ],
            model=model,
        )

        resp = self.llm_provider.generate(req)
        return resp.content
