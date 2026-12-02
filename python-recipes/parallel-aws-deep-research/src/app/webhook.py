"""POST /webhook: receives Parallel ``task_run.status`` events and resumes the workflow.

The handler stays small on purpose. It verifies the signature, finds the
waiting Step Functions task, and hands it the run ID. Downloading and storing
the report happens in the next workflow step, so this endpoint answers well
inside Parallel's delivery timeout and never does slow work twice when a
delivery is retried.

Response codes matter because Parallel retries any non-2xx response for about a day:
  401  bad signature. If the cause is a wrong secret, fix it and the retries will get through.
  503  the run ID is not saved yet (rare race); a retry a few seconds later will succeed.
  500  unexpected error (for example DynamoDB throttling); the retry is what we want.
  200  everything else, including duplicates and events that are not ours.
"""

from __future__ import annotations

import json
from typing import Any

from botocore.exceptions import ClientError

from . import config
from .http import headers, raw_body, response
from .webhook_verify import WebhookVerificationError, verify

# Step Functions answers with these when the token was already used or expired.
# Both mean "someone already resumed or closed this task", so the event is a duplicate.
_STALE_TOKEN_ERRORS = frozenset({"TaskTimedOut", "InvalidToken", "TaskDoesNotExist"})


def _failure_cause(run: dict[str, Any]) -> str:
    error = run.get("error") or {}
    message = error.get("message") if isinstance(error, dict) else str(error)
    return (message or f"task run ended with status {run.get('status')}")[:32_000]


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    body = raw_body(event)
    try:
        verify(body, headers(event), config.secrets().get("PARALLEL_WEBHOOK_SECRET", ""))
    except WebhookVerificationError as exc:
        config.logger.warning("rejected webhook: %s", exc)
        return response(401, {"error": "invalid signature"})

    try:
        payload = json.loads(body)
    except ValueError:
        return response(400, {"error": "body is not JSON"})
    if not isinstance(payload, dict):
        return response(400, {"error": "body is not a JSON object"})

    if payload.get("type") != "task_run.status":
        return response(200, {"ignored": "event type"})

    run = payload.get("data") or {}
    run_id, status = run.get("run_id"), run.get("status")
    if not run_id or not status:
        return response(400, {"error": "missing run_id or status"})
    if status not in config.TERMINAL_STATUSES:
        return response(200, {"ignored": f"non-terminal status {status}"})

    research_id = (run.get("metadata") or {}).get("research_id")
    if not research_id:
        return response(200, {"ignored": "run was not started by this stack"})

    item = config.table().get_item(Key={"research_id": research_id}, ConsistentRead=True).get("Item")
    if item is None:
        return response(200, {"ignored": "unknown research_id"})

    stored_run_id = item.get("run_id")
    if not stored_run_id:
        if item.get("task_token"):
            # create_run saves the task token before it creates the run, and saves
            # the run ID right after. Ask Parallel to retry rather than drop the event.
            return response(503, {"error": "run not registered yet, retry"})
        return response(200, {"ignored": "job is no longer waiting"})
    if stored_run_id != run_id:
        config.logger.warning("run %s does not match %s for %s", run_id, stored_run_id, research_id)
        return response(200, {"ignored": "run_id mismatch"})

    task_token = item.get("task_token")
    if not task_token:
        return response(200, {"ignored": "already handled"})

    sfn = config.stepfunctions()
    try:
        if status == "completed":
            sfn.send_task_success(
                taskToken=task_token,
                output=json.dumps({"run_id": run_id, "status": status}),
            )
        else:
            sfn.send_task_failure(
                taskToken=task_token,
                error="ParallelTaskFailed",
                cause=_failure_cause(run),
            )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in _STALE_TOKEN_ERRORS:
            raise
        config.logger.info("duplicate or late webhook for %s", research_id)
        return response(200, {"ignored": "task already closed"})

    config.table().update_item(
        Key={"research_id": research_id},
        UpdateExpression="SET webhook_received_at = :now, updated_at = :now REMOVE task_token",
        ExpressionAttributeValues={":now": config.utc_now()},
    )
    config.logger.info("resumed %s after run %s %s", research_id, run_id, status)
    return response(200, {"ok": True})
