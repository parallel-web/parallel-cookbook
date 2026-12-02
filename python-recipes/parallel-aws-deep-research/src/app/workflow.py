"""Lambdas invoked by the Step Functions state machine (see template.yaml).

    CreateRunAndWait   create_run   start a Parallel run, then pause until the webhook resumes us
    Reconcile          reconcile    only if the webhook never came: ask Parallel directly
    SaveResult         save_result  fetch the finished result, write it to S3
    MarkFailed         mark_failed  record why the job failed

Only small values (IDs, S3 keys) travel through the state machine. Step Functions
caps state payloads at 256 KB, and Deep Research reports can be bigger than that.
"""

from __future__ import annotations

import json
import os
from typing import Any

from . import config
from .report import render_markdown

TASK_SPEC = {"output_schema": {"type": "text"}}  # Markdown report with inline citations


class StillRunning(Exception):
    """The run has not finished yet. The state machine retries Reconcile on this error."""


class ParallelTaskFailed(Exception):
    """Parallel reported the run as failed or cancelled."""


class RunNotStarted(Exception):
    """No Parallel run was recorded for this research job."""


def _resume(task_token: str, run: Any) -> None:
    """Close the waiting task ourselves (used when a retried create_run finds a finished run)."""
    sfn = config.stepfunctions()
    if run.status == "completed":
        sfn.send_task_success(
            taskToken=task_token, output=json.dumps({"run_id": run.run_id, "status": run.status})
        )
    else:
        message = getattr(run.error, "message", None) or f"task run ended with status {run.status}"
        sfn.send_task_failure(taskToken=task_token, error="ParallelTaskFailed", cause=message)


def create_run(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    research_id = event["research_id"]
    task_token = event["task_token"]
    table = config.table()
    now = config.utc_now()

    item = table.get_item(Key={"research_id": research_id}, ConsistentRead=True).get("Item") or {}
    existing_run_id = item.get("run_id")

    if existing_run_id:
        # Step Functions retried this state after a run was already created. Never
        # start (and pay for) a second run: adopt the existing one and its new token.
        table.update_item(
            Key={"research_id": research_id},
            UpdateExpression="SET task_token = :token, updated_at = :now",
            ExpressionAttributeValues={":token": task_token, ":now": now},
        )
        run = config.parallel_client().task_run.retrieve(existing_run_id)
        if run.status in config.TERMINAL_STATUSES:
            _resume(task_token, run)
        return {"run_id": existing_run_id, "reused": True}

    # Save the token BEFORE creating the run, so even a run that finishes in
    # seconds cannot send its webhook before we know which task to resume.
    table.update_item(
        Key={"research_id": research_id},
        UpdateExpression="SET task_token = :token, #s = :starting, updated_at = :now",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":token": task_token, ":starting": "starting", ":now": now},
    )

    run = config.parallel_client().task_run.create(
        input=event["topic"],
        processor=event["processor"],
        task_spec=TASK_SPEC,
        # The webhook payload carries this metadata back, which is how the
        # webhook Lambda finds the DynamoDB item without a secondary index.
        # (A task token is up to 1024 characters, too long for a 512-character
        # metadata value, so the token itself stays in DynamoDB.)
        metadata={"research_id": research_id},
        webhook={"url": event["webhook_url"], "event_types": ["task_run.status"]},
    )

    table.update_item(
        Key={"research_id": research_id},
        UpdateExpression="SET run_id = :run, #s = :running, updated_at = :now",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":run": run.run_id, ":running": "running", ":now": config.utc_now()},
    )
    config.logger.info("research %s is Parallel run %s", research_id, run.run_id)
    return {"run_id": run.run_id}


def reconcile(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Fallback when no webhook arrived before the wait timed out."""
    research_id = event["research_id"]
    item = config.table().get_item(Key={"research_id": research_id}, ConsistentRead=True).get("Item") or {}
    run_id = item.get("run_id")
    if not run_id:
        raise RunNotStarted(f"no Parallel run recorded for {research_id}")

    run = config.parallel_client().task_run.retrieve(run_id)
    if run.status == "completed":
        return {"run_id": run_id, "status": run.status}
    if run.status in config.TERMINAL_STATUSES:
        message = getattr(run.error, "message", None) or f"task run ended with status {run.status}"
        raise ParallelTaskFailed(message)
    raise StillRunning(f"run {run_id} is {run.status}")


def save_result(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    research_id = event["research_id"]
    run_id = event["run"]["run_id"]
    result = config.parallel_client().task_run.result(run_id)

    bucket = os.environ["REPORTS_BUCKET"]
    report_key = f"reports/{research_id}/report.md"
    result_key = f"reports/{research_id}/result.json"
    report = render_markdown(
        topic=event["topic"],
        research_id=research_id,
        processor=event["processor"],
        result=result,
    )

    s3 = config.s3()
    s3.put_object(
        Bucket=bucket,
        Key=report_key,
        Body=report.encode("utf-8"),
        ContentType="text/markdown; charset=utf-8",
    )
    s3.put_object(
        Bucket=bucket,
        Key=result_key,
        Body=result.to_json().encode("utf-8"),
        ContentType="application/json",
    )

    now = config.utc_now()
    config.table().update_item(
        Key={"research_id": research_id},
        UpdateExpression=(
            "SET #s = :completed, report_key = :report, result_key = :result, "
            "completed_at = :now, updated_at = :now REMOVE task_token"
        ),
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":completed": "completed",
            ":report": report_key,
            ":result": result_key,
            ":now": now,
        },
    )
    config.logger.info("saved report for %s to s3://%s/%s", research_id, bucket, report_key)
    return {"report_key": report_key, "result_key": result_key}


def _readable_cause(cause: str) -> str:
    """Lambda errors arrive as JSON with a stack trace; keep only the type and message."""
    try:
        parsed = json.loads(cause)
    except (TypeError, ValueError):
        return cause
    if isinstance(parsed, dict) and "errorMessage" in parsed:
        return str(parsed["errorMessage"])
    return cause


def mark_failed(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    research_id = event["research_id"]
    error = event.get("error") or {}
    cause = _readable_cause(error.get("Cause") or "unknown cause")
    reason = f"{error.get('Error', 'Error')}: {cause}"[:2000]
    config.table().update_item(
        Key={"research_id": research_id},
        UpdateExpression="SET #s = :failed, #e = :reason, updated_at = :now REMOVE task_token",
        ExpressionAttributeNames={"#s": "status", "#e": "error"},
        ExpressionAttributeValues={":failed": "failed", ":reason": reason, ":now": config.utc_now()},
    )
    config.logger.warning("research %s failed: %s", research_id, reason)
    return {"research_id": research_id, "status": "failed", "error": reason}
