"""
LangGraph-based linear workflow orchestrator for AgentOps — Abyssal Intelligence.

Phase 3 Step 2:
- Defines serializable ExecutionGraphState
- Builds a linear LangGraph StateGraph from WorkflowStep definitions
- Delegates step execution to an injected StepExecutor callback
"""

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Type, TypedDict

from langgraph.graph import END, START, StateGraph

from app.models.workflow import (
    ConditionOperator,
    TransitionCondition,
    WorkflowStep,
    WorkflowTransition,
)

_END_SENTINEL = "__END__"
_STATE_ROOT_KEYS = frozenset(
    {"workflow_id", "execution_id", "parameters", "step_outputs", "current_step_id", "error"}
)


class InvalidTransitionError(ValueError):
    """Raised when a workflow step references a missing or invalid transition target."""


class MaxHopsExceededError(RuntimeError):
    """Raised when workflow execution exceeds the configured maximum hop limit."""


class RetryableStepError(RuntimeError):
    """Raised when a workflow step fails with a transient, retryable error."""

StepExecutor = Callable[
    [WorkflowStep, Optional[Dict[str, Any]], Dict[str, Any]],
    Dict[str, Any],
]


class ExecutionGraphState(TypedDict):
    """Serializable shared state passed between LangGraph workflow nodes."""

    workflow_id: str
    execution_id: str
    parameters: Dict[str, Any]
    step_outputs: Dict[str, Any]
    current_step_id: Optional[str]
    hops: int
    retry_counts: Dict[str, int]
    error: Optional[str]


