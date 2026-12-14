"""
LLM-as-a-Judge service for AgentOps Evaluation (Phase 5).
Reuses OpenAIProvider and handles missing credentials, timeouts, and invalid responses gracefully.
"""

import json
import logging
import re
from typing import Any, Optional

from app.models.evaluation import JudgeFeedback
from app.services.llm_provider import (
    BaseLLMProvider,
    LLMInvalidResponseError,
    LLMMissingCredentialsError,
    LLMMessage,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
    OpenAIProvider,
    get_llm_provider,
)
from app.services.scoring_engine import normalize_text

logger = logging.getLogger("agentops.services.llm_judge")


class LLMJudge:
    """Evaluates agent/workflow outputs against expected outputs and rubric criteria."""

    def __init__(self, llm_provider: Optional[BaseLLMProvider] = None):
        self._provider = llm_provider or get_llm_provider()

    def evaluate(
        self,
        input_data: Any,
        expected_output: Optional[Any],
        actual_output: Optional[Any],
        criteria: Optional[str] = None,
        model: Optional[str] = None,
    ) -> JudgeFeedback:
        """
        Evaluate a single test case using the configured LLM provider.
        Never invents a score if credentials are missing or the provider fails.
        """
        rubric = criteria.strip() if criteria and criteria.strip() else (
            "Evaluate accuracy, completeness, relevance to the input, and alignment with expected output."
        )
        prompt = (
            "You are an impartial AI evaluation judge. Score the actual output from 0 to 100.\n"
            "Return ONLY valid JSON with keys: "
            '{"score": <number 0-100>, "reasoning": "<concise reasoning>", "feedback": "<actionable feedback>"}.\n\n'
            f"Input:\n{normalize_text(input_data)}\n\n"
            f"Expected Output:\n{normalize_text(expected_output) if expected_output is not None else 'N/A'}\n\n"
            f"Actual Output:\n{normalize_text(actual_output) if actual_output is not None else 'N/A'}\n\n"
            f"Evaluation Rubric:\n{rubric}\n"
        )

        request = LLMRequest(
            messages=[
                LLMMessage(role="system", content="You are a strict, objective evaluation judge. Output JSON only."),
                LLMMessage(role="user", content=prompt),
            ],
            model=model,
            temperature=0.0,
            max_tokens=512,
        )

        try:
            response = self._provider.generate(request)
            parsed = self._parse_judge_json(response.content)
            raw_score = float(parsed["score"])
            clamped_score = round(max(0.0, min(100.0, raw_score)), 2)
            return JudgeFeedback(
                score=clamped_score,
                reasoning=str(parsed.get("reasoning", "")).strip(),
                feedback=str(parsed.get("feedback", "")).strip(),
                model=response.model,
                available=True,
                error=None,
            )
        except LLMMissingCredentialsError as exc:
            logger.warning("LLM Judge unavailable (missing credentials): %s", exc)
            return JudgeFeedback(
                score=None,
                reasoning="LLM-as-a-Judge unavailable: API credentials not configured.",
                feedback="Configure OPENAI_API_KEY to enable LLM-as-a-Judge scoring.",
                available=False,
                error=str(exc),
            )
        except LLMTimeoutError as exc:
            logger.warning("LLM Judge timed out: %s", exc)
            return JudgeFeedback(
                score=None,
                reasoning="LLM-as-a-Judge timed out.",
                feedback="Retry evaluation or increase LLM_REQUEST_TIMEOUT_SECONDS.",
                available=False,
                error=str(exc),
            )
        except (LLMRateLimitError, LLMInvalidResponseError, LLMProviderError, ValueError, KeyError, TypeError) as exc:
            logger.warning("LLM Judge failed: %s", exc)
            return JudgeFeedback(
                score=None,
                reasoning="LLM-as-a-Judge failed to produce a valid evaluation.",
                feedback="Deterministic scoring was used where applicable.",
                available=False,
                error=str(exc),
            )

    @staticmethod
    def _parse_judge_json(content: str) -> dict:
        text = content.strip()
        # Strip markdown code fences if present
        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1)
        data = json.loads(text)
        if not isinstance(data, dict) or "score" not in data:
            raise ValueError("Judge response JSON missing required 'score' field.")
        return data
