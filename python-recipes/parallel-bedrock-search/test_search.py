import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from ask import ask
from src.lambda_function import lambda_handler, search

URL = "https://aws.amazon.com/"
RESULT = {
    "search_id": "example",
    "results": [{"url": URL, "title": "AWS", "excerpt": "private to first request"}],
}


def message(text):
    return {"type": "message", "content": [{"type": "output_text", "text": text}]}


@patch.dict(os.environ, FUNCTION_ARN="example")
@patch("builtins.input", return_value="example")
@patch("ask.send")
class SearchTests(unittest.TestCase):
    def setUp(self):
        with patch("src.lambda_function.search", return_value=json.dumps(RESULT)):
            tool = lambda_handler(
                {
                    "method": "tools/call",
                    "params": {
                        "name": "parallel_search",
                        "arguments": {"objective": "Find AWS", "query": "AWS"},
                    },
                },
                None,
            )["result"]
        self.call = {
            "type": "mcp_call",
            "name": "parallel_search",
            "status": "completed",
            "output": json.dumps(tool),
        }

    def test_single_request(self, send, _):
        send.return_value = [self.call, message(URL)]
        ask("AWS", False)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0]["max_tool_calls"], 1)

    def test_empty_answer(self, send, _):
        unfinished = {
            "type": "mcp_call",
            "name": "parallel_search",
            "status": "incomplete",
        }
        send.side_effect = [[self.call, unfinished], [message(URL)]]
        ask("AWS", True)
        self.assertEqual(send.call_count, 2)
        second = send.call_args.args[0]
        self.assertNotIn("tools", second)
        self.assertNotIn("excerpt", second["input"])
        self.assertIn(URL, second["input"])

    def test_no_retry_after_failed_search(self, send, _):
        send.return_value = [
            {**self.call, "status": "failed", "error": "Search HTTP 401"}
        ]
        with self.assertRaisesRegex(RuntimeError, "Search HTTP 401"):
            ask("AWS", True)
        send.assert_called_once()

    def test_empty_results(self, send, _):
        content = {"text": json.dumps({"search_id": "example", "results": []})}
        send.return_value = [
            {**self.call, "output": json.dumps({"content": [content]})}
        ]
        with self.assertRaisesRegex(RuntimeError, "no sources"):
            ask("AWS", True)
        send.assert_called_once()

    def test_no_third_request(self, send, _):
        send.side_effect = [[self.call], [message(" ")]]
        with self.assertRaisesRegex(RuntimeError, "second request"):
            ask("AWS", True)
        self.assertEqual(send.call_count, 2)

    def test_reject_invented_url(self, send, _):
        send.return_value = [self.call, message(URL + "other")]
        with self.assertRaisesRegex(RuntimeError, "No exact match"):
            ask("AWS", True)
        send.assert_called_once()

    def test_reject_duplicate_calls(self, send, _):
        send.return_value = [self.call, self.call, message(URL)]
        with self.assertRaisesRegex(RuntimeError, "one completed"):
            ask("AWS", True)


class HandlerTests(unittest.TestCase):
    @patch("src.lambda_function.boto3.client")
    @patch("src.lambda_function.request.build_opener")
    def test_search_settings(self, build_opener, client):
        client.return_value.get_secret_value.return_value = {"SecretString": "example"}
        opener = build_opener.return_value
        source = {"url": URL, "excerpts": ["a" * 1300]}
        for mode, limit in [("fast", 3), ("advanced", 10), ("basic", 1), ("turbo", 20)]:
            with (
                self.subTest(mode=mode, limit=limit),
                patch.dict(
                    os.environ,
                    SECRET_ARN="example",
                    PARALLEL_SEARCH_MODE=mode,
                    PARALLEL_MAX_RESULTS=str(limit),
                ),
            ):
                data = {"search_id": "example", "results": [source] * (limit + 1)}
                opener.open.return_value = BytesIO(json.dumps(data).encode())
                results = json.loads(search("AWS", "Find AWS"))["results"]
                body = json.loads(opener.open.call_args.args[0].data)
                self.assertEqual(body["mode"], mode)
                self.assertEqual(body["advanced_settings"]["max_results"], limit)
                self.assertEqual(len(results), limit)
                self.assertEqual(len(results[0]["excerpt"]), 1200)

    def test_malformed_request(self):
        self.assertEqual(lambda_handler({}, None)["error"]["code"], -32600)
        reply = lambda_handler({"method": "tools/call", "params": ["bad"]}, None)
        self.assertEqual(reply["error"]["code"], -32602)

    def test_discovery(self):
        reply = lambda_handler({"method": "tools/list", "id": 1}, None)
        self.assertEqual(reply["result"]["tools"][0]["name"], "parallel_search")

    def test_invalid_arguments(self):
        reply = lambda_handler(
            {
                "method": "tools/call",
                "params": {"name": "parallel_search", "arguments": {"query": "AWS"}},
            },
            None,
        )
        self.assertEqual(reply["error"]["code"], -32602)
