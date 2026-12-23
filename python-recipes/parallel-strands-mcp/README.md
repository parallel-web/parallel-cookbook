# Web Search with Strands Agents

Connect a Python Strands agent to Parallel MCP so it can find sources and read
them. The example finds Python's proposal for inline script metadata and fetches
the top result.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run
these commands from the root of a cloned Parallel Cookbook:

```sh
cd python-recipes/parallel-strands-mcp
uv run --locked python search_and_fetch.py
```

You should see `web_fetch` and `web_search` listed, followed by the fetched
page's title, URL, and an excerpt when one is available. This run calls both
tools directly without an AWS account or model credentials.

## Let a Strands agent call the tools

If your AWS credentials and Region are configured for
[Strands' default Amazon Bedrock provider](https://strandsagents.com/docs/user-guide/sdk/model-providers/amazon-bedrock/),
run this from the same directory. This step invokes your configured model and
can incur model charges.

```sh
uv run --locked python - <<'PY'
from strands import Agent
from search_and_fetch import parallel_client

agent = Agent(tools=[parallel_client()])
agent(
    "Use web_search to find the official Python proposal for inline script "
    "metadata. Use web_fetch to read it, then explain how the metadata is "
    "delimited and cite the source URL."
)
PY
```

## How it works

- The SDK's `MCPClient` connects to `https://mcp.parallel.ai/mcp` over Streamable
  HTTP. The tool filter exposes `web_search` and `web_fetch` to the agent.
- `web_search` takes an objective and short keyword queries. The script passes
  the first result's URL to `web_fetch` for page excerpts.
- Parallel MCP allows anonymous calls at lower rate limits. If you set
  `PARALLEL_API_KEY`, the client sends it as a Bearer token, and calls use your
  account's limits and pricing.

See the [Parallel MCP quickstart](https://docs.parallel.ai/integrations/mcp/quickstart)
for authentication details and the
[Strands MCP tools guide](https://strandsagents.com/docs/user-guide/sdk/tools/mcp-tools/)
for more client options. For AWS-managed credentials, see the separate
[AgentCore Gateway guide](https://docs.parallel.ai/integrations/aws-bedrock-agentcore).

## License

[MIT](LICENSE).
