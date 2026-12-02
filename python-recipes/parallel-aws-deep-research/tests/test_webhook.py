import json

import pytest
from conftest import http_event, signed_webhook_event

from app import webhook


def payload(status: str = "completed", run_id: str = "trun_1", research_id: str = "rsch_1", **extra):
    run = {"run_id": run_id, "status": status, "metadata": {"research_id": research_id}, **extra}
    return {"timestamp": "2026-11-30T00:00:00Z", "type": "task_run.status", "data": run}


@pytest.fixture
def waiting_job(aws):
    aws["table"].put_item(
        Item={"research_id": "rsch_1", "status": "running", "run_id": "trun_1", "task_token": "token-1"}
    )
    return aws


def test_rejects_unsigned_requests(waiting_job) -> None:
    event = http_event(payload(), token=None)
    assert webhook.handler(event, None)["statusCode"] == 401
    assert waiting_job["sfn"].successes == []


def test_completed_run_resumes_the_workflow(waiting_job) -> None:
    result = webhook.handler(signed_webhook_event(payload()), None)

    assert result["statusCode"] == 200
    (call,) = waiting_job["sfn"].successes
    assert call["taskToken"] == "token-1"
    assert json.loads(call["output"]) == {"run_id": "trun_1", "status": "completed"}
    item = waiting_job["table"].get_item(Key={"research_id": "rsch_1"})["Item"]
    assert "task_token" not in item
    assert "webhook_received_at" in item


def test_failed_run_fails_the_task_with_parallels_message(waiting_job) -> None:
    event = signed_webhook_event(
        payload("failed", error={"message": "Task execution failed", "ref_id": "ref_1"})
    )
    assert webhook.handler(event, None)["statusCode"] == 200
    (call,) = waiting_job["sfn"].failures
    assert call["error"] == "ParallelTaskFailed"
    assert call["cause"] == "Task execution failed"


def test_duplicate_delivery_is_acknowledged(waiting_job) -> None:
    assert webhook.handler(signed_webhook_event(payload()), None)["statusCode"] == 200
    # Second delivery: the token was removed, so nothing is sent again.
    assert webhook.handler(signed_webhook_event(payload()), None)["statusCode"] == 200
    assert len(waiting_job["sfn"].successes) == 1


def test_already_closed_task_is_acknowledged(waiting_job) -> None:
    waiting_job["sfn"].raise_code = "TaskTimedOut"
    assert webhook.handler(signed_webhook_event(payload()), None)["statusCode"] == 200


def test_unexpected_step_functions_errors_bubble_up_so_parallel_retries(waiting_job) -> None:
    waiting_job["sfn"].raise_code = "ThrottlingException"
    with pytest.raises(Exception, match="ThrottlingException"):
        webhook.handler(signed_webhook_event(payload()), None)


def test_race_before_run_id_is_saved_asks_for_a_retry(aws) -> None:
    aws["table"].put_item(Item={"research_id": "rsch_1", "status": "starting", "task_token": "token-1"})
    assert webhook.handler(signed_webhook_event(payload()), None)["statusCode"] == 503


@pytest.mark.parametrize(
    "event_payload",
    [
        payload(status="running"),
        payload(research_id="rsch_unknown"),
        payload(run_id="trun_other"),
        {"type": "monitor.event.detected", "data": {}},
        {"type": "task_run.status", "data": {"run_id": "trun_1", "status": "completed"}},
    ],
    ids=["non-terminal", "unknown-job", "other-run", "other-event", "no-metadata"],
)
def test_events_that_are_not_ours_are_ignored(waiting_job, event_payload) -> None:
    assert webhook.handler(signed_webhook_event(event_payload), None)["statusCode"] == 200
    assert waiting_job["sfn"].successes == []
    assert waiting_job["sfn"].failures == []
