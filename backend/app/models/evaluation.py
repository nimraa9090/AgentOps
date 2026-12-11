"""
Evaluation models for AgentOps — Abyssal Intelligence (Phase 5).
Defines datasets, test cases, evaluation runs, case results, scoring breakdowns,
and LLM-as-a-Judge feedback structures.
"""

from datetime import datetime
from enum import Enum
from typing import Any, List, Optional
import uuid
from pydantic import BaseModel, Field

from app.models.common import MongoBaseModel, TimestampedModel, now_utc


class EvaluationStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class CaseStatus(str, Enum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class ScoringMethod(str, Enum):
    EXACT_MATCH = "exact_match"
    SEMANTIC = "semantic"
    TASK_COMPLETION = "task_completion"
    HYBRID = "hybrid"


class TestCaseCreate(BaseModel):
    id: Optional[str] = None
    input: Any = Field(..., description="Input prompt or structured payload for the agent/workflow")
    expected_output: Optional[Any] = Field(default=None, description="Expected output for comparison")
    criteria: Optional[str] = Field(default=None, description="Optional evaluation rubric or criteria")
    tags: List[str] = Field(default_factory=list)


class TestCase(TestCaseCreate):
    id: str = Field(default_factory=lambda: f"tc-{uuid.uuid4().hex[:10]}")


class DatasetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    test_cases: List[TestCaseCreate] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)


class DatasetUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    test_cases: Optional[List[TestCaseCreate]] = None
    tags: Optional[List[str]] = None


class DatasetResponse(TimestampedModel):
    id: Optional[str] = None
    name: str
    description: Optional[str] = None
    test_cases: List[TestCase] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)


class JudgeFeedback(BaseModel):
    score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    reasoning: str = ""
    feedback: str = ""
    model: Optional[str] = None
    available: bool = True
    error: Optional[str] = None


class CaseScoreBreakdown(BaseModel):
    exact_match: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    semantic_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    task_completion: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    overall_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class EvaluationCaseResult(MongoBaseModel):
    id: Optional[str] = None
    evaluation_id: str
    case_id: str
    input: Any
    expected_output: Optional[Any] = None
    actual_output: Optional[Any] = None
    criteria: Optional[str] = None
    status: CaseStatus
    passed: bool = False
    execution_id: Optional[str] = None
    scores: CaseScoreBreakdown = Field(default_factory=CaseScoreBreakdown)
    judge_feedback: Optional[JudgeFeedback] = None
    error: Optional[str] = None
    duration_ms: Optional[float] = None
    created_at: datetime = Field(default_factory=now_utc)


class EvaluationRunCreate(BaseModel):
    dataset_id: str = Field(..., min_length=1)
    workflow_id: Optional[str] = None
    agent_id: Optional[str] = None
    scoring_method: ScoringMethod = ScoringMethod.HYBRID
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    use_llm_judge: bool = True
    judge_model: Optional[str] = None
    name: Optional[str] = None


class EvaluationRunResponse(TimestampedModel):
    id: Optional[str] = None
    name: Optional[str] = None
    dataset_id: str
    dataset_name: Optional[str] = None
    workflow_id: Optional[str] = None
    agent_id: Optional[str] = None
    scoring_method: ScoringMethod
    pass_threshold: float = 70.0
    use_llm_judge: bool = True
    status: EvaluationStatus
    total_cases: int = 0
    completed_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    error_cases: int = 0
    overall_score: Optional[float] = None
    pass_rate: Optional[float] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None


class EvaluationMetricsResponse(BaseModel):
    total_runs: int = 0
    completed_runs: int = 0
    average_score: Optional[float] = None
    average_pass_rate: Optional[float] = None
    total_cases_evaluated: int = 0
    total_passed: int = 0
    total_failed: int = 0
    total_errors: int = 0
    recent_runs: List[EvaluationRunResponse] = Field(default_factory=list)
