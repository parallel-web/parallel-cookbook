# Web search and fetch with Pydantic AI

Find Python’s inline script metadata specification and read the section that defines its delimiters.

## What it shows

- Run a Pydantic AI agent with keyless [Parallel MCP](https://docs.parallel.ai/integrations/mcp/quickstart).
- Use the same tool names with the [Search](https://docs.parallel.ai/search/best-practices) and [Extract](https://docs.parallel.ai/extract/best-practices) APIs.

## Quick start

From the repository root, run the example with [uv](https://docs.astral.sh/uv/) and Python 3.11 or later.

```sh
cd python-recipes/parallel-pydantic-ai
uv run --locked python demo.py
```

You’ll see a source URL and an excerpt. The demo uses Pydantic AI’s `FunctionModel` to choose the tool calls, so it needs no model credentials. The web calls are live and subject to anonymous rate limits.

To try the direct APIs, set `PARALLEL_API_KEY` in your shell and run `uv run --locked python demo.py --direct`. Standard API charges apply. To test the direct path offline, run `uv run --locked python -m unittest`.

## How it works

`demo.py` calls `web_search` with a goal and two keyword queries. It passes the first result’s URL and the same queries to `web_fetch`. Both calls share one session.

In your application, pass a configured Pydantic AI model to either factory in `research.py`. The following example assumes you’ve already set up `model`.

```python
from research import mcp_agent

agent = mcp_agent(model)
result = agent.run_sync("Find and read PEP 723. Cite the block delimiters.")
print(result.output)
```

For direct access, use `api_agent(model, client, model.model_name)` with a `parallel.Parallel` client. Create an agent per research task to give each task a new session ID. Adjust `mode` in `research.py` if you need a different balance of latency and result quality.

## License

[MIT](LICENSE)
