"""Focused tests for Phase 3 Step 2: LangGraphOrchestrator."""

import unittest

from app.models.workflow import (
    ConditionOperator,
    TransitionCondition,
    WorkflowStep,
    WorkflowTransition,
)
from app.services.langgraph_orchestrator import (
    InvalidTransitionError,
    LangGraphOrchestrator,
    MaxHopsExceededError,
    RetryableStepError,
)


def _make_step(step_id: str, name: str, order: int) -> WorkflowStep:
    return WorkflowStep(step_id=step_id, name=name, order=order)


def test_linear_workflow_executes_in_order_and_passes_outputs() -> None:
    # Provide steps out of order to verify sorting by `order`
    steps = [
        _make_step("step-b", "Second Step", order=1),
        _make_step("step-a", "First Step", order=0),
        _make_step("step-c", "Third Step", order=2),
    ]
    execution_log = []

    def fake_executor(step, parameters, previous_outputs):
        execution_log.append((step.step_id, dict(previous_outputs)))
        return {
            "step": step.step_id,
            "seen_previous": list(previous_outputs.keys()),
            "param": parameters.get("depth"),
        }

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=fake_executor)
    result = orchestrator.invoke(
        workflow_id="wf-1",
        execution_id="exec-1",
        parameters={"depth": 4000},
    )

    assert [entry[0] for entry in execution_log] == ["step-a", "step-b", "step-c"]
    assert execution_log[0][1] == {}
    assert "step-a" in execution_log[1][1]
    assert "step-a" in execution_log[2][1] and "step-b" in execution_log[2][1]

    assert result["workflow_id"] == "wf-1"
    assert result["execution_id"] == "exec-1"
    assert result["current_step_id"] == "step-c"
    assert result["error"] is None
    assert set(result["step_outputs"].keys()) == {"step-a", "step-b", "step-c"}
    assert result["step_outputs"]["step-c"]["seen_previous"] == ["step-a", "step-b"]


def test_empty_workflow_handling_is_safe() -> None:
    called = False

    def fake_executor(step, parameters, previous_outputs):
        nonlocal called
        called = True
        return {}

    orchestrator = LangGraphOrchestrator(steps=[], step_executor=fake_executor)
    result = orchestrator.invoke(
        workflow_id="wf-empty",
        execution_id="exec-empty",
        parameters={"x": 1},
    )

    assert called is False
    assert result["workflow_id"] == "wf-empty"
    assert result["execution_id"] == "exec-empty"
    assert result["step_outputs"] == {}
    assert result["current_step_id"] is None
    assert result["error"] is None


def test_error_propagates_without_marking_failed_step_successful() -> None:
    steps = [
        _make_step("step-1", "Step One", order=0),
        _make_step("step-2", "Step Two", order=1),
        _make_step("step-3", "Step Three", order=2),
    ]
    executed = []

    def failing_executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        if step.step_id == "step-2":
            raise RuntimeError("Simulated step-2 failure")
        return {"ok": True}

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=failing_executor)

    try:
        orchestrator.invoke(workflow_id="wf-err", execution_id="exec-err")
        raise AssertionError("Expected RuntimeError was not raised")
    except RuntimeError as exc:
        assert "Simulated step-2 failure" in str(exc)

    assert executed == ["step-1", "step-2"]


