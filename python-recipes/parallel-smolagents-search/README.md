# Web search in smolagents

Give a smolagents agent web search with links and excerpts it can cite. The tool uses the hosted Parallel MCP server with no Parallel account or API key.

## Run a search

From the root of the Cookbook, run the following with [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```sh
cd python-recipes/parallel-smolagents-search
uv run --locked tool.py \
  "Find the release announcement and official documentation for Python 3.13." \
  "Python 3.13 release announcement" \
  "site:python.org Python 3.13 whats new"
```

The result includes clickable source URLs and excerpts. You can run this check without a model. Anonymous search is [rate-limited](https://docs.parallel.ai/integrations/mcp/quickstart#authentication).

## Add it to an agent

Pass the tool to a smolagents `ToolCallingAgent` with your own model. To use the example below, set `HF_MODEL_ID` to a model that supports tool calls through Hugging Face Inference Providers, set `HF_TOKEN` for inference, and run the code with `uv run --locked python` from this directory.

```python
import os

from smolagents import InferenceClientModel, ToolCallingAgent

from tool import ParallelSearchTool

model = InferenceClientModel(model_id=os.environ["HF_MODEL_ID"])
agent = ToolCallingAgent(tools=[ParallelSearchTool()], model=model)
answer = agent.run(
    "What changed in the Python 3.13 interactive interpreter? "
    "Search the web and cite the official release notes and documentation."
)
print(answer)
```

`ParallelSearchTool` opens a Streamable HTTP session for each call and exposes only Parallel's `web_search`. The objective tells search what to find. The query lines supply short keywords for retrieval. The tool keeps the source URLs and excerpts together in its Markdown output.

## Verify locally

```sh
uv run --locked python -m unittest discover -s tests -v
```

The tests run offline and cover the agent-to-tool call, MCP responses, and loading the tool through smolagents' Hub loader.

## Publish as a Hub tool

For a reviewed release, use a Gradio Space under the maintaining Hugging Face organization. The smolagents loader reads `tool.py` directly, so stage the same source alongside the Space app.

```sh
SPACE_DIR="$(mktemp -d)"
cp tool.py LICENSE "$SPACE_DIR/"
uv run --locked python - "$SPACE_DIR" <<'PY'
import sys
import tomllib
from pathlib import Path

space = Path(sys.argv[1])
dependencies = tomllib.loads(Path("pyproject.toml").read_text())["project"]["dependencies"]
# FastAPI 0.165 uses the logging API from OpenTelemetry 1.45.
dependencies.append("opentelemetry-api<1.46")
(space / "requirements.txt").write_text("\n".join(dependencies) + "\n")
PY
cat > "$SPACE_DIR/app.py" <<'PY'
import gradio as gr

from tool import ParallelSearchTool

tool = ParallelSearchTool()


def search(objective, queries):
    return tool(objective=objective, queries=queries)


gr.Interface(
    fn=search,
    inputs=[
        gr.Textbox(label="Search objective"),
        gr.Textbox(label="Keyword queries", lines=3, info="Enter one query per line."),
    ],
    outputs=gr.Markdown(label="Sources"),
    title="Parallel web search",
    description=tool.description,
    api_name=tool.name,
).launch()
PY
cat > "$SPACE_DIR/README.md" <<'MD'
---
title: Parallel Web Search
sdk: gradio
sdk_version: "6.20.0"
python_version: "3.12"
app_file: app.py
license: mit
---

Search the web with Parallel and get links and excerpts. See the [smolagents recipe](https://github.com/parallel-web/parallel-cookbook/tree/main/python-recipes/parallel-smolagents-search) for setup and agent examples.
MD
```

Add the staged files to the Space and verify a search with two keyword lines in the running app. For use in another project, install the recipe dependencies from `pyproject.toml`, review the Space's `tool.py`, then load the reviewed commit using `load_tool(space_id, revision=commit_sha, trust_remote_code=True)`. This executes the Space's tool code locally.

## License

[MIT](LICENSE)
