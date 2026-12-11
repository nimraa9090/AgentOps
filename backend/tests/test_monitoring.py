"""
Targeted unit tests for Phase 4: Monitoring & Observability.
Uses isolated in-memory mock collections (no production DB connection).
"""

import unittest
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from bson import ObjectId

from app.models.execution import ExecutionStatus
from app.models.monitoring import ErrorCategory, LogLevel
from app.repositories.monitoring_repository import MonitoringRepository
from app.services.monitoring_service import (
    MonitoringService,
    classify_error,
    estimate_cost_usd,
    sanitize_text,
)
from app.services.langgraph_orchestrator import RetryableStepError
from app.services.llm_provider import LLMRateLimitError, LLMTimeoutError


class _InsertResult:
    def __init__(self, inserted_id: Any):
        self.inserted_id = inserted_id


class _InMemoryCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = list(docs)

    def sort(self, key: str, direction: int) -> "_InMemoryCursor":
        self._docs.sort(key=lambda d: d.get(key) or datetime.min.replace(tzinfo=timezone.utc), reverse=(direction < 0))
        return self

    def skip(self, n: int) -> "_InMemoryCursor":
        self._docs = self._docs[n:]
        return self

    def limit(self, n: int) -> "_InMemoryCursor":
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class _InMemoryCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    def insert_one(self, doc: Dict[str, Any]) -> _InsertResult:
        copy = dict(doc)
        if "_id" not in copy:
            copy["_id"] = ObjectId()
        self.docs.append(copy)
        return _InsertResult(copy["_id"])

    def _matches(self, doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
        for k, v in query.items():
            if k == "$or":
                if not any(self._matches(doc, sub) for sub in v):
                    return False
            elif isinstance(v, dict):
                val = doc.get(k)
                if "$gte" in v and (val is None or val < v["$gte"]):
                    return False
                if "$lte" in v and (val is None or val > v["$lte"]):
                    return False
            else:
                if doc.get(k) != v:
                    return False
        return True

    def count_documents(self, query: Dict[str, Any]) -> int:
        return sum(1 for d in self.docs if self._matches(d, query))

    def find(self, query: Dict[str, Any]) -> _InMemoryCursor:
        return _InMemoryCursor([dict(d) for d in self.docs if self._matches(d, query)])

    def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for d in self.docs:
            if self._matches(d, query):
                return dict(d)
        return None

    def aggregate(self, pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        docs = list(self.docs)
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if self._matches(d, stage["$match"])]
            elif "$group" in stage:
                groups: Dict[tuple, Dict[str, Any]] = {}
                for d in docs:
                    key = (d.get("provider"), d.get("model"))
                    if key not in groups:
                        groups[key] = {
                            "_id": {"provider": key[0], "model": key[1]},
                            "promptTokens": 0,
                            "completionTokens": 0,
                            "totalTokens": 0,
                            "estimatedCostUsd": 0.0,
                            "hasCostCount": 0,
                            "callCount": 0,
                        }
                    g = groups[key]
                    g["promptTokens"] += int(d.get("promptTokens", 0))
                    g["completionTokens"] += int(d.get("completionTokens", 0))
                    g["totalTokens"] += int(d.get("totalTokens", 0))
                    if d.get("estimatedCostUsd") is not None:
                        g["estimatedCostUsd"] += float(d["estimatedCostUsd"])
                        g["hasCostCount"] += 1
                    g["callCount"] += 1
                docs = list(groups.values())
        return docs


class _InMemoryDB:
    def __init__(self):
        self._cols: Dict[str, _InMemoryCollection] = {}

    def __getitem__(self, name: str) -> _InMemoryCollection:
        if name not in self._cols:
            self._cols[name] = _InMemoryCollection()
        return self._cols[name]


class TestMonitoringPhase4(unittest.TestCase):
    def setUp(self) -> None:
        self.db = _InMemoryDB()
        self.repo = MonitoringRepository(db=self.db)  # type: ignore[arg-type]
        self.service = MonitoringService(repo=self.repo)

    def test_cost_estimation_configured_and_unconfigured(self) -> None:
        known_cost = estimate_cost_usd("openai", "gpt-4o-mini", 1000, 500)
        self.assertIsNotNone(known_cost)
        self.assertGreater(known_cost or 0.0, 0.0)

        unknown_cost = estimate_cost_usd("custom-provider", "unknown-model", 1000, 500)
        self.assertIsNone(unknown_cost)

    def test_secret_sanitization(self) -> None:
        raw = "Failed with key sk-1234567890abcdef and Bearer secret.token.value"
        sanitized = sanitize_text(raw) or ""
        self.assertNotIn("sk-1234567890abcdef", sanitized)
        self.assertNotIn("secret.token.value", sanitized)
        self.assertIn("[REDACTED]", sanitized)

    def test_error_classification(self) -> None:
        self.assertEqual(classify_error(LLMRateLimitError("429")), ErrorCategory.RATE_LIMIT)
        self.assertEqual(classify_error(LLMTimeoutError("timeout")), ErrorCategory.TIMEOUT)
        self.assertEqual(classify_error(RetryableStepError("transient")), ErrorCategory.RETRYABLE)
        self.assertEqual(classify_error(RuntimeError("fatal")), ErrorCategory.NON_RETRYABLE)

    def test_logs_creation_filtering_and_pagination(self) -> None:
        self.service.record_log("exec-1", "wf-1", "execution_started", "Started", LogLevel.INFO)
        self.service.record_log("exec-1", "wf-1", "step_retried", "Retried", LogLevel.WARNING, step_id="s1")
        self.service.record_log("exec-2", "wf-1", "execution_failed", "Failed", LogLevel.ERROR, error_category=ErrorCategory.TIMEOUT)

        all_logs = self.service.get_logs(skip=0, limit=10)
        self.assertEqual(all_logs.total, 3)

        err_logs = self.service.get_logs(level=LogLevel.ERROR)
        self.assertEqual(err_logs.total, 1)
        self.assertEqual(err_logs.items[0].execution_id, "exec-2")

        paged = self.service.get_logs(skip=1, limit=1)
        self.assertEqual(len(paged.items), 1)
        self.assertEqual(paged.total, 3)

    def test_overview_latency_failures_and_usage(self) -> None:
        now = datetime.now(timezone.utc)
        self.db["executions"].insert_one({
            "_id": "exec-ok",
            "workflowId": "wf-1",
            "status": ExecutionStatus.COMPLETED.value,
            "startedAt": now - timedelta(seconds=2),
            "completedAt": now,
            "created_at": now - timedelta(seconds=2),
            "steps": [{"stepId": "s1", "name": "Step 1", "order": 0, "status": "completed", "startedAt": now - timedelta(seconds=2), "completedAt": now, "retryCount": 0}],
        })
        self.db["executions"].insert_one({
            "_id": "exec-fail",
            "workflowId": "wf-1",
            "status": ExecutionStatus.FAILED.value,
            "startedAt": now - timedelta(seconds=1),
            "completedAt": now,
            "created_at": now - timedelta(seconds=1),
            "error": "Step failed",
            "steps": [{"stepId": "s1", "name": "Step 1", "order": 0, "status": "failed", "startedAt": now - timedelta(seconds=1), "completedAt": now, "retryCount": 2, "error": "Boom"}],
        })
        self.service.record_token_usage("exec-ok", "wf-1", "s1", "openai", "gpt-4o-mini", 100, 50, 150)

        overview = self.service.get_overview()
        self.assertEqual(overview.total_executions, 2)
        self.assertEqual(overview.successful_executions, 1)
        self.assertEqual(overview.failed_executions, 1)
        self.assertEqual(overview.success_rate, 50.0)
        self.assertEqual(overview.total_tokens, 150)
        self.assertTrue(overview.cost_available)

        latency = self.service.get_latency_stats()
        self.assertEqual(latency.sample_count, 2)
        self.assertIsNotNone(latency.avg_latency_ms)

        failures = self.service.get_failure_stats()
        self.assertEqual(failures.total_failed_executions, 1)
        self.assertEqual(failures.total_retries, 2)

        usage = self.service.get_token_usage_stats()
        self.assertEqual(usage.total_tokens, 150)
        self.assertEqual(len(usage.breakdown), 1)


if __name__ == "__main__":
    unittest.main()
