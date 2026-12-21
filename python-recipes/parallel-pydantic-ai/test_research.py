"""Run the agent with the real Parallel SDK and a simulated HTTP transport."""

import json
import unittest

import httpx
from parallel import Parallel
from pydantic_ai.models.function import FunctionModel

from demo import QUERIES, QUESTION, check_source
from research import api_agent


class ResearchTest(unittest.TestCase):
    def test_fetch_follows_search(self):
        calls = []
        url = "https://peps.python.org/pep-0723/"

        def respond(request):
            data = json.loads(request.content)
            calls.append((request.url.path, data))
            operation = "search" if len(calls) == 1 else "extract"
            return httpx.Response(
                200,
                json={
                    f"{operation}_id": "example",
                    "session_id": data["session_id"],
                    "results": [{"url": url, "excerpts": [operation]}],
                    "errors": [],
                },
            )

        http = httpx.Client(transport=httpx.MockTransport(respond))
        with Parallel(api_key="test", http_client=http) as client:
            agent = api_agent(FunctionModel(check_source), client, "test-model")
            self.assertEqual(agent.run_sync(QUESTION).output, f"{url}\n\nextract")

        self.assertEqual([path for path, _ in calls], ["/v1/search", "/v1/extract"])
        search, fetch = (body for _, body in calls)
        self.assertEqual(search["mode"], "fast")
        self.assertEqual(fetch["urls"], [url])
        self.assertEqual(search["session_id"], fetch["session_id"])
        for body in (search, fetch):
            self.assertEqual(body["search_queries"], QUERIES)
            self.assertEqual(body["client_model"], "test-model")
