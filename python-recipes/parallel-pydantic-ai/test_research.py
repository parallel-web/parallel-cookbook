"""Exercise MCP responses and the real Parallel SDK without network access."""

import json
import unittest

import httpx
from parallel import Parallel
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from demo import QUERIES, QUESTION, BlockDelimiters, check_source, next_call
from research import api_agent

SPEC = "https://packaging.python.org/en/latest/specifications/inline-script-metadata/"
PEP = "https://peps.python.org/pep-0723/"


class ResearchTest(unittest.TestCase):
    def test_mcp_uses_official_source_and_returned_session(self):
        search = ToolReturnPart(
            "web_search",
            {
                "session_id": "session_example",
                "results": [{"url": "https://example.org/pep-0723/"}, {"url": SPEC}],
            },
        )
        fetch = next_call(search, "final_result")
        self.assertEqual(fetch.tool_name, "web_fetch")
        self.assertEqual(fetch.args["urls"], [SPEC])
        self.assertEqual(fetch.args["session_id"], "session_example")
        self.assertEqual(fetch.args["search_queries"], QUERIES)

    def test_no_official_source(self):
        search = ToolReturnPart(
            "web_search", {"results": [{"url": "https://example.org/"}]}
        )
        with self.assertRaisesRegex(ValueError, "did not return"):
            next_call(search, "final_result")

    def test_fetch_error(self):
        fetch = ToolReturnPart(
            "web_fetch",
            {
                "results": [],
                "errors": [
                    {"url": PEP, "error_type": "fetch_error", "http_status_code": None}
                ],
            },
        )
        with self.assertRaisesRegex(RuntimeError, "fetch_error"):
            next_call(fetch, "final_result")

    def test_missing_delimiters(self):
        fetch = ToolReturnPart(
            "web_fetch", {"results": [{"url": SPEC, "excerpts": ["Introduction"]}]}
        )
        with self.assertRaisesRegex(ValueError, "both block delimiters"):
            next_call(fetch, "final_result")

    def test_fetch_follows_search(self):
        calls = []
        evidence = "`# /// TYPE` and end with the line\n`# ///`"

        def respond(request):
            data = json.loads(request.content)
            calls.append((request.url.path, data))
            operation = "search" if len(calls) == 1 else "extract"
            return httpx.Response(
                200,
                json={
                    f"{operation}_id": "example",
                    "session_id": data["session_id"],
                    "results": [
                        {
                            "url": PEP,
                            "excerpts": ["Introduction", f"Start with {evidence}."],
                        }
                    ],
                    "errors": [],
                },
            )

        http = httpx.Client(transport=httpx.MockTransport(respond))
        with Parallel(api_key="test", http_client=http) as client:
            agent = api_agent(FunctionModel(check_source), client, "test-model")
            result = agent.run_sync(QUESTION, output_type=BlockDelimiters)
            self.assertIsInstance(result.output, BlockDelimiters)
            self.assertEqual(str(result.output.source), PEP)
            self.assertEqual(result.output.opening, "# /// TYPE")
            self.assertEqual(result.output.closing, "# ///")
            self.assertEqual(result.output.evidence, evidence)

        self.assertEqual([path for path, _ in calls], ["/v1/search", "/v1/extract"])
        search, fetch = (body for _, body in calls)
        self.assertEqual(search["mode"], "fast")
        self.assertEqual(fetch["urls"], [PEP])
        self.assertEqual(search["session_id"], fetch["session_id"])
        for body in (search, fetch):
            self.assertEqual(body["search_queries"], QUERIES)
            self.assertEqual(body["client_model"], "test-model")
