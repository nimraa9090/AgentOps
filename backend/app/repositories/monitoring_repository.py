"""
Monitoring repository for AgentOps — Abyssal Intelligence.
Manages 'execution_logs' and 'token_usage' collections and analytical queries.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.database import get_database
from app.models.monitoring import (
    ExecutionLogCreate,
    ExecutionLogResponse,
    LogLevel,
    TokenUsageRecord,
)

logger = logging.getLogger("agentops.repositories.monitoring")


def init_monitoring_indexes(db: Database) -> Dict[str, List[str]]:
    """
    Idempotently initializes indexes on 'execution_logs' and 'token_usage' collections.
    """
    logs_col: Collection = db["execution_logs"]
    logs_indexes = [
        IndexModel([("executionId", ASCENDING), ("timestamp", DESCENDING)], name="idx_logs_exec_ts"),
        IndexModel([("workflowId", ASCENDING), ("timestamp", DESCENDING)], name="idx_logs_wf_ts"),
        IndexModel([("level", ASCENDING), ("timestamp", DESCENDING)], name="idx_logs_level_ts"),
        IndexModel([("timestamp", DESCENDING)], name="idx_logs_ts"),
    ]
    created_logs = logs_col.create_indexes(logs_indexes)

    usage_col: Collection = db["token_usage"]
    usage_indexes = [
        IndexModel([("executionId", ASCENDING)], name="idx_usage_exec"),
        IndexModel([("workflowId", ASCENDING), ("timestamp", DESCENDING)], name="idx_usage_wf_ts"),
        IndexModel([("provider", ASCENDING), ("model", ASCENDING)], name="idx_usage_provider_model"),
    ]
    created_usage = usage_col.create_indexes(usage_indexes)

    return {"execution_logs": created_logs, "token_usage": created_usage}


class MonitoringRepository:
    """
    Data access layer for monitoring logs, token usage, and execution telemetry queries.
    """

    def __init__(self, db: Optional[Database] = None):
        self._db = db if db is not None else get_database()
        if self._db is None:
            raise RuntimeError(
                "MonitoringRepository could not obtain a valid database connection."
            )
        self.logs_collection: Collection = self._db["execution_logs"]
        self.usage_collection: Collection = self._db["token_usage"]
        self.executions_collection: Collection = self._db["executions"]

    def insert_log(self, log_in: ExecutionLogCreate) -> ExecutionLogResponse:
        doc = log_in.model_dump(by_alias=True)
        result = self.logs_collection.insert_one(doc)
        doc["id"] = str(result.inserted_id)
        return ExecutionLogResponse.model_validate(doc)

    def query_logs(
        self,
        execution_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        level: Optional[LogLevel] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> Tuple[List[ExecutionLogResponse], int]:
        query: Dict[str, Any] = {}
        if execution_id:
            query["executionId"] = execution_id.strip()
        if workflow_id:
            query["workflowId"] = workflow_id.strip()
        if level:
            query["level"] = level.value
        if start_date or end_date:
            ts_filter: Dict[str, Any] = {}
            if start_date:
                ts_filter["$gte"] = start_date
            if end_date:
                ts_filter["$lte"] = end_date
            query["timestamp"] = ts_filter

        total = self.logs_collection.count_documents(query)
        cursor = (
            self.logs_collection.find(query)
            .sort("timestamp", DESCENDING)
            .skip(max(0, skip))
            .limit(max(1, min(limit, 200)))
        )
        items: List[ExecutionLogResponse] = []
        for doc in cursor:
            doc["id"] = str(doc.pop("_id"))
            items.append(ExecutionLogResponse.model_validate(doc))
        return items, total

    def insert_token_usage(self, record: TokenUsageRecord) -> TokenUsageRecord:
        doc = record.model_dump(by_alias=True, exclude={"id"})
        result = self.usage_collection.insert_one(doc)
        record.id = str(result.inserted_id)
        return record

    def get_token_usage_by_execution(self, execution_id: str) -> List[TokenUsageRecord]:
        cursor = self.usage_collection.find({"executionId": execution_id.strip()})
        records: List[TokenUsageRecord] = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            records.append(TokenUsageRecord.model_validate(doc))
        return records

    def aggregate_token_usage(
        self,
        workflow_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        match_stage: Dict[str, Any] = {}
        if workflow_id:
            match_stage["workflowId"] = workflow_id.strip()
        if start_date or end_date:
            ts_filter: Dict[str, Any] = {}
            if start_date:
                ts_filter["$gte"] = start_date
            if end_date:
                ts_filter["$lte"] = end_date
            match_stage["timestamp"] = ts_filter

        pipeline: List[Dict[str, Any]] = []
        if match_stage:
            pipeline.append({"$match": match_stage})
        pipeline.append(
            {
                "$group": {
                    "_id": {"provider": "$provider", "model": "$model"},
                    "promptTokens": {"$sum": "$promptTokens"},
                    "completionTokens": {"$sum": "$completionTokens"},
                    "totalTokens": {"$sum": "$totalTokens"},
                    "estimatedCostUsd": {"$sum": {"$ifNull": ["$estimatedCostUsd", 0.0]}},
                    "hasCostCount": {
                        "$sum": {"$cond": [{"$ne": ["$estimatedCostUsd", None]}, 1, 0]}
                    },
                    "callCount": {"$sum": 1},
                }
            }
        )
        return list(self.usage_collection.aggregate(pipeline))

    def query_executions(
        self,
        workflow_id: Optional[str] = None,
        status: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        query: Dict[str, Any] = {}
        if workflow_id:
            query["workflowId"] = workflow_id.strip()
        if status:
            query["status"] = status.strip()
        if start_date or end_date:
            ts_filter: Dict[str, Any] = {}
            if start_date:
                ts_filter["$gte"] = start_date
            if end_date:
                ts_filter["$lte"] = end_date
            query["created_at"] = ts_filter

        total = self.executions_collection.count_documents(query)
        cursor = (
            self.executions_collection.find(query)
            .sort("created_at", DESCENDING)
            .skip(max(0, skip))
            .limit(max(1, min(limit, 200)))
        )
        return list(cursor), total

    def get_execution_by_id(self, execution_id: str) -> Optional[Dict[str, Any]]:
        clean_id = execution_id.strip()
        if ObjectId.is_valid(clean_id):
            query = {"$or": [{"_id": ObjectId(clean_id)}, {"_id": clean_id}, {"id": clean_id}]}
        else:
            query = {"$or": [{"_id": clean_id}, {"id": clean_id}]}
        return self.executions_collection.find_one(query)
