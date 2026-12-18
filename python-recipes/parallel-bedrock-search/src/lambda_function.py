import json
import os
from urllib import error, request

import boto3
from botocore.exceptions import BotoCoreError, ClientError

fields = {
    "query": {"type": "string", "description": "Short search terms"},
    "objective": {"type": "string", "description": "What to find"},
}
tool = {
    "name": "parallel_search",
    "description": "Search the public web. Only send public data.",
    "inputSchema": {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    },
}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def search(query, objective):
    max_results = int(os.environ["PARALLEL_MAX_RESULTS"])
    secret = boto3.client("secretsmanager").get_secret_value(
        SecretId=os.environ["SECRET_ARN"]
    )
    body = {
        "mode": os.environ["PARALLEL_SEARCH_MODE"],
        "objective": objective,
        "search_queries": [query],
        "advanced_settings": {"max_results": max_results},
    }
    req = request.Request(
        "https://api.parallel.ai/v1/search",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "x-api-key": secret["SecretString"],
        },
    )
    opener = request.build_opener(NoRedirect)
    with opener.open(req, timeout=10) as response:
        data = json.load(response)
    results = [
        {
            "url": r["url"],
            "title": r.get("title"),
            "excerpt": " ".join(r.get("excerpts") or [])[:1200],
        }
        for r in data["results"][:max_results]
    ]
    return json.dumps({"search_id": data["search_id"], "results": results})


def lambda_handler(event, context):
    if not isinstance(event, dict) or not isinstance(event.get("method"), str):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request"},
        }
    reply = {"jsonrpc": "2.0", "id": event.get("id")}
    if event["method"] == "initialize":
        return {
            **reply,
            "result": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "parallel-search", "version": "1.0"},
            },
        }
    if event["method"] == "notifications/initialized":
        return None
    if event["method"] == "tools/list":
        return {**reply, "result": {"tools": [tool]}}
    if event["method"] != "tools/call":
        return {**reply, "error": {"code": -32601, "message": "Unknown method"}}
    params = event.get("params")
    if not isinstance(params, dict) or params.get("name") != tool["name"]:
        return {**reply, "error": {"code": -32602, "message": "Invalid input"}}
    args = params.get("arguments")
    if (
        not isinstance(args, dict)
        or args.keys() != fields.keys()
        or not all(
            isinstance(v, str) and len(v) <= 800 and v.strip() for v in args.values()
        )
    ):
        return {**reply, "error": {"code": -32602, "message": "Invalid input"}}
    try:
        text, failed = search(**args), False
    except error.HTTPError as e:
        text, failed = f"Search HTTP {e.code}", True
    except (ClientError, BotoCoreError, OSError, KeyError, ValueError, TypeError):
        text, failed = "Check secret access and network connectivity", True
    content = [{"type": "text", "text": text}]
    return {**reply, "result": {"content": content, "isError": failed}}
