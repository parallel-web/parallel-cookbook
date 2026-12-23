# Structured web research with Pydantic AI

Find Python’s inline script metadata specification and return its block delimiters, the source URL, and a supporting quote as a Pydantic object.

## Quick start

With [uv](https://docs.astral.sh/uv/) and Python 3.11 or later, run these commands from the repository root.

```sh
cd python-recipes/parallel-pydantic-ai
uv run --locked python demo.py
```

No credentials are required. Pydantic AI’s `FunctionModel` runs a scripted search and fetch without model inference. The web calls use [Parallel MCP](https://docs.parallel.ai/integrations/mcp/quickstart) and are subject to anonymous rate limits.

The demo prints a `BlockDelimiters` object as JSON. Here’s a sample with the quote shortened.

```json
{
  "source": "https://packaging.python.org/en/latest/specifications/inline-script-metadata",
  "opening": "# /// TYPE",
  "closing": "# ///",
  "evidence": "`# /// TYPE` where `TYPE` determines how to process the content. ... Block MUST end with the line `# ///`"
}
```

`TYPE` is a placeholder. A script metadata block starts with `# /// script`.

## How it works

1. `web_search` looks for the Python packaging specification or PEP 723. The demo skips unrelated results even if they rank first.
2. `web_fetch` reads the selected page with the same queries and session. The demo looks through the excerpts for a paragraph quoting both delimiters. If the source or passage is missing, it raises an error.
3. Pydantic AI validates the output against `BlockDelimiters`. Your code can read `result.output.opening` and `result.output.source` directly.

## Use your own model

The two factories in `research.py` expose the same tools. The snippets below assume you’ve installed your provider’s dependencies and configured a Pydantic AI `model` that supports tool calls and structured output. Your model chooses the calls and extracts the fields. The scripted demo’s URL and passage checks are specific to `FunctionModel`.

### Keyless MCP

Use MCP for server-managed tools without a Parallel account.

```python
from demo import QUESTION, BlockDelimiters
from research import mcp_agent

agent = mcp_agent(model)
result = agent.run_sync(QUESTION, output_type=BlockDelimiters)
print(result.output.opening, result.output.source)
```

### Direct SDK

Use the SDK to control the tool definitions and [Search](https://docs.parallel.ai/search/best-practices) and [Extract](https://docs.parallel.ai/extract/best-practices) settings. Set `PARALLEL_API_KEY` in your shell. Standard API charges apply. To try this path without model inference, run `uv run --locked python demo.py --direct`.

```python
from parallel import Parallel

from demo import QUESTION, BlockDelimiters
from research import api_agent

with Parallel() as client:
    agent = api_agent(model, client, model.model_name)
    result = agent.run_sync(QUESTION, output_type=BlockDelimiters)
    print(result.output.opening, result.output.source)
```

Create a new direct agent for each research task. Its tools share one session ID across calls. The keyless demo instead forwards the session ID returned by MCP.

## Offline tests

Run `uv run --locked python -m unittest` to check source selection, session reuse, error handling, and typed output with simulated MCP responses and a mocked SDK transport.

## License

[MIT](LICENSE)
