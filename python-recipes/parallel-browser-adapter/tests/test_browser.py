import asyncio
import os
import socket
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch

import uvicorn
from aiohttp import ClientSession, web
from gpt_oss.tools.simple_browser import SimpleBrowserTool
from gpt_oss.tools.simple_browser.backend import BackendError
from mcp import ClientSession as MCPSession
from mcp.client.sse import sse_client

from parallel_browser import ParallelBackend
from server import create_server


RESULT_URL = "https://www.iana.org/domains/reserved?example=1&test=2"
LINK_URL = "https://www.iana.org/help/example-domains"


@asynccontextmanager
async def run_mcp(backend):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_server(backend).sse_app(), log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("MCP test server did not start")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{port}/sse"
        finally:
            server.should_exit = True
            await task


@asynccontextmanager
async def connect(url):
    async with sse_client(url) as (incoming, outgoing):
        async with MCPSession(incoming, outgoing) as session:
            identity = await session.initialize()
            yield identity, session


class BrowserTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {"PARALLEL_API_KEY": "fixture-key"}))
        self.calls = []
        self.search_response = {
            "results": [{"url": RESULT_URL, "title": "IANA <Example Domains>", "excerpts": None}]
        }
        self.extract_response = {
            "results": [{
                "url": RESULT_URL,
                "title": "IANA Example Domains",
                "full_content": f"# Example domains\n\nThese domains are reserved. [More]({LINK_URL})",
            }],
        }
        self.status = 200

        async def respond(request):
            self.calls.append((request.path, request.headers.get("x-api-key"), await request.json()))
            payload = self.search_response if request.path == "/v1/search" else self.extract_response
            return web.json_response(payload, status=self.status)

        app = web.Application()
        app.router.add_post("/v1/search", respond)
        app.router.add_post("/v1/extract", respond)
        runner = web.AppRunner(app)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        port = runner.addresses[0][1]
        self.backend = ParallelBackend(source="web", base_url=f"http://127.0.0.1:{port}")

    async def test_reference_browser_search_open_find_and_cite(self):
        browser = SimpleBrowserTool(backend=self.backend, max_search_results=3)
        async for message in browser.search(query="IANA reserved domains"):
            self.assertIn("IANA <Example Domains>", message.content[0].text)
        self.assertEqual(browser.tool_state.get_page().urls, {"0": RESULT_URL})

        async for message in browser.open(id=0, cursor=0):
            self.assertIn("These domains are reserved", message.content[0].text)
        self.assertEqual(browser.tool_state.get_page().urls, {"0": LINK_URL})

        async for message in browser.find(pattern="are reserved", cursor=1):
            self.assertIn("are reserved", message.content[0].text)
        _, citations, _ = browser.normalize_citations("See 【1†L2】.")
        self.assertEqual(citations[0]["url"], RESULT_URL)

        search, extract = self.calls
        self.assertEqual(search, ("/v1/search", "fixture-key", {
            "search_queries": ["IANA reserved domains"],
            "mode": "fast",
            "advanced_settings": {"max_results": 3},
        }))
        self.assertEqual(extract, ("/v1/extract", "fixture-key", {
            "urls": [RESULT_URL],
            "advanced_settings": {"full_content": {"max_chars_per_result": 24000}},
        }))

    async def test_empty_search_and_extract_failures(self):
        self.search_response = {"results": []}
        self.extract_response = {"results": [], "errors": [{"error_type": "not_found"}]}
        async with ClientSession() as session:
            page = await self.backend.search("IANA", 3, session)
            self.assertIn("No results found", page.text)
            self.assertFalse(page.urls)
            with self.assertRaisesRegex(BackendError, "no content"):
                await self.backend.fetch(RESULT_URL, session)

            self.extract_response = {"results": [{"title": "IANA", "excerpts": ["Fallback excerpt"]}]}
            page = await self.backend.fetch(RESULT_URL, session)
            self.assertIn("Fallback excerpt", page.text)

            count = len(self.calls)
            with self.assertRaisesRegex(BackendError, "absolute HTTP or HTTPS"):
                await self.backend.fetch("file:///tmp/example", session)
            with patch.dict(os.environ, {"PARALLEL_API_KEY": ""}):
                with self.assertRaisesRegex(BackendError, "PARALLEL_API_KEY"):
                    await self.backend.search("IANA", 3, session)
            self.assertEqual(len(self.calls), count)

            self.status = 401
            self.search_response = {"error": "fixture private response"}
            with self.assertRaisesRegex(BackendError, r"^Parallel /v1/search returned HTTP 401\.$"):
                await self.backend.search("IANA", 3, session)

    async def test_mcp_sse_reuses_state_only_within_a_connection(self):
        async with asyncio.timeout(15), run_mcp(self.backend) as url:
            async with connect(url) as (info, session):
                self.assertEqual(info.serverInfo.name, "browser")
                self.assertIn("cite the source URL", info.instructions)
                descriptions = (await session.list_tools()).tools
                self.assertEqual({tool.name for tool in descriptions}, {"search", "open", "find"})
                self.assertTrue(all("ctx" not in tool.inputSchema["properties"] for tool in descriptions))

                result = await session.call_tool("search", {"query": "IANA reserved domains"})
                self.assertFalse(result.isError)
                self.assertIn("IANA <Example Domains>", result.content[0].text)

                async with connect(url) as (_, other_session):
                    result = await other_session.call_tool("open", {"id": 0, "cursor": 0})
                    self.assertNotIn("These domains are reserved", result.content[0].text)
                    self.assertEqual(len(self.calls), 1)

                result = await session.call_tool("open", {"id": 0, "cursor": 0})
                self.assertFalse(result.isError)
                self.assertIn("These domains are reserved", result.content[0].text)
                self.assertIn(f"URL: {RESULT_URL}", result.content[0].text)
                result = await session.call_tool("find", {"pattern": "are reserved", "cursor": 1})
                self.assertFalse(result.isError)
                self.assertIn("are reserved", result.content[0].text)
