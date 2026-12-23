"""Vercel function: GET /api/config tells the page the claim cap and processors."""
import runs
from api._asgi import lifespan, respond


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        return await lifespan(scope, receive, send)
    if scope["type"] != "http":
        return
    await respond(send, 200, runs.public_config())
