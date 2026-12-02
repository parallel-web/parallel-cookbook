import json

from conftest import http_event, response_json

from app import api


def test_start_requires_the_access_token(aws) -> None:
    assert api.start_research(http_event({"topic": "x"}, token=None), None)["statusCode"] == 401
    assert api.start_research(http_event({"topic": "x"}, token="wrong"), None)["statusCode"] == 401
    assert aws["sfn"].started == []


def test_start_validates_input(aws) -> None:
    assert api.start_research(http_event({"topic": "  "}), None)["statusCode"] == 400
    assert api.start_research(http_event(raw=b"[1, 2]"), None)["statusCode"] == 400
    assert api.start_research(http_event({"topic": "x" * 4001}), None)["statusCode"] == 400
    assert api.start_research(http_event({"topic": "x", "processor": ["pro"]}), None)["statusCode"] == 400
    bad = api.start_research(http_event({"topic": "x", "processor": "turbo-max"}), None)
    assert bad["statusCode"] == 400
    assert "pro-fast" in response_json(bad)["allowed"]


def test_start_creates_a_job_and_starts_the_workflow(aws) -> None:
    result = api.start_research(http_event({"topic": "  Compare AWS Lambda and Cloud Run  "}), None)

    assert result["statusCode"] == 202
    body = response_json(result)
    research_id = body["research_id"]
    assert research_id.startswith("rsch_")
    assert body["processor"] == "pro-fast"

    (started,) = aws["sfn"].started
    assert started["name"] == research_id
    assert json.loads(started["input"]) == {
        "research_id": research_id,
        "topic": "Compare AWS Lambda and Cloud Run",
        "processor": "pro-fast",
        "webhook_url": "https://abc123.execute-api.us-east-1.amazonaws.com/webhook",
        "timeout_seconds": 1800,
    }
    item = aws["table"].get_item(Key={"research_id": research_id})["Item"]
    assert item["status"] == "queued"
    assert item["execution_arn"].endswith(research_id)


def test_webhook_base_url_override(aws, monkeypatch) -> None:
    monkeypatch.setenv("WEBHOOK_BASE_URL", "https://research.example.com/")
    api.start_research(http_event({"topic": "x", "processor": "lite"}), None)
    assert json.loads(aws["sfn"].started[0]["input"])["webhook_url"] == "https://research.example.com/webhook"


def test_start_marks_the_job_failed_when_the_workflow_cannot_start(aws, monkeypatch) -> None:
    def boom(**_):
        raise RuntimeError("throttled")

    monkeypatch.setattr(aws["sfn"], "start_execution", boom)
    result = api.start_research(http_event({"topic": "x"}), None)
    assert result["statusCode"] == 502
    item = aws["table"].get_item(Key={"research_id": response_json(result)["research_id"]})["Item"]
    assert item["status"] == "failed"


def test_get_returns_404_for_unknown_ids(aws) -> None:
    for research_id in ("rsch_missing", "../etc"):
        event = http_event(path_params={"research_id": research_id})
        assert api.get_research(event, None)["statusCode"] == 404


def test_get_returns_status_and_signed_links_when_done(aws) -> None:
    aws["table"].put_item(
        Item={
            "research_id": "rsch_done",
            "status": "completed",
            "topic": "t",
            "processor": "pro",
            "run_id": "trun_1",
            "report_key": "reports/rsch_done/report.md",
            "result_key": "reports/rsch_done/result.json",
            "task_token": "never-returned",
        }
    )
    result = api.get_research(http_event(path_params={"research_id": "rsch_done"}), None)
    body = response_json(result)
    assert result["statusCode"] == 200
    assert body["status"] == "completed"
    assert "reports/rsch_done/report.md" in body["report_url"]
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in body["report_url"]
    assert "task_token" not in body
