import asyncio
import json
import unittest
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

from mcp.types import CallToolResult, TextContent
from smolagents import Model, ToolCallingAgent, load_tool
from smolagents.models import ChatMessage

from tool import ParallelSearchTool

OBJECTIVE = "Find the official release notes."
QUERIES = "Python 3.13 release notes"
SOURCE = "https://docs.python.org/3.13/whatsnew/3.13.html"
DATA = {
    "results": [
        {
            "url": SOURCE,
            "title": "Release notes",
            "excerpts": ["Official release details."],
        },
        {"url": "https://www.python.org/downloads/", "title": None, "excerpts": None},
    ]
}


@contextmanager
def mock_search(result):
    session = AsyncMock()
    session.call_tool.return_value = result

    @asynccontextmanager
    async def transport(url):
        yield ("read stream", "write stream", None)

    @asynccontextmanager
    async def client(read, write):
        yield session

    with (
        patch(
            "mcp.client.streamable_http.streamable_http_client", side_effect=transport
        ) as connect,
        patch("mcp.ClientSession", side_effect=client),
    ):
        yield connect, session


def tool_call(name, arguments):
    return ChatMessage.from_dict(
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": name,
                    "type": "function",
                    "function": {"name": name, "arguments": arguments},
                }
            ],
        }
    )


class TestParallelSearchTool(unittest.TestCase):
    def test_search_uses_anonymous_endpoint_and_preserves_source_links(self):
        response = CallToolResult(content=[], structuredContent=DATA)
        with mock_search(response) as (connect, session):
            result = ParallelSearchTool()(
                objective=f" {OBJECTIVE} ",
                queries=f" {QUERIES} \n\n site:python.org Python 3.13 ",
            )

        connect.assert_called_once_with("https://mcp.parallel.ai/mcp?tools=web_search")
        session.initialize.assert_awaited_once_with()
        session.call_tool.assert_awaited_once_with(
            "web_search",
            {
                "objective": OBJECTIVE,
                "search_queries": [QUERIES, "site:python.org Python 3.13"],
            },
        )
        self.assertIn(
            f"[Release notes](<{SOURCE}>)\n\n> Official release details.", result
        )
        self.assertIn(
            "[https://www.python.org/downloads/](<https://www.python.org/downloads/>)",
            result,
        )

    def test_result_markup_preserves_link_targets_and_separates_excerpts(self):
        appendix_url = "https://example.test/docs/section)appendix"
        response = CallToolResult(
            content=[],
            structuredContent={
                "results": [
                    {
                        "url": SOURCE,
                        "title": r"Handling a \ and a ] bracket",
                        "excerpts": ["```python\nPartial code excerpt"],
                    },
                    {"url": appendix_url, "title": "Appendix"},
                ]
            },
        )

        with mock_search(response):
            result = ParallelSearchTool()(objective=OBJECTIVE, queries=QUERIES)

        self.assertIn(r"[Handling a \\ and a \] bracket]" + f"(<{SOURCE}>)", result)
        self.assertIn(
            f"> ```python\n> Partial code excerpt\n\n[Appendix](<{appendix_url}>)",
            result,
        )

    def test_blank_input_fails_before_connecting(self):
        for objective, queries in [(OBJECTIVE, " \n "), (" ", QUERIES)]:
            with (
                self.subTest(objective=objective, queries=queries),
                mock_search(None) as (connect, _),
            ):
                with self.assertRaisesRegex(ValueError, "objective and at least one"):
                    ParallelSearchTool()(objective=objective, queries=queries)
                connect.assert_not_called()

    def test_empty_search_can_run_from_an_active_event_loop(self):
        async def run():
            return ParallelSearchTool()(objective=OBJECTIVE, queries=QUERIES)

        response = CallToolResult(
            content=[TextContent(type="text", text='{"results": []}')]
        )
        with mock_search(response):
            self.assertEqual(asyncio.run(run()), "No web results found.")

    def test_tool_error_is_raised_even_when_structured_content_is_present(self):
        response = CallToolResult(
            isError=True,
            content=[TextContent(type="text", text="Rate limit exceeded")],
            structuredContent=DATA,
        )
        with (
            mock_search(response),
            self.assertRaisesRegex(RuntimeError, "Rate limit exceeded"),
        ):
            ParallelSearchTool()(objective=OBJECTIVE, queries=QUERIES)

    def test_invalid_responses_are_errors(self):
        for message, error in [
            ("unparseable response", RuntimeError),
            ('{"results": null}', TypeError),
        ]:
            with self.subTest(message=message):
                response = CallToolResult(
                    content=[TextContent(type="text", text=message)]
                )
                with (
                    mock_search(response),
                    self.assertRaisesRegex(error, "invalid response"),
                ):
                    ParallelSearchTool()(objective=OBJECTIVE, queries=QUERIES)

    def test_agent_can_call_tool_and_receive_source(self):
        model = Model()
        initial = tool_call(
            "parallel_web_search", {"objective": OBJECTIVE, "queries": QUERIES}
        )

        def generate(messages, **kwargs):
            if SOURCE in str(messages):
                return tool_call("final_answer", {"answer": f"See {SOURCE}"})
            return initial

        response = CallToolResult(
            content=[TextContent(type="text", text=json.dumps(DATA))]
        )
        with (
            patch.object(model, "generate", side_effect=generate),
            mock_search(response),
        ):
            agent = ToolCallingAgent(
                tools=[ParallelSearchTool()], model=model, max_steps=2
            )
            answer = agent.run(OBJECTIVE)
        self.assertEqual(answer, f"See {SOURCE}")

    def test_hub_loader_accepts_the_same_tool_source(self):
        source_file = Path(__file__).resolve().parents[1] / "tool.py"
        with patch(
            "smolagents.tools.hf_hub_download", return_value=source_file
        ) as download:
            tool = load_tool(
                "example/parallel-search", revision="reviewed", trust_remote_code=True
            )

        self.assertEqual(
            download.call_args.args, ("example/parallel-search", "tool.py")
        )
        self.assertEqual(download.call_args.kwargs["revision"], "reviewed")
        response = CallToolResult(content=[], structuredContent=DATA)
        with mock_search(response):
            self.assertIn(SOURCE, tool(objective=OBJECTIVE, queries=QUERIES))


if __name__ == "__main__":
    unittest.main()
