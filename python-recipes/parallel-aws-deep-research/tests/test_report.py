from conftest import make_result

from app.report import collect_sources, render_markdown


def test_sources_are_unique_ordered_and_link_safe() -> None:
    sources = collect_sources(make_result().output.basis)
    assert sources == [
        ("Lambda \\[docs\\]", "https://docs.aws.amazon.com/lambda/"),
        ("https://aws.amazon.com/step-functions/", "https://aws.amazon.com/step-functions/"),
    ]


def test_markdown_report_has_title_metadata_body_and_sources() -> None:
    text = render_markdown(topic="Lambda limits", research_id="rsch_1", processor="pro", result=make_result())
    assert text.splitlines()[0] == "# Lambda limits"
    assert "`rsch_1`" in text and "`trun_123`" in text and "`pro`" in text
    assert "## Sources" in text
    assert "1. [Lambda \\[docs\\]](https://docs.aws.amazon.com/lambda/)" in text


def test_structured_output_is_rendered_as_json() -> None:
    result = {"run": {"run_id": "trun_1"}, "output": {"type": "json", "content": {"answer": 42}, "basis": []}}
    text = render_markdown(topic="t", research_id="rsch_1", processor="pro", result=result)
    assert '```json\n{\n  "answer": 42\n}\n```' in text
    assert "## Sources" not in text
