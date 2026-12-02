import json

import pytest
from conftest import make_result, make_run

from app import workflow

START = {
    "research_id": "rsch_1",
    "topic": "How do AWS Step Functions callbacks work?",
    "processor": "pro-fast",
    "webhook_url": "https://abc123.execute-api.us-east-1.amazonaws.com/webhook",
    "task_token": "token-1",
}


@pytest.fixture
def job(aws):
    aws["table"].put_item(Item={"research_id": "rsch_1", "status": "queued"})
    return aws


def item(aws):
    return aws["table"].get_item(Key={"research_id": "rsch_1"})["Item"]


def test_create_run_saves_the_token_and_starts_a_webhook_run(job) -> None:
    assert workflow.create_run(dict(START), None) == {"run_id": "trun_1"}

    (created,) = job["parallel"].task_run.created
    assert created["input"] == START["topic"]
    assert created["processor"] == "pro-fast"
    assert created["task_spec"] == {"output_schema": {"type": "text"}}
    assert created["metadata"] == {"research_id": "rsch_1"}
    assert created["webhook"] == {"url": START["webhook_url"], "event_types": ["task_run.status"]}

    saved = item(job)
    assert saved["task_token"] == "token-1"
    assert saved["run_id"] == "trun_1"
    assert saved["status"] == "running"


def test_create_run_retry_never_starts_a_second_run(job) -> None:
    workflow.create_run(dict(START), None)
    retry = workflow.create_run({**START, "task_token": "token-2"}, None)

    assert retry == {"run_id": "trun_1", "reused": True}
    assert len(job["parallel"].task_run.created) == 1
    assert item(job)["task_token"] == "token-2"
    assert job["sfn"].successes == []  # still running: wait for the webhook


def test_create_run_retry_resumes_immediately_if_the_run_already_finished(job) -> None:
    workflow.create_run(dict(START), None)
    job["parallel"].task_run.runs["trun_1"] = make_run("trun_1", "completed")

    workflow.create_run({**START, "task_token": "token-2"}, None)

    (call,) = job["sfn"].successes
    assert call["taskToken"] == "token-2"
    assert json.loads(call["output"])["run_id"] == "trun_1"


def test_reconcile_returns_completed_runs(job) -> None:
    job["table"].update_item(
        Key={"research_id": "rsch_1"},
        UpdateExpression="SET run_id = :r",
        ExpressionAttributeValues={":r": "trun_9"},
    )
    job["parallel"].task_run.runs["trun_9"] = make_run("trun_9", "completed")
    assert workflow.reconcile({"research_id": "rsch_1"}, None) == {"run_id": "trun_9", "status": "completed"}


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("running", workflow.StillRunning),
        ("queued", workflow.StillRunning),
        ("failed", workflow.ParallelTaskFailed),
    ],
)
def test_reconcile_raises_errors_the_state_machine_understands(job, status, error) -> None:
    job["table"].update_item(
        Key={"research_id": "rsch_1"},
        UpdateExpression="SET run_id = :r",
        ExpressionAttributeValues={":r": "trun_9"},
    )
    job["parallel"].task_run.runs["trun_9"] = make_run("trun_9", status)
    with pytest.raises(error):
        workflow.reconcile({"research_id": "rsch_1"}, None)


def test_reconcile_without_a_run(job) -> None:
    with pytest.raises(workflow.RunNotStarted):
        workflow.reconcile({"research_id": "rsch_1"}, None)


def test_save_result_writes_report_and_raw_result_to_s3(job) -> None:
    job["parallel"].task_run.results["trun_1"] = make_result("trun_1")

    keys = workflow.save_result({**START, "run": {"run_id": "trun_1", "status": "completed"}}, None)

    assert keys == {"report_key": "reports/rsch_1/report.md", "result_key": "reports/rsch_1/result.json"}
    report = job["s3"].get_object(Bucket="reports-test", Key=keys["report_key"])
    text = report["Body"].read().decode()
    assert report["ContentType"].startswith("text/markdown")
    assert text.startswith("# How do AWS Step Functions callbacks work?")
    assert "AWS Lambda caps a single invocation" in text
    raw = json.loads(job["s3"].get_object(Bucket="reports-test", Key=keys["result_key"])["Body"].read())
    assert raw["run"]["run_id"] == "trun_1"

    saved = item(job)
    assert saved["status"] == "completed"
    assert saved["report_key"] == keys["report_key"]


def test_mark_failed_records_the_reason_and_drops_the_token(job) -> None:
    job["table"].update_item(
        Key={"research_id": "rsch_1"},
        UpdateExpression="SET task_token = :t",
        ExpressionAttributeValues={":t": "token-1"},
    )
    workflow.mark_failed(
        {"research_id": "rsch_1", "error": {"Error": "ParallelTaskFailed", "Cause": "Task execution failed"}},
        None,
    )
    saved = item(job)
    assert saved["status"] == "failed"
    assert saved["error"] == "ParallelTaskFailed: Task execution failed"
    assert "task_token" not in saved


def test_mark_failed_hides_lambda_stack_traces(job) -> None:
    cause = json.dumps(
        {"errorMessage": "Invalid API key", "errorType": "AuthenticationError", "stackTrace": ["  File ..."]}
    )
    workflow.mark_failed(
        {"research_id": "rsch_1", "error": {"Error": "AuthenticationError", "Cause": cause}}, None
    )
    assert item(job)["error"] == "AuthenticationError: Invalid API key"
