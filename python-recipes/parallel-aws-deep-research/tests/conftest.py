"""Test doubles: moto for DynamoDB and S3, small fakes for Step Functions and Parallel.

No test here talks to AWS or Parallel, and none of them cost money.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from parallel.types import TaskRun, TaskRunResult

from app import config

WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"test-signing-key-0123456789").decode()
ACCESS_TOKEN = "test-access-token-0123456789"


class FakeStepFunctions:
    def __init__(self) -> None:
        self.started: list[dict[str, Any]] = []
        self.successes: list[dict[str, Any]] = []
        self.failures: list[dict[str, Any]] = []
        self.raise_code: str | None = None

    def _maybe_raise(self, operation: str) -> None:
        if self.raise_code:
            raise ClientError({"Error": {"Code": self.raise_code, "Message": "x"}}, operation)

    def start_execution(self, **kwargs: Any) -> dict[str, Any]:
        self.started.append(kwargs)
        return {"executionArn": f"arn:aws:states:us-east-1:123456789012:execution:sm:{kwargs['name']}"}

    def send_task_success(self, **kwargs: Any) -> dict[str, Any]:
        self._maybe_raise("SendTaskSuccess")
        self.successes.append(kwargs)
        return {}

    def send_task_failure(self, **kwargs: Any) -> dict[str, Any]:
        self._maybe_raise("SendTaskFailure")
        self.failures.append(kwargs)
        return {}


def make_run(run_id: str = "trun_123", status: str = "running", **extra: Any) -> TaskRun:
    return TaskRun.model_validate(
        {
            "run_id": run_id,
            "interaction_id": run_id,
            "status": status,
            "is_active": status not in config.TERMINAL_STATUSES,
            "processor": "pro-fast",
            **extra,
        }
    )


def make_result(run_id: str = "trun_123") -> TaskRunResult:
    return TaskRunResult.model_validate(
        {
            "run": make_run(run_id, "completed").model_dump(by_alias=True),
            "output": {
                "type": "text",
                "content": "# Findings\n\nAWS Lambda caps a single invocation at 15 minutes [1].",
                "basis": [
                    {
                        "field": "content",
                        "reasoning": "From the AWS docs.",
                        "citations": [
                            {"url": "https://docs.aws.amazon.com/lambda/", "title": "Lambda [docs]"},
                            {"url": "https://docs.aws.amazon.com/lambda/", "title": "duplicate"},
                            {"url": "https://aws.amazon.com/step-functions/"},
                        ],
                    }
                ],
            },
        }
    )


class FakeTaskRun:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.runs: dict[str, TaskRun] = {}
        self.results: dict[str, TaskRunResult] = {}

    def create(self, **kwargs: Any) -> TaskRun:
        self.created.append(kwargs)
        run = make_run(f"trun_{len(self.created)}", "queued", metadata=kwargs.get("metadata"))
        self.runs[run.run_id] = run
        return run

    def retrieve(self, run_id: str) -> TaskRun:
        return self.runs[run_id]

    def result(self, run_id: str, **_: Any) -> TaskRunResult:
        return self.results[run_id]


class FakeParallel:
    def __init__(self) -> None:
        self.task_run = FakeTaskRun()


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "TABLE_NAME": "research-test",
        "REPORTS_BUCKET": "reports-test",
        "SECRET_ARN": "arn:aws:secretsmanager:us-east-1:123456789012:secret:test",
        "STATE_MACHINE_ARN": "arn:aws:states:us-east-1:123456789012:stateMachine:sm",
        "RESEARCH_TIMEOUT_SECONDS": "1800",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("WEBHOOK_BASE_URL", raising=False)
    monkeypatch.delenv("DEFAULT_PROCESSOR", raising=False)


@pytest.fixture
def aws(env: None, monkeypatch: pytest.MonkeyPatch):
    """Moto-backed table and bucket plus fake Step Functions / Parallel clients."""
    with mock_aws():
        for cached in (config.table, config.s3, config.stepfunctions, config.parallel_client, config.secrets):
            cached.cache_clear()
        boto3.client("dynamodb").create_table(
            TableName="research-test",
            AttributeDefinitions=[{"AttributeName": "research_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "research_id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        boto3.client("s3").create_bucket(Bucket="reports-test")

        sfn = FakeStepFunctions()
        parallel = FakeParallel()
        monkeypatch.setattr(config, "stepfunctions", lambda: sfn)
        monkeypatch.setattr(config, "parallel_client", lambda: parallel)
        monkeypatch.setattr(
            config,
            "secrets",
            lambda: {
                "PARALLEL_API_KEY": "test-key",
                "PARALLEL_WEBHOOK_SECRET": WEBHOOK_SECRET,
                "ACCESS_TOKEN": ACCESS_TOKEN,
            },
        )
        yield {"sfn": sfn, "parallel": parallel, "table": config.table(), "s3": config.s3()}
        config.table.cache_clear()
        config.s3.cache_clear()


def http_event(
    body: Any = None,
    *,
    token: str | None = ACCESS_TOKEN,
    path_params: dict[str, str] | None = None,
    raw: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    all_headers = dict(headers or {})
    if token is not None:
        all_headers["authorization"] = f"Bearer {token}"
    if raw is None and body is not None:
        raw = json.dumps(body).encode()
    return {
        "headers": all_headers,
        "body": (raw or b"").decode(),
        "isBase64Encoded": False,
        "pathParameters": path_params,
        "requestContext": {"domainName": "abc123.execute-api.us-east-1.amazonaws.com"},
    }


def signed_webhook_event(payload: dict[str, Any], *, secret: str = WEBHOOK_SECRET) -> dict[str, Any]:
    body = json.dumps(payload, separators=(",", ":")).encode()
    webhook_id, timestamp = "msg_test", str(int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signature = base64.b64encode(
        hmac.new(key, f"{webhook_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()
    ).decode()
    return http_event(
        raw=body,
        token=None,
        headers={
            "Webhook-Id": webhook_id,
            "Webhook-Timestamp": timestamp,
            "Webhook-Signature": f"v1,{signature}",
        },
    )


def response_json(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])
