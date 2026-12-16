import json
import os

from strands.tools.mcp import MCPClient

SEARCH_TOOLS = ["web_search", "web_fetch"]


def parallel_client() -> MCPClient:
    api_key = os.environ.get("PARALLEL_API_KEY")
    return MCPClient(
        url="https://mcp.parallel.ai/mcp",
        headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
        tool_filters={"allowed": SEARCH_TOOLS},
    )


def first_result(client: MCPClient, tool: str, arguments: dict) -> dict:
    result = client.call_tool_sync(tool_use_id=tool, name=tool, arguments=arguments)
    text = next((block["text"] for block in result["content"] if "text" in block), "")
    if result["status"] != "success":
        raise SystemExit(f"{tool} failed: {text}")

    payload = result.get("structuredContent")
    if payload is None:
        payload = json.loads(text)

    if not payload.get("results"):
        detail = payload.get("errors") or "Try adjusting the query or URL."
        raise SystemExit(f"{tool} returned no results: {detail}")
    return payload["results"][0]


def main() -> None:
    with parallel_client() as client:
        available = {tool.tool_name for tool in client.list_tools_sync()}
        missing = set(SEARCH_TOOLS) - available
        if missing:
            raise SystemExit(f"Missing MCP tools: {', '.join(sorted(missing))}")
        print(f"Connected tools: {', '.join(sorted(available))}")

        source = first_result(
            client,
            "web_search",
            {
                "objective": "Find the official Python proposal for inline script metadata.",
                "search_queries": ["site:peps.python.org PEP 723 inline script metadata"],
            },
        )
        page = first_result(
            client,
            "web_fetch",
            {
                "urls": [source["url"]],
                "objective": "Read the section that defines the script metadata block delimiters.",
            },
        )

    print(f"\n{page['title']}\n{page['url']}")
    excerpts = page.get("excerpts", [])
    if excerpts:
        print(f"\n{excerpts[0][:800]}")


if __name__ == "__main__":
    main()