def test_unqualified_and_qualified_routing_selects_correct_branch() -> None:
    steps = [
        WorkflowStep(
            step_id="triage",
            name="Triage",
            order=0,
            transitions=[
                WorkflowTransition(
                    target_step_id="deep-scan",
                    condition=TransitionCondition(
                        field="severity",
                        operator=ConditionOperator.EQUALS,
                        value="high",
                    ),
                ),
                WorkflowTransition(
                    target_step_id="quick-log",
                    condition=TransitionCondition(
                        field="parameters.mode",
                        operator=ConditionOperator.EQUALS,
                        value="audit",
                    ),
                ),
            ],
        ),
        WorkflowStep(
            step_id="deep-scan",
            name="Deep Scan",
            order=1,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
        WorkflowStep(
            step_id="quick-log",
            name="Quick Log",
            order=2,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
    ]
    executed = []

    def executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        if step.step_id == "triage":
            return {"severity": parameters.get("severity", "low")}
        return {"done": True}

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=executor)

    # Unqualified match: severity == "high" -> deep-scan
    res_high = orchestrator.invoke("wf-branch", "exec-1", {"severity": "high"})
    assert executed == ["triage", "deep-scan"]
    assert res_high["current_step_id"] == "deep-scan"

    # Qualified match: parameters.mode == "audit" -> quick-log
    executed.clear()
    res_audit = orchestrator.invoke("wf-branch", "exec-2", {"severity": "low", "mode": "audit"})
    assert executed == ["triage", "quick-log"]
    assert res_audit["current_step_id"] == "quick-log"


def test_previous_step_output_available_during_routing() -> None:
    steps = [
        WorkflowStep(step_id="ingest", name="Ingest", order=0),
        WorkflowStep(
            step_id="evaluate",
            name="Evaluate",
            order=1,
            transitions=[
                WorkflowTransition(
                    target_step_id="alert",
                    condition=TransitionCondition(
                        field="step_outputs.ingest.anomaly_score",
                        operator=ConditionOperator.GREATER_THAN,
                        value=0.8,
                    ),
                ),
            ],
            default_next_step_id="archive",
        ),
        WorkflowStep(
            step_id="alert",
            name="Alert",
            order=2,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
        WorkflowStep(
            step_id="archive",
            name="Archive",
            order=3,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
    ]
    executed = []

    def executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        if step.step_id == "ingest":
            return {"anomaly_score": 0.95}
        return {"ok": True}

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=executor)
    result = orchestrator.invoke("wf-prev", "exec-prev")

    assert executed == ["ingest", "evaluate", "alert"]
    assert result["current_step_id"] == "alert"


def test_unmatched_condition_uses_safe_default_end() -> None:
    steps = [
        WorkflowStep(
            step_id="check",
            name="Check",
            order=0,
            transitions=[
                WorkflowTransition(
                    target_step_id="followup",
                    condition=TransitionCondition(
                        field="status",
                        operator=ConditionOperator.EQUALS,
                        value="retry",
                    ),
                )
            ],
        ),
        WorkflowStep(step_id="followup", name="Followup", order=1),
    ]
    executed = []

    def executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        return {"status": "ok"}

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=executor)
    result = orchestrator.invoke("wf-unmatched", "exec-unmatched")

    assert executed == ["check"]
    assert result["current_step_id"] == "check"
    assert result["error"] is None


def test_invalid_transition_destination_raises_error() -> None:
    steps = [
        WorkflowStep(
            step_id="start",
            name="Start",
            order=0,
            transitions=[
                WorkflowTransition(
                    target_step_id="nonexistent-step",
                    condition=TransitionCondition(
                        field="go",
                        operator=ConditionOperator.TRUTHY,
                    ),
                )
            ],
        )
    ]

    try:
        LangGraphOrchestrator(steps=steps, step_executor=lambda s, p, o: {})
        raise AssertionError("Expected InvalidTransitionError was not raised")
    except InvalidTransitionError as exc:
        assert "nonexistent-step" in str(exc)


def test_cyclic_workflow_raises_max_hops_exceeded_error() -> None:
    steps = [
        WorkflowStep(
            step_id="ping",
            name="Ping",
            order=0,
            transitions=[WorkflowTransition(target_step_id="pong")],
        ),
        WorkflowStep(
            step_id="pong",
            name="Pong",
            order=1,
            transitions=[WorkflowTransition(target_step_id="ping")],
        ),
    ]
    executed = []

    def executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        return {"count": len(executed)}

    orchestrator = LangGraphOrchestrator(steps=steps, step_executor=executor, max_hops=4)

    try:
        orchestrator.invoke("wf-cycle", "exec-cycle")
        raise AssertionError("Expected MaxHopsExceededError was not raised")
    except MaxHopsExceededError as exc:
        assert "maximum hop limit of 4" in str(exc)

    assert len(executed) == 4


def test_linear_workflow_enforces_max_hops() -> None:
    steps = [
        _make_step("s1", "Step 1", order=0),
        _make_step("s2", "Step 2", order=1),
        _make_step("s3", "Step 3", order=2),
    ]
    executed = []

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=lambda s, p, o: executed.append(s.step_id) or {},
        max_hops=2,
    )

    try:
        orchestrator.invoke("wf-linear-limit", "exec-linear-limit")
        raise AssertionError("Expected MaxHopsExceededError was not raised")
    except MaxHopsExceededError:
        pass

    assert executed == ["s1", "s2"]


