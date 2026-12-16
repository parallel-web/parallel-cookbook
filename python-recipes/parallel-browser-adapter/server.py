import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from gpt_oss.tools.simple_browser import SimpleBrowserTool
from mcp.server.fastmcp import Context, FastMCP
from openai_harmony import Message

from parallel_browser import ParallelBackend


@dataclass
class BrowserSession:
    browser: SimpleBrowserTool
    lock: asyncio.Lock


async def render(session: BrowserSession, messages: AsyncIterator[Message]) -> str:
    async with session.lock:
        parts = [
            part.text
            async for message in messages
            for part in message.content
            if hasattr(part, "text")
        ]
    return "\n".join(parts)


def create_server(backend: ParallelBackend) -> FastMCP:
    @asynccontextmanager
    async def lifespan(_: FastMCP) -> AsyncIterator[BrowserSession]:
        yield BrowserSession(SimpleBrowserTool(backend=backend), asyncio.Lock())

    server = FastMCP(
        "browser",
        instructions=(
            "Search the web, open links or URLs, and find text on opened pages. "
            "Each page begins with a cursor in brackets. Use cursors and line numbers "
            "to navigate. In your answer, cite the source URL shown on the opened page."
        ),
        host="127.0.0.1",
        port=8001,
        lifespan=lifespan,
    )

    @server.tool()
    async def search(ctx: Context, query: str, topn: int = 10, source: str | None = None) -> str:
        """Search the web and return numbered links that can be opened."""
        session = ctx.request_context.lifespan_context
        return await render(session, session.browser.search(query=query, topn=topn, source=source))

    @server.tool()
    async def open(
        ctx: Context,
        id: int | str = -1,
        cursor: int = -1,
        loc: int = -1,
        num_lines: int = -1,
        view_source: bool = False,
        source: str | None = None,
    ) -> str:
        """Open a numbered link or a URL. Omit id to scroll a previously opened page."""
        session = ctx.request_context.lifespan_context
        return await render(
            session,
            session.browser.open(
                id=id, cursor=cursor, loc=loc, num_lines=num_lines,
                view_source=view_source, source=source,
            ),
        )

    @server.tool()
    async def find(ctx: Context, pattern: str, cursor: int = -1) -> str:
        """Find text in the current page or in the page indicated by cursor."""
        session = ctx.request_context.lifespan_context
        return await render(session, session.browser.find(pattern=pattern, cursor=cursor))

    return server


if __name__ == "__main__":
    if not os.environ.get("PARALLEL_API_KEY"):
        raise SystemExit("Set PARALLEL_API_KEY to use the Parallel browser.")
    create_server(ParallelBackend(source="web")).run(transport="sse")
