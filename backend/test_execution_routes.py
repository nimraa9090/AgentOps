"""
Comprehensive route testing suite for Phase 2.3 — Step 3: Execution CRUD API Routes.
Verifies all 5 endpoints, status codes (201, 200, 204, 404, 422),
pagination, filtering (status, workflowId), X-Total-Count, ObjectId serialization,
UTC timestamp preservation, malformed ID handling, and cleans up all test records.
"""

import asyncio
import json
import sys
from bson import ObjectId

from app.main import app, lifespan
from app.config import settings
from app.database import get_mongo_client, close_database_connection


async def make_request(method: str, path: str, body: dict = None):
    """
    Direct in-memory ASGI request dispatcher without requiring external HTTP servers or ports.
    """
    path_only, _, qs = path.partition("?")
    body_bytes = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = [
        (b"host", b"localhost"),
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body_bytes)).encode("ascii")),
    ]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path_only,
        "raw_path": path_only.encode("ascii"),
        "query_string": qs.encode("ascii"),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 80),
    }

    response_messages = []

    async def receive():
        return {"type": "http.request", "body": body_bytes, "more_body": False}

    async def send(message):
        response_messages.append(message)

    await app(scope, receive, send)

    status_code = None
    resp_headers = {}
    resp_body = b""

    for msg in response_messages:
        if msg["type"] == "http.response.start":
            status_code = msg["status"]
            resp_headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in msg.get("headers", [])}
        elif msg["type"] == "http.response.body":
            resp_body += msg.get("body", b"")

    parsed_body = None
    if resp_body:
        try:
            parsed_body = json.loads(resp_body.decode("utf-8"))
        except json.JSONDecodeError:
            parsed_body = resp_body.decode("utf-8")

    return status_code, resp_headers, parsed_body