def test_step_fails_once_and_succeeds_on_retry() -> None:
    steps = [
        _make_step("step-1", "Step 1", order=0),
        _make_step("step-2", "Step 2", order=1),
    ]
    attempts = {"step-1": 0, "step-2": 0}

    def flaky_executor(step, parameters, previous_outputs):
        attempts[step.step_id] += 1
        if step.step_id == "step-1" and attempts["step-1"] == 1:
            raise RetryableStepError("Transient network blip")
        return {"ok": True, "attempt": attempts[step.step_id]}

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=flaky_executor,
        max_retries=2,
    )
    result = orchestrator.invoke("wf-retry-ok", "exec-retry-ok")

    assert attempts == {"step-1": 2, "step-2": 1}
    assert result["current_step_id"] == "step-2"
    assert result["error"] is None
    assert result["retry_counts"] == {"step-1": 1}
    assert result["step_outputs"]["step-1"] == {"ok": True, "attempt": 2}
    assert result["step_outputs"]["step-2"] == {"ok": True, "attempt": 1}


def test_step_fails_until_retries_exhausted_preserves_error() -> None:
    steps = [
        _make_step("step-1", "Step 1", order=0),
        _make_step("step-2", "Step 2", order=1),
    ]
    executed = []

    def always_transient_fail(step, parameters, previous_outputs):
        executed.append(step.step_id)
        if step.step_id == "step-1":
            raise RetryableStepError("Persistent upstream timeout")
        return {"ok": True}

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=always_transient_fail,
        max_retries=2,
    )

    try:
        orchestrator.invoke("wf-retry-exhausted", "exec-retry-exhausted")
        raise AssertionError("Expected RetryableStepError was not raised")
    except RetryableStepError as exc:
        assert "Persistent upstream timeout" in str(exc)

    # 1 initial attempt + 2 retries = 3 attempts; step-2 must never execute
    assert executed == ["step-1", "step-1", "step-1"]


def test_non_retryable_error_fails_immediately() -> None:
    steps = [
        _make_step("step-1", "Step 1", order=0),
        _make_step("step-2", "Step 2", order=1),
    ]
    executed = []

    def non_retryable_executor(step, parameters, previous_outputs):
        executed.append(step.step_id)
        raise ValueError("Invalid configuration")

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=non_retryable_executor,
        max_retries=3,
    )

    try:
        orchestrator.invoke("wf-non-retryable", "exec-non-retryable")
        raise AssertionError("Expected ValueError was not raised")
    except ValueError as exc:
        assert "Invalid configuration" in str(exc)

    assert executed == ["step-1"]


def test_retry_compatible_with_conditional_branching() -> None:
    steps = [
        WorkflowStep(
            step_id="triage",
            name="Triage",
            order=0,
            transitions=[
                WorkflowTransition(
                    target_step_id="escalate",
                    condition=TransitionCondition(
                        field="severity",
                        operator=ConditionOperator.EQUALS,
                        value="high",
                    ),
                ),
            ],
            default_next_step_id="normal",
        ),
        WorkflowStep(
            step_id="escalate",
            name="Escalate",
            order=1,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
        WorkflowStep(
            step_id="normal",
            name="Normal",
            order=2,
            transitions=[WorkflowTransition(target_step_id=None)],
        ),
    ]
    attempts = {"triage": 0, "escalate": 0, "normal": 0}

    def executor(step, parameters, previous_outputs):
        attempts[step.step_id] += 1
        if step.step_id == "triage" and attempts["triage"] == 1:
            raise RetryableStepError("Temporary triage failure")
        if step.step_id == "triage":
            return {"severity": "high"}
        return {"handled": step.step_id}

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=executor,
        max_retries=1,
    )
    result = orchestrator.invoke("wf-branch-retry", "exec-branch-retry")

    assert attempts == {"triage": 2, "escalate": 1, "normal": 0}
    assert result["current_step_id"] == "escalate"
    assert result["retry_counts"] == {"triage": 1}


def test_max_hops_protection_intact_with_retries_enabled() -> None:
    steps = [
        WorkflowStep(
            step_id="loop-a",
            name="Loop A",
            order=0,
            transitions=[WorkflowTransition(target_step_id="loop-b")],
        ),
        WorkflowStep(
            step_id="loop-b",
            name="Loop B",
            order=1,
            transitions=[WorkflowTransition(target_step_id="loop-a")],
        ),
    ]
    executed = []

    orchestrator = LangGraphOrchestrator(
        steps=steps,
        step_executor=lambda s, p, o: executed.append(s.step_id) or {},
        max_hops=3,
        max_retries=2,
    )

    try:
        orchestrator.invoke("wf-hops-retry", "exec-hops-retry")
        raise AssertionError("Expected MaxHopsExceededError was not raised")
    except MaxHopsExceededError as exc:
        assert "maximum hop limit of 3" in str(exc)

    assert len(executed) == 3
