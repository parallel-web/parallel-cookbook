"""Give a Pydantic AI agent two web tools."""

from uuid import uuid4

from parallel import Parallel
from pydantic_ai import Agent
from pydantic_ai.capabilities import MCP

ENDPOINT = "https://mcp.parallel.ai/mcp?tools=web_search,web_fetch"


def mcp_agent(model):
    """Use Parallel MCP without a Parallel key."""
    return Agent(model, capabilities=[MCP(url=ENDPOINT)])


def api_agent(model, client: Parallel, model_id: str | None = None):
    """Build a direct API agent for one research task."""
    session = str(uuid4())

    def web_search(objective: str, search_queries: list[str]) -> dict:
        """Find sources. Give one goal and 1–3 keyword queries of 3–6 words each."""
        response = client.search(
            objective=objective,
            search_queries=search_queries,
            mode="fast",
            client_model=model_id,
            session_id=session,
        )
        return response.model_dump(include={"results"}, exclude_none=True)

    def web_fetch(urls: list[str], objective: str, search_queries: list[str]) -> dict:
        """Read selected URLs. Specify what to verify and reuse the search queries."""
        response = client.extract(
            urls=urls,
            objective=objective,
            search_queries=search_queries,
            client_model=model_id,
            session_id=session,
        )
        return response.model_dump(include={"results", "errors"}, exclude_none=True)

    return Agent(model, tools=[web_search, web_fetch])
