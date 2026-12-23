from typing import ClassVar

from smolagents import Tool


class ParallelSearchTool(Tool):
    name = "parallel_web_search"
    description = "Find current web sources with Parallel. Returns links and excerpts you can cite."
    inputs: ClassVar[dict[str, dict[str, str]]] = {
        "objective": {
            "type": "string",
            "description": "What you want the search to find, in natural language.",
        },
        "queries": {
            "type": "string",
            "description": "Short keyword queries, one per line. Use 3 to 6 words per query.",
        },
    }
    output_type = "string"
    endpoint = "https://mcp.parallel.ai/mcp?tools=web_search"

    def forward(self, objective: str, queries: str) -> str:
        from anyio.from_thread import start_blocking_portal

        objective = objective.strip()
        search_queries = [line.strip() for line in queries.splitlines() if line.strip()]
        if not objective or not search_queries:
            raise ValueError("Provide an objective and at least one keyword query.")

        # The synchronous Tool can also be called from a notebook's running event loop.
        with start_blocking_portal() as portal:
            return portal.call(self._search, objective, search_queries)

    async def _search(self, objective: str, search_queries: list[str]) -> str:
        import json

        from anyio import fail_after
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        from mcp.types import TextContent

        with fail_after(30):
            async with (
                streamable_http_client(self.endpoint) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                response = await session.call_tool(
                    "web_search",
                    {"objective": objective, "search_queries": search_queries},
                )

        message = next(
            (item.text for item in response.content if isinstance(item, TextContent)),
            "",
        )
        if response.isError:
            raise RuntimeError(message or "Parallel web search failed.")

        data = response.structuredContent
        if data is None:
            try:
                data = json.loads(message)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    "Parallel web search returned an invalid response."
                ) from exc
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise TypeError("Parallel web search returned an invalid response.")

        results = []
        for result in data["results"]:
            url = result["url"]
            title = (
                (result.get("title") or url)
                .replace("\\", "\\\\")
                .replace("[", "\\[")
                .replace("]", "\\]")
            )
            link = f"[{title}](<{url}>)"
            excerpts = "\n\n".join(result.get("excerpts") or [])
            if excerpts:
                quoted_excerpts = "\n".join(
                    f"> {line}" for line in excerpts.splitlines()
                )
                link = f"{link}\n\n{quoted_excerpts}"
            results.append(link)
        if not results:
            return "No web results found."
        return "## Search results\n\n" + "\n\n".join(results)


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description=ParallelSearchTool.description)
    parser.add_argument("objective", help="What you want the search to find.")
    parser.add_argument("queries", nargs="+", help="One argument per keyword query.")
    args = parser.parse_args()
    print(
        ParallelSearchTool()(objective=args.objective, queries="\n".join(args.queries))
    )
