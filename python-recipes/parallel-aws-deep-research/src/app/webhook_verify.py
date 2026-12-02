"""Verify Parallel webhook signatures (Standard Webhooks scheme).

Parallel signs each delivery with HMAC-SHA256 over
``"{webhook-id}.{webhook-timestamp}.{raw body}"`` and sends the result in the
``webhook-signature`` header as one or more space-separated ``v1,<base64>``
entries (more than one only while a secret is being rotated).

The signing key is your account webhook secret from platform.parallel.ai. A
``whsec_``-prefixed secret is base64-decoded into the key, as Standard Webhooks
specifies. The raw secret string is also accepted as a key, which matches older
Parallel secrets.

Standard library only, so it is easy to test and has nothing to install.
Callers must fail closed: any ``WebhookVerificationError`` means respond 401.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time
from collections.abc import Mapping

DEFAULT_TOLERANCE_SECONDS = 300


class WebhookVerificationError(Exception):
    """The request is not a verifiable Parallel webhook delivery."""


def _candidate_keys(secret: str) -> list[bytes]:
    keys: list[bytes] = []
    if secret.startswith("whsec_"):
        try:
            decoded = base64.b64decode(secret[len("whsec_") :], validate=True)
        except (binascii.Error, ValueError):
            decoded = b""
        if decoded:
            keys.append(decoded)
    keys.append(secret.encode("utf-8"))
    return keys


def verify(
    body: bytes,
    headers: Mapping[str, str],
    secret: str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: int | None = None,
) -> None:
    """Return None when the delivery is authentic, otherwise raise.

    ``headers`` must use lowercase keys (API Gateway HTTP APIs already lowercase them).
    """
    if not secret:
        raise WebhookVerificationError("webhook secret is not configured")

    webhook_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signature_header = headers.get("webhook-signature")
    if not (webhook_id and timestamp and signature_header):
        raise WebhookVerificationError("missing webhook-id, webhook-timestamp or webhook-signature")

    try:
        sent_at = int(timestamp)
    except ValueError as exc:
        raise WebhookVerificationError("webhook-timestamp is not an integer") from exc
    current = int(time.time()) if now is None else now
    if abs(current - sent_at) > tolerance_seconds:
        raise WebhookVerificationError("webhook-timestamp is outside the replay window")

    signed = f"{webhook_id}.{timestamp}.".encode() + body
    expected = [hmac.new(key, signed, hashlib.sha256).digest() for key in _candidate_keys(secret)]

    for entry in signature_header.split():
        version, _, encoded = entry.partition(",")
        if version != "v1" or not encoded:
            continue
        try:
            provided = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            continue
        if any(hmac.compare_digest(provided, digest) for digest in expected):
            return
    raise WebhookVerificationError("no matching v1 signature")
