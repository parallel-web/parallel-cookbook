"""Exercise both tools without paying for model inference."""

import argparse
import re
from urllib.parse import urlsplit

from parallel import Parallel
from pydantic import BaseModel, HttpUrl
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from research import api_agent, mcp_agent

QUERIES = [
    "site:packaging.python.org inline script metadata specification",
    "site:peps.python.org PEP 723 inline script metadata",
]
QUESTION = (
    "Find Python's inline script metadata specification and quote its block delimiters."
)


class BlockDelimiters(BaseModel):
    source: HttpUrl
    opening: str
    closing: str
    evidence: str


def is_specification(url: str) -> bool:
    page = urlsplit(url)
    return (page.hostname, page.path.rstrip("/")) in {
        ("packaging.python.org", "/en/latest/specifications/inline-script-metadata"),
        ("peps.python.org", "/pep-0723"),
    }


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

    call = next_call(messages[-1].parts[0], info.output_tools[0].name)
    return ModelResponse(parts=[call])


def next_call(part, output_tool: str) -> ToolCallPart:
    """Turn a search result into a fetch, or a fetched passage into typed output."""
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
    if part.tool_name == "web_search":
        url = next(
            (r["url"] for r in data["results"] if is_specification(r["url"])), None
        )
        if not url:
            raise ValueError(
                "Search did not return the packaging specification or PEP 723."
            )
        args = {
            "urls": [url],
            "objective": "Find the opening and closing lines of the metadata block.",
            "search_queries": QUERIES,
        }
        if "session_id" in data:
            args["session_id"] = data["session_id"]
        return ToolCallPart("web_fetch", args)

    source = data["results"][0]
    if not is_specification(source["url"]):
        raise ValueError("Fetch returned an unexpected source.")
    for excerpt in source.get("excerpts", []):
        # The spec quotes both delimiters as inline code in the same paragraph.
        for paragraph in excerpt.split("\n\n"):
            match = re.search(r"`(# /// \w+)`.*?`(# ///)`", paragraph, re.DOTALL)
            if match:
                answer = {
                    "source": source["url"],
                    "opening": match[1],
                    "closing": match[2],
                    "evidence": match[0],
                }
                return ToolCallPart(output_tool, answer)
    raise ValueError("No excerpt quoted both block delimiters.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--direct", action="store_true", help="Use your Parallel API key."
    )
    args = parser.parse_args()
    model = FunctionModel(check_source)
    if args.direct:
        with Parallel() as client:
            result = api_agent(model, client).run_sync(
                QUESTION, output_type=BlockDelimiters
            )
    else:
        result = mcp_agent(model).run_sync(QUESTION, output_type=BlockDelimiters)
    print(result.output.model_dump_json(indent=2))