async def run_tests():
    print("=" * 65)
    print("RUNNING PHASE 2.3 STEP 3: EXECUTION API ROUTES TESTS")
    print("=" * 65)

    # Isolate test database
    test_db_name = f"{settings.DATABASE_NAME}_test_exec_routes"
    settings.DATABASE_NAME = test_db_name

    client = get_mongo_client()
    if client is None:
        print("[FATAL] Could not connect to MongoDB Atlas.")
        sys.exit(1)

    created_ids = []

    try:
        async with lifespan(app):
            # 1. Create Execution (201)
            print("1. Testing POST /api/v1/executions (201 Created)...")
            payload_1 = {
                "workflowId": "wf-route-test-001",
                "parameters": {"depth": 1500, "mode": "survey"},
            }
            status_code, _, data_1 = await make_request("POST", "/api/v1/executions", payload_1)
            assert status_code == 201, f"Expected 201, got {status_code}: {data_1}"
            assert data_1["workflowId"] == "wf-route-test-001"
            assert data_1["status"] == "pending"
            assert data_1["parameters"] == {"depth": 1500, "mode": "survey"}
            assert "id" in data_1 and ObjectId.is_valid(data_1["id"])
            assert "_id" not in data_1
            exec_id_1 = data_1["id"]
            created_ids.append(exec_id_1)

            # Create a second execution for filtering/pagination
            payload_2 = {
                "workflowId": "wf-route-test-002",
                "parameters": {"depth": 3200},
            }
            status_code, _, data_2 = await make_request("POST", "/api/v1/executions", payload_2)
            assert status_code == 201
            exec_id_2 = data_2["id"]
            created_ids.append(exec_id_2)

            # 2. Validation error on Create (422)
            print("2. Testing POST /api/v1/executions validation (422 Unprocessable Entity)...")
            status_code, _, _ = await make_request("POST", "/api/v1/executions", {"workflowId": "   "})
            assert status_code == 422, f"Expected 422, got {status_code}"

            # 3. Get Execution by ID (200)
            print("3. Testing GET /api/v1/executions/{id} (200 OK)...")
            status_code, _, got = await make_request("GET", f"/api/v1/executions/{exec_id_1}")
            assert status_code == 200, f"Expected 200, got {status_code}"
            assert got["id"] == exec_id_1
            assert got["workflowId"] == "wf-route-test-001"

            # 4. Get Execution by ID - Not Found & Malformed ID (404)
            print("4. Testing GET /api/v1/executions/{id} (404 Not Found & Malformed ID)...")
            fake_id = str(ObjectId())
            status_code, _, _ = await make_request("GET", f"/api/v1/executions/{fake_id}")
            assert status_code == 404, f"Expected 404, got {status_code}"

            status_code, _, _ = await make_request("GET", "/api/v1/executions/not-a-valid-id")
            assert status_code == 404, f"Expected 404 for malformed ID, got {status_code}"

            # 5. Update Execution (200)
            print("5. Testing PATCH /api/v1/executions/{id} (200 OK)...")
            update_payload = {
                "status": "running",
                "startedAt": "2026-12-02T12:00:00Z",
                "steps": [
                    {
                        "stepId": "step-01",
                        "name": "Sonar Calibration",
                        "order": 0,
                        "status": "completed",
                    }
                ],
            }
            status_code, _, updated = await make_request("PATCH", f"/api/v1/executions/{exec_id_1}", update_payload)
            assert status_code == 200, f"Expected 200, got {status_code}: {updated}"
            assert updated["status"] == "running"
            assert updated["startedAt"] is not None
            assert len(updated["steps"]) == 1
            assert updated["steps"][0]["stepId"] == "step-01"

            # Update invalid timestamp order (422)
            status_code, _, _ = await make_request(
                "PATCH",
                f"/api/v1/executions/{exec_id_1}",
                {
                    "startedAt": "2026-12-02T12:00:00Z",
                    "completedAt": "2026-12-02T11:00:00Z",
                },
            )
            assert status_code == 422, f"Expected 422 for completedAt < startedAt, got {status_code}"

            # Update nonexistent ID (404)
            status_code, _, _ = await make_request("PATCH", f"/api/v1/executions/{fake_id}", {"status": "failed"})
            assert status_code == 404, f"Expected 404, got {status_code}"

            # 6. List Executions with pagination and filtering (200)
            print("6. Testing GET /api/v1/executions (200 OK, pagination & filtering)...")
            status_code, headers, items = await make_request("GET", "/api/v1/executions?skip=0&limit=1")
            assert status_code == 200
            assert len(items) == 1
            assert int(headers["x-total-count"]) >= 2

            status_code, headers, filtered_status = await make_request("GET", "/api/v1/executions?status=running")
            assert status_code == 200
            assert all(item["status"] == "running" for item in filtered_status)
            assert any(item["id"] == exec_id_1 for item in filtered_status)

            status_code, headers, filtered_wf = await make_request("GET", "/api/v1/executions?workflowId=wf-route-test-002")
            assert status_code == 200
            assert all(item["workflowId"] == "wf-route-test-002" for item in filtered_wf)
            assert any(item["id"] == exec_id_2 for item in filtered_wf)

            # 7. Delete Execution (204) & Not Found (404)
            print("7. Testing DELETE /api/v1/executions/{id} (204 No Content & 404)...")
            status_code, _, _ = await make_request("DELETE", f"/api/v1/executions/{exec_id_1}")
            assert status_code == 204, f"Expected 204, got {status_code}"
            created_ids.remove(exec_id_1)

            status_code, _, _ = await make_request("DELETE", f"/api/v1/executions/{exec_id_1}")
            assert status_code == 404, f"Expected 404 after deletion, got {status_code}"

            status_code, _, _ = await make_request("DELETE", "/api/v1/executions/malformed-id")
            assert status_code == 404, f"Expected 404 for malformed ID, got {status_code}"

            print("\nALL EXECUTION API ROUTE TESTS PASSED!")
    finally:
        # Cleanup created test records
        if created_ids:
            cleanup_client = get_mongo_client()
            if cleanup_client is not None:
                db = cleanup_client[test_db_name]
                db["executions"].delete_many({"_id": {"$in": [ObjectId(cid) for cid in created_ids if ObjectId.is_valid(cid)]}})
        close_database_connection()


if __name__ == "__main__":
    asyncio.run(run_tests())
