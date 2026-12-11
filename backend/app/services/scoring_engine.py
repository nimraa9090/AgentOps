
"""
Deterministic Scoring Engine for AgentOps Evaluation (Phase 5).
Normalizes all scores to 0-100 and never invents scores when inputs are unavailable.
"""

from difflib import SequenceMatcher
import json
import re
from typing import Any, List, Optional

from app.models.evaluation import CaseScoreBreakdown, ScoringMethod


def normalize_text(value: Any) -> str:
    """Convert any output/input value to a normalized string for comparison."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, sort_keys=True, ensure_ascii=False)
        except Exception:
            return str(value).strip()
    return str(value).strip()


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def score_exact_match(expected: Any, actual: Any) -> Optional[float]:
    """
    Deterministic exact match (case-insensitive whitespace-normalized).
    Returns 100.0 for exact match, 0.0 otherwise, or None if expected is None.
    """
    if expected is None:
        return None
    if actual is None:
        return 0.0

    exp_str = " ".join(normalize_text(expected).lower().split())
    act_str = " ".join(normalize_text(actual).lower().split())

    return 100.0 if exp_str == act_str else 0.0


def score_semantic_similarity(expected: Any, actual: Any) -> Optional[float]:
    """
    Deterministic semantic/relevance approximation using token Jaccard + SequenceMatcher.
    Returns 0-100 float, or None if expected is None.
    """
    if expected is None:
        return None
    if actual is None:
        return 0.0

    exp_text = normalize_text(expected).lower()
    act_text = normalize_text(actual).lower()

    if not exp_text and not act_text:
        return 100.0
    if not exp_text or not act_text:
        return 0.0

    seq_ratio = SequenceMatcher(None, exp_text, act_text).ratio()
    exp_tokens = set(_tokenize(exp_text))
    act_tokens = set(_tokenize(act_text))

    if exp_tokens and act_tokens:
        jaccard = len(exp_tokens & act_tokens) / len(exp_tokens | act_tokens)
    else:
        jaccard = seq_ratio

    combined = (0.5 * seq_ratio + 0.5 * jaccard) * 100.0
    return round(max(0.0, min(100.0, combined)), 2)


def score_task_completion(
    actual: Any,
    criteria: Optional[str] = None,
    execution_succeeded: bool = True,
) -> float:
    """
    Deterministic task-completion score (0-100).
    Checks execution success, non-empty output, and criteria keyword coverage.
    """
    if not execution_succeeded:
        return 0.0

    act_text = normalize_text(actual)
    if not act_text:
        return 0.0

    if criteria and criteria.strip():
        # These words describe instructions, not required output content.
        instruction_words = {
            "include",
            "mention",
            "state",
            "provide",
            "explain",
            "describe",
            "ensure",
            "list",
            "give",
            "identify",
            "discuss",
            "contain",
        }

        crit_tokens = [
            token
            for token in _tokenize(criteria)
            if len(token) > 3 and token not in instruction_words
        ]

        if crit_tokens:
            act_tokens = set(_tokenize(act_text))
            matched = sum(1 for token in crit_tokens if token in act_tokens)
            coverage = matched / len(crit_tokens)
            return round(max(0.0, min(100.0, 50.0 + coverage * 50.0)), 2)

    return 100.0


def compute_case_scores(
    method: ScoringMethod,
    expected: Any,
    actual: Any,
    criteria: Optional[str] = None,
    execution_succeeded: bool = True,
    judge_score: Optional[float] = None,
) -> CaseScoreBreakdown:
    """
    Compute full CaseScoreBreakdown according to the selected ScoringMethod.
    Never invents scores when evaluation is unavailable.
    """
    exact = score_exact_match(expected, actual)
    semantic = score_semantic_similarity(expected, actual)
    completion = score_task_completion(
        actual,
        criteria=criteria,
        execution_succeeded=execution_succeeded,
    )

    overall: Optional[float] = None

    if method == ScoringMethod.EXACT_MATCH:
        overall = exact if exact is not None else None

    elif method == ScoringMethod.SEMANTIC:
        if judge_score is not None and semantic is not None:
            overall = round((0.6 * judge_score) + (0.4 * semantic), 2)
        elif judge_score is not None:
            overall = round(judge_score, 2)
        else:
            overall = semantic

    elif method == ScoringMethod.TASK_COMPLETION:
        if judge_score is not None:
            overall = round((0.5 * completion) + (0.5 * judge_score), 2)
        else:
            overall = completion

    else:  # HYBRID
        components: List[float] = []
        if exact is not None:
            components.append(exact)
        if semantic is not None:
            components.append(semantic)
        components.append(completion)

        if judge_score is not None:
            components.append(judge_score)

        if components:
            overall = round(sum(components) / len(components), 2)

    return CaseScoreBreakdown(
        exact_match=exact,
        semantic_score=semantic,
        task_completion=completion,
        overall_score=overall,
    )
