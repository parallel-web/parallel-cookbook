"""Public HTTP API: start a research job and check on it.

POST /research               {"topic": "...", "processor": "pro-fast"}  -> 202 {research_id, ...}
GET  /research/{research_id}                                            -> status, plus report links when done
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

from . import config
from .http import json_body, response, unauthorized_response

REPORT_LINK_TTL_SECONDS = 3600


def _webhook_url(event: dict[str, Any]) -> str:
    """Where Parallel should POST the completion webhook.

    The URL is derived from the API Gateway domain this request arrived on, which
    avoids a CloudFormation dependency cycle (the API references this function,
    so this function cannot reference the API). Set WEBHOOK_BASE_URL to override
    it, for example when the API sits behind a custom domain.
    """
    base = os.environ.get("WEBHOOK_BASE_URL", "").rstrip("/")
    if not base:
        base = f"https://{event['requestContext']['domainName']}"
    return f"{base}/webhook"


def start_research(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if denied := unauthorized_response(event):
        return denied

    body = json_body(event)
    if body is None:
        return response(400, {"error": "body must be a JSON object"})

    topic = body.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        return response(400, {"error": "'topic' is required"})
    topic = topic.strip()
    if len(topic) > config.MAX_TOPIC_CHARS:
        return response(400, {"error": f"'topic' must be at most {config.MAX_TOPIC_CHARS} characters"})

    processor = body.get("processor") or config.default_processor()
    if not isinstance(processor, str) or processor not in config.ALLOWED_PROCESSORS:
        return response(
            400,
            {"error": f"unknown processor '{processor}'", "allowed": sorted(config.ALLOWED_PROCESSORS)},
        )

    research_id = f"rsch_{uuid.uuid4().hex}"
    now = config.utc_now()
    config.table().put_item(
        Item={
            "research_id": research_id,
            "status": "queued",
            "topic": topic,
            "processor": processor,
            "created_at": now,
            "updated_at": now,
        },
        ConditionExpression="attribute_not_exists(research_id)",
    )

    # Naming the execution after the job makes it easy to find in the console.
    try:
        execution = config.stepfunctions().start_execution(
            stateMachineArn=os.environ["STATE_MACHINE_ARN"],
            name=research_id,
            input=json.dumps(
                {
                    "research_id": research_id,
                    "topic": topic,
                    "processor": processor,
                    "webhook_url": _webhook_url(event),
                    # How long CreateRunAndWait waits for the webhook before Reconcile.
                    "timeout_seconds": int(os.environ.get("RESEARCH_TIMEOUT_SECONDS", "3600")),
                }
            ),
        )
    except Exception:
        config.logger.exception("could not start the workflow for %s", research_id)
        config.table().update_item(
            Key={"research_id": research_id},
            UpdateExpression="SET #s = :failed, #e = :error, updated_at = :now",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={
                ":failed": "failed",
                ":error": "could not start the workflow",
                ":now": config.utc_now(),
            },
        )
        return response(502, {"research_id": research_id, "error": "could not start the workflow"})

    config.table().update_item(
        Key={"research_id": research_id},
        UpdateExpression="SET execution_arn = :arn",
        ExpressionAttributeValues={":arn": execution["executionArn"]},
    )
    config.logger.info("started research %s with processor %s", research_id, processor)

    return response(
        202,
        {
            "research_id": research_id,
            "status": "queued",
            "processor": processor,
            "status_url": f"/research/{research_id}",
        },
    )


def _presigned(key: str) -> str:
    return config.s3().generate_presigned_url(
        "get_object",
        Params={"Bucket": os.environ["REPORTS_BUCKET"], "Key": key},
        ExpiresIn=REPORT_LINK_TTL_SECONDS,
    )


def get_research(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if denied := unauthorized_response(event):
        return denied

    research_id = (event.get("pathParameters") or {}).get("research_id", "")
    if not research_id.startswith("rsch_"):
        return response(404, {"error": "not found"})

    item = config.table().get_item(Key={"research_id": research_id}).get("Item")
    if item is None:
        return response(404, {"error": "not found"})

    body: dict[str, Any] = {
        key: item[key]
        for key in (
            "research_id",
            "status",
            "topic",
            "processor",
            "run_id",
            "created_at",
            "updated_at",
            "completed_at",
            "error",
        )
        if key in item
    }
    if item.get("status") == "completed":
        body["report_url"] = _presigned(item["report_key"])
        body["result_url"] = _presigned(item["result_key"])
        body["links_expire_in_seconds"] = REPORT_LINK_TTL_SECONDS
    return response(200, body)
