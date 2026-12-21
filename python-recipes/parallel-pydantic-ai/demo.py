"""Exercise both tools without paying for model inference."""

import argparse

from parallel import Parallel
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from research import api_agent, mcp_agent

QUERIES = ["PEP 723 inline script metadata", "Python script dependency blocks"]
QUESTION = "How does Python mark an inline script metadata block?"


def check_source(messages, info):
    """Choose a search result, fetch it, and quote the source."""
    if {tool.name for tool in info.function_tools} != {"web_search", "web_fetch"}:
        raise ValueError("Expected only web_search and web_fetch.")
    if len(messages) == 1:
        return ModelResponse(
            parts=[
                ToolCallPart(
                    "web_search",
                    {
                        "objective": "Find the official Python inline script metadata specification.",
                        "search_queries": QUERIES,
                    },
                )
            ]
        )

    part = messages[-1].parts[0]
    if isinstance(part, ToolReturnPart) and part.outcome != "success":
        raise RuntimeError(f"{part.tool_name} failed: {part.content}")
    if not isinstance(part, ToolReturnPart) or not isinstance(part.content, dict):
        raise TypeError("Expected a structured tool result.")
    data = part.content
    if not data.get("results"):
        if errors := data.get("errors"):
            error = errors[0]
            status = error.get("http_status_code")
            reason = f"HTTP {status}" if status else error["error_type"]
            raise RuntimeError(f"Could not fetch {error['url']}: {reason}")
        raise ValueError(f"{part.tool_name} returned no sources.")
    source = data["results"][0]
    if part.tool_name == "web_search":
        args = {
            "urls": [source["url"]],
            "objective": "Find the opening and closing lines of the metadata block.",
            "search_queries": QUERIES,
        }
        if "session_id" in data:
            args["session_id"] = data["session_id"]
        return ModelResponse(parts=[ToolCallPart("web_fetch", args)])

    if not source.get("excerpts"):
        raise ValueError("The fetched page had no excerpts.")
    return ModelResponse(
        parts=[TextPart(f"{source['url']}\n\n{source['excerpts'][0]}")]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--direct", action="store_true", help="Use your Parallel API key."
    )
    args = parser.parse_args()
    model = FunctionModel(check_source)
    if args.direct:
        with Parallel() as client:
            print(api_agent(model, client).run_sync(QUESTION).output)
    else:
        print(mcp_agent(model).run_sync(QUESTION).output)
