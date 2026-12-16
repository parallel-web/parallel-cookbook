# Parallel Browser Adapter

Use Parallel Search and Extract with the Harmony reference browser's `search`, `open`, and `find` tools. Run the adapter in Python or connect to it over local MCP.

## How it works

`ParallelBackend` implements the reference browser's two backend methods. `search` turns ranked Search API results into a page with numbered links. `open` calls Extract and renders the returned Markdown as a page, with excerpts as a fallback. The reference `SimpleBrowserTool` owns browser history, line numbering, and `find`. The server gives each MCP connection its own history.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and a [Parallel API key](https://platform.parallel.ai/). Live tool calls count toward your Search and Extract usage.

```sh
git clone https://github.com/parallel-web/parallel-cookbook.git
cd parallel-cookbook/python-recipes/parallel-browser-adapter
uv sync --locked --python 3.12
cp .env.example .env
```

Set `PARALLEL_API_KEY` in `.env`, then start the server:

```sh
uv run --locked --env-file .env python server.py
```

Connect an SSE-capable MCP client, such as [MCP Inspector](https://github.com/modelcontextprotocol/inspector), to `http://127.0.0.1:8001/sse`. In one connection:

1. Run `search` with `{"query": "IANA reserved example domains"}`.
2. Run `open` with `{"id": 0, "cursor": 0}` if the first result is the page you want. Use the link ID and cursor shown in your search results. You can also pass a full URL as `id`.
3. Run `find` with `{"pattern": "example", "cursor": 1}` to show matches on the opened page. Use the opened page's cursor if it differs.

Open links from the latest search before running another one. The reference browser replaces the contents of the search results page each time you search.

The first call that renders browser output may download the reference tokenizer's public vocabulary. Keep the example on loopback. The server uses your API key for every connection that can reach it.

## Use the backend in Python

Run this in the recipe directory after loading `PARALLEL_API_KEY` into your environment. Reuse the same `browser` for follow-up calls.

```python
import asyncio

from gpt_oss.tools.simple_browser import SimpleBrowserTool
from parallel_browser import ParallelBackend


async def main():
    browser = SimpleBrowserTool(backend=ParallelBackend(source="web"))
    async for message in browser.search(query="IANA reserved example domains"):
        print(message.content[0].text)


asyncio.run(main())
```

The reference Responses server chooses its backend inside the request handler. To use the Python adapter there, make this recipe importable to your checkout and add a branch for `BROWSER_BACKEND=parallel` that constructs `ParallelBackend(source="web")`. The existing handler can pass the backend to `SimpleBrowserTool` and use its citation normalizer to turn opened-page cursors into source URLs. [Reference backend selection](https://github.com/openai/gpt-oss/blob/v0.0.9/gpt_oss/responses_api/api_server.py#L1135-L1159)

## Connect a serving runtime

Run the MCP server first and set `SERVED_MODEL` to the ID of your Harmony-compatible model. The runtime and model are installed separately from this recipe.

For SGLang 0.5.23, run `python -m pip install 'mcp>=1.26,<2'` in SGLang's Python environment before launching it. That release uses the MCP 1.x client API and leaves the client out of its dependencies. vLLM 0.34.0 installs its MCP client with the runtime. [SGLang client source](https://github.com/sgl-project/sglang/blob/v0.5.23/python/sglang/srt/entrypoints/openai/tool_server.py#L9-L15) · [vLLM requirements](https://github.com/vllm-project/vllm/blob/v0.34.0/requirements/common.txt#L58)

| Runtime | Start the runtime on the same host | Responses API tool |
| --- | --- | --- |
| [vLLM 0.34.0](https://github.com/vllm-project/vllm/blob/v0.34.0/vllm/entrypoints/mcp/tool_server.py#L99-L132) | `env -u EXA_API_KEY vllm serve "$SERVED_MODEL" --tool-server 127.0.0.1:8001` | `{"type":"web_search_preview"}` |
| [SGLang 0.5.23](https://github.com/sgl-project/sglang/blob/v0.5.23/python/sglang/srt/entrypoints/openai/tool_server.py#L87-L135) | `env -u EXA_API_KEY python -m sglang.launch_server --model-path "$SERVED_MODEL" --tool-server 127.0.0.1:8001` | `{"type":"web_search"}` |

Send the tool in `tools` in a `/v1/responses` request and ask the model to search for the IANA page, open a result, find “example” on that page, and link to the source in its answer. Start with a non-streaming request. SGLang's external MCP path does not support streaming or background tool requests. The runtime starts a new MCP session for each request, so keep the browsing sequence in a single request.

The MCP tool tells the model to cite the source URLs shown on opened pages. The links appear in the answer text when the model includes them. Both runtimes leave the Responses API citation annotations empty. [vLLM output source](https://github.com/vllm-project/vllm/blob/v0.34.0/vllm/entrypoints/openai/responses/harmony.py#L366-L374) · [SGLang output source](https://github.com/sgl-project/sglang/blob/v0.5.23/python/sglang/srt/entrypoints/harmony_utils.py#L385-L393)

The recipe tests exercise the MCP transport directly without a model server.

## Verify locally

```sh
uv run --locked python -m unittest discover -s tests -v
```

The tests use a local HTTP fixture in place of the Parallel API. They exercise the reference browser's link and citation handling, request and error handling, MCP tool discovery, and browser state isolation across SSE connections.

## License

[MIT](LICENSE)