class LangGraphOrchestrator:
    """
    Builds and invokes a linear LangGraph StateGraph for a sequence of WorkflowSteps.
    """

    def __init__(
        self,
        steps: Sequence[WorkflowStep],
        step_executor: StepExecutor,
        max_hops: int = 100,
        max_retries: int = 0,
        retryable_exceptions: Tuple[Type[BaseException], ...] = (RetryableStepError,),
    ) -> None:
        if max_hops < 1:
            raise ValueError("max_hops must be at least 1.")
        if max_retries < 0:
            raise ValueError("max_retries must be at least 0.")
        self.steps: List[WorkflowStep] = sorted(steps, key=lambda s: s.order)
        self.step_executor: StepExecutor = step_executor
        self.max_hops: int = max_hops
        self.max_retries: int = max_retries
        self.retryable_exceptions: Tuple[Type[BaseException], ...] = retryable_exceptions
        self._compiled_graph = self.build_graph()

    @staticmethod
    def _node_name(index: int, step: WorkflowStep) -> str:
        return f"step_{index}_{step.step_id}"

    def _make_step_node(
        self, step: WorkflowStep
    ) -> Callable[[ExecutionGraphState], Dict[str, Any]]:
        def _node(state: ExecutionGraphState) -> Dict[str, Any]:
            current_hops = int(state.get("hops") or 0)
            if current_hops >= self.max_hops:
                raise MaxHopsExceededError(
                    f"Workflow '{state.get('workflow_id')}' exceeded maximum hop limit "
                    f"of {self.max_hops}."
                )
            previous_outputs = dict(state.get("step_outputs") or {})
            parameters = state.get("parameters") or {}
            existing_retry_counts = dict(state.get("retry_counts") or {})

            output: Dict[str, Any] = {}
            retries_used = 0
            for attempt in range(self.max_retries + 1):
                try:
                    output = self.step_executor(step, parameters, previous_outputs)
                    retries_used = attempt
                    break
                except self.retryable_exceptions:
                    if attempt >= self.max_retries:
                        raise

            updated_outputs = {**previous_outputs, step.step_id: output}
            updated_retry_counts = {**existing_retry_counts}
            if retries_used > 0:
                updated_retry_counts[step.step_id] = retries_used

            return {
                "step_outputs": updated_outputs,
                "current_step_id": step.step_id,
                "hops": current_hops + 1,
                "retry_counts": updated_retry_counts,
                "error": None,
            }

        return _node

    @staticmethod
    def _is_end_target(target_step_id: Optional[str]) -> bool:
        return target_step_id is None or target_step_id == "END"

    def _validate_transitions(self, step_id_to_node: Dict[str, str]) -> None:
        """Validate that all transition and default_next_step_id targets exist."""
        for step in self.steps:
            for transition in step.transitions:
                target = transition.target_step_id
                if not self._is_end_target(target) and target not in step_id_to_node:
                    raise InvalidTransitionError(
                        f"Step '{step.step_id}' has transition to unknown target '{target}'."
                    )
            if (
                step.default_next_step_id is not None
                and not self._is_end_target(step.default_next_step_id)
                and step.default_next_step_id not in step_id_to_node
            ):
                raise InvalidTransitionError(
                    f"Step '{step.step_id}' has default_next_step_id to unknown target "
                    f"'{step.default_next_step_id}'."
                )

    @staticmethod
    def _traverse_path(root: Any, parts: List[str]) -> Tuple[bool, Any]:
        """Safely traverse nested dicts by key path without eval."""
        current = root
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return False, None
        return True, current

    @classmethod
    def _resolve_field(
        cls, state: ExecutionGraphState, current_step_id: str, field: str
    ) -> Tuple[bool, Any]:
        """
        Resolve a field path against ExecutionGraphState (qualified) or
        the current step's output (unqualified).
        """
        parts = field.split(".")
        if parts[0] == "state":
            return cls._traverse_path(dict(state), parts[1:])
        if parts[0] in _STATE_ROOT_KEYS:
            return cls._traverse_path(dict(state), parts)

        step_outputs = state.get("step_outputs") or {}
        current_output = step_outputs.get(current_step_id)
        return cls._traverse_path(current_output, parts)

    @classmethod
    def _evaluate_condition(
        cls, state: ExecutionGraphState, current_step_id: str, condition: TransitionCondition
    ) -> bool:
        """Evaluate a declarative TransitionCondition safely."""
        found, actual = cls._resolve_field(state, current_step_id, condition.field)
        op = condition.operator
        expected = condition.value

        if op == ConditionOperator.EXISTS:
            return found
        if op == ConditionOperator.TRUTHY:
            return found and bool(actual)
        if not found:
            return False
        if op == ConditionOperator.EQUALS:
            return actual == expected
        if op == ConditionOperator.NOT_EQUALS:
            return actual != expected
        if op == ConditionOperator.CONTAINS:
            if isinstance(actual, (str, list, tuple, set, dict)):
                return expected in actual
            return False
        if op == ConditionOperator.GREATER_THAN:
            try:
                return actual > expected
            except TypeError:
                return False
        if op == ConditionOperator.LESS_THAN:
            try:
                return actual < expected
            except TypeError:
                return False
        return False

    def _make_router(
        self, step: WorkflowStep
    ) -> Callable[[ExecutionGraphState], str]:
        """Create a LangGraph conditional edge router for a step."""
        def _route(state: ExecutionGraphState) -> str:
            for transition in step.transitions:
                if transition.condition is None or self._evaluate_condition(
                    state, step.step_id, transition.condition
                ):
                    if self._is_end_target(transition.target_step_id):
                        return _END_SENTINEL
                    return transition.target_step_id  # type: ignore[return-value]

            if step.default_next_step_id is not None:
                if self._is_end_target(step.default_next_step_id):
                    return _END_SENTINEL
                return step.default_next_step_id

            return _END_SENTINEL

        return _route

    def build_graph(self) -> Any:
        """Construct and compile a StateGraph supporting linear and conditional edges."""
        graph = StateGraph(ExecutionGraphState)

        if not self.steps:
            graph.add_edge(START, END)
            return graph.compile()

        node_names: List[str] = []
        step_id_to_node: Dict[str, str] = {}
        for idx, step in enumerate(self.steps):
            name = self._node_name(idx, step)
            node_names.append(name)
            step_id_to_node[step.step_id] = name
            graph.add_node(name, self._make_step_node(step))

        self._validate_transitions(step_id_to_node)

        graph.add_edge(START, node_names[0])
        for idx, step in enumerate(self.steps):
            current_node = node_names[idx]
            has_branching = bool(step.transitions) or step.default_next_step_id is not None

            if not has_branching:
                if idx < len(node_names) - 1:
                    graph.add_edge(current_node, node_names[idx + 1])
                else:
                    graph.add_edge(current_node, END)
            else:
                path_map: Dict[str, Any] = {_END_SENTINEL: END}
                for transition in step.transitions:
                    if not self._is_end_target(transition.target_step_id):
                        target_id = transition.target_step_id
                        path_map[target_id] = step_id_to_node[target_id]  # type: ignore[index]
                if (
                    step.default_next_step_id is not None
                    and not self._is_end_target(step.default_next_step_id)
                ):
                    path_map[step.default_next_step_id] = step_id_to_node[
                        step.default_next_step_id
                    ]
                graph.add_conditional_edges(current_node, self._make_router(step), path_map)

        return graph.compile()

    def invoke(
        self,
        workflow_id: str,
        execution_id: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> ExecutionGraphState:
        """Execute the compiled graph with an initial ExecutionGraphState."""
        initial_state: ExecutionGraphState = {
            "workflow_id": workflow_id,
            "execution_id": execution_id,
            "parameters": dict(parameters) if parameters is not None else {},
            "step_outputs": {},
            "current_step_id": None,
            "hops": 0,
            "retry_counts": {},
            "error": None,
        }
        return self._compiled_graph.invoke(initial_state)
