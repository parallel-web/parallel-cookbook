"""Small helpers for API Gateway HTTP API (payload format 2.0) events."""

from __future__ import annotations

import base64
import hmac
import json
from typing import Any

from . import config


def response(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def headers(event: dict[str, Any]) -> dict[str, str]:
    return {key.lower(): value for key, value in (event.get("headers") or {}).items()}


def raw_body(event: dict[str, Any]) -> bytes:
    """Return the exact bytes the caller sent. Signature checks need these, not re-serialized JSON."""
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(body)
    return body.encode("utf-8")


def json_body(event: dict[str, Any]) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw_body(event) or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def unauthorized_response(event: dict[str, Any]) -> dict[str, Any] | None:
    """Check ``Authorization: Bearer <ACCESS_TOKEN>``. Returns a 401 response, or None when allowed.

    Fails closed: a missing token configuration rejects every request.
    """
    expected = config.secrets().get("ACCESS_TOKEN", "")
    supplied = headers(event).get("authorization", "")
    scheme, _, token = supplied.partition(" ")
    if (
        expected
        and scheme.lower() == "bearer"
        and hmac.compare_digest(token.strip().encode(), expected.encode())
    ):
        return None
    return response(401, {"error": "unauthorized"})
