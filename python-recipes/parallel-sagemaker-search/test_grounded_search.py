import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPResponse
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import boto3
import grounded_search
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

QUESTION = "What does network isolation change for inference containers?"
QUERY = "SageMaker network isolation internet free mode"
AWS_DOCS = (
    "https://docs.aws.amazon.com/sagemaker/latest/dg/mkt-algo-model-internet-free.html"
)
AWS_BLOG = "https://aws.amazon.com/blogs/machine-learning/"
RESULTS = [
    {
        "title": "AWS guide",
        "url": AWS_DOCS,
        "excerpts": ["The container cannot make outbound calls."],
    },
    {
        "title": "AWS blog",
        "url": AWS_BLOG,
        "excerpts": ["Deploy an inference container."],
    },
]


def response_body(content, reason="stop"):
    payload = json.dumps(
        {"choices": [{"message": {"content": content}, "finish_reason": reason}]}
    ).encode()
    return StreamingBody(io.BytesIO(payload), len(payload))


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.runtime = boto3.client(
            "sagemaker-runtime",
            region_name="us-west-2",
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
        self.argv = [
            "grounded_search.py",
            "--endpoint",
            "test-endpoint",
            "--model",
            "served-model",
            "--query",
            QUERY,
            QUESTION,
        ]

    def run_cli(self, **options):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            patch.dict(os.environ, {"PARALLEL_API_KEY": "test-key"}),
            patch.object(sys, "argv", self.argv),
            patch.object(grounded_search.boto3, "client", return_value=self.runtime),
            patch.object(grounded_search, "urlopen", **options) as urlopen,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            status = grounded_search.main()
        return status, stdout.getvalue(), stderr.getvalue(), urlopen

    def test_routes_existing_component_and_resolves_only_cited_sources(self):
        self.argv[1:1] = [
            "--inference-component",
            "test-component",
            "--aws-marketplace",
        ]
        with Stubber(self.runtime) as stubber:
            stubber.add_response(
                "invoke_endpoint",
                {
                    "Body": response_body(
                        "The container cannot make outbound calls. [S1] [S1]"
                    )
                },
                {
                    "EndpointName": "test-endpoint",
                    "InferenceComponentName": "test-component",
                    "ContentType": "application/json",
                    "Accept": "application/json",
                    "Body": ANY,
                },
            )
            with patch.object(
                self.runtime, "invoke_endpoint", wraps=self.runtime.invoke_endpoint
            ) as invoke:
                status, stdout, stderr, urlopen = self.run_cli(
                    return_value=io.BytesIO(json.dumps({"results": RESULTS}).encode())
                )
            stubber.assert_no_pending_responses()

        self.assertEqual(status, 0, stderr)
        self.assertEqual(stdout.splitlines()[-1], f"[S1] {AWS_DOCS}")
        self.assertNotIn(AWS_BLOG, stdout)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api-aws.parallel.ai/v1/search")
        self.assertEqual(request.get_header("X-api-key"), "test-key")
        self.assertNotIn("X-api-key", request.headers)
        self.assertEqual(request.method, "POST")
        search = json.loads(request.data)
        self.assertEqual(search["search_queries"], [QUERY])
        self.assertIn(QUESTION, search["objective"])
        model_request = json.loads(invoke.call_args.kwargs["Body"])
        self.assertEqual(model_request["model"], "served-model")
        self.assertFalse(model_request["stream"])
        evidence = json.loads(model_request["messages"][1]["content"])["evidence"]
        self.assertEqual(evidence[0]["id"], "S1")
        self.assertEqual(evidence[0]["excerpts"], RESULTS[0]["excerpts"])
        self.assertNotIn("test-key", json.dumps(model_request))

    def test_empty_results_do_not_invoke_sagemaker(self):
        with Stubber(self.runtime):
            status, stdout, stderr, urlopen = self.run_cli(
                return_value=io.BytesIO(b'{"results": []}')
            )
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("no sources", stderr)
        self.assertEqual(
            urlopen.call_args.args[0].full_url, "https://api.parallel.ai/v1/search"
        )

    def test_malformed_search_response_does_not_invoke_sagemaker(self):
        for results, message in [
            ("", "unexpected response"),
            ([{**RESULTS[0], "excerpts": "Wrong type"}], "unexpected source"),
        ]:
            with self.subTest(results=results):
                with Stubber(self.runtime):
                    status, stdout, stderr, _ = self.run_cli(
                        return_value=io.BytesIO(
                            json.dumps({"results": results}).encode()
                        )
                    )
                self.assertEqual(status, 1)
                self.assertEqual(stdout, "")
                self.assertIn(message, stderr)

    def test_search_http_error_does_not_invoke_sagemaker(self):
        error = HTTPError(
            "https://api.parallel.ai/v1/search", 401, "Unauthorized", None, None
        )
        with Stubber(self.runtime):
            status, stdout, stderr, _ = self.run_cli(side_effect=error)
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("HTTP 401", stderr)

    def test_truncated_search_http_response_does_not_invoke_sagemaker(self):
        stream = io.BytesIO(
            b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{"results": []}'
        )
        response = HTTPResponse(Mock(makefile=Mock(return_value=stream)))
        response.begin()

        with Stubber(self.runtime):
            status, stdout, stderr, _ = self.run_cli(return_value=response)
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Parallel Search request failed", stderr)

    def test_single_model_endpoint_rejects_truncated_answer(self):
        with Stubber(self.runtime) as stubber:
            stubber.add_response(
                "invoke_endpoint",
                {"Body": response_body("Partial answer [S1]", reason="length")},
                {
                    "EndpointName": "test-endpoint",
                    "ContentType": "application/json",
                    "Accept": "application/json",
                    "Body": ANY,
                },
            )
            status, stdout, stderr, _ = self.run_cli(
                return_value=io.BytesIO(json.dumps({"results": RESULTS}).encode())
            )
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("complete answer", stderr)

    def test_citations_use_first_appearance_order(self):
        sources = {
            "S1": grounded_search.Source("Guide", AWS_DOCS, ["Excerpt"]),
            "S2": grounded_search.Source("Blog", AWS_BLOG, ["Excerpt"]),
        }
        answer = grounded_search.render_answer("Answer [ S2 ] [S1] [S2]", sources)
        self.assertEqual(answer.splitlines()[0], "Answer [S2] [S1] [S2]")
        self.assertEqual(
            answer.splitlines()[-2:], [f"[S2] {AWS_BLOG}", f"[S1] {AWS_DOCS}"]
        )

    def test_rejects_uncited_answers_unknown_ids_and_model_generated_links(self):
        sources = {"S1": grounded_search.Source("Guide", AWS_DOCS, ["Excerpt"])}
        for answer, message in [
            ("No citations", "no source citations"),
            ("Answer [S1] [S9]", "outside the supplied sources"),
            ("Answer [S1] [s9]", "outside the supplied sources"),
            ("Answer [S1] [ S9 ]", "outside the supplied sources"),
            ("Answer [S1, S9]", "outside the supplied sources"),
            ("Answer [S1] (https://example.org)", "returned a link"),
        ]:
            with (
                self.subTest(answer=answer),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                grounded_search.render_answer(answer, sources)


if __name__ == "__main__":
    unittest.main()
