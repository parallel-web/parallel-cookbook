"""Vercel function: POST /api/substantiate streams NDJSON events for one run (see runs.py)."""
import asyncio
import json

import runs
from api._asgi import lifespan, read_body, respond, same_site


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        return await lifespan(scope, receive, send)
    if scope["type"] != "http":
        return
    headers = {name.decode().lower(): value.decode() for name, value in scope["headers"]}
    if scope["method"] != "POST":
        return await respond(send, 405, {"error": "Use POST."})
    if not same_site(headers):
        return await respond(send, 403, {"error": "Cross-site requests are not allowed."})
    try:
        product, page, limit, processor = runs.parse_request(await read_body(receive))
    except ValueError as exc:
        return await respond(send, 400, {"error": str(exc)})
    if limited := runs.LIMITER.check("run:" + runs.client_ip(headers), runs.RUN_LIMIT, runs.RUN_WINDOW_S):
        return await respond(send, 429, {"error": limited})

    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"application/x-ndjson"), (b"cache-control", b"no-store")]})
    loop = asyncio.get_running_loop()
    events = runs.events(product, page, limit, processor)
    while (event := await loop.run_in_executor(None, next, events, None)) is not None:
        await send({"type": "http.response.body", "body": (json.dumps(event) + "\n").encode(), "more_body": True})
    await send({"type": "http.response.body", "body": b""})
