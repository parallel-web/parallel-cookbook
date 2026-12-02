import base64
import hashlib
import hmac

import pytest

from app.webhook_verify import WebhookVerificationError, verify

KEY = b"super-secret-signing-key"
SECRET = "whsec_" + base64.b64encode(KEY).decode()
BODY = b'{"type":"task_run.status","data":{"run_id":"trun_1","status":"completed"}}'
NOW = 1_800_000_000


def sign(key: bytes, body: bytes = BODY, webhook_id: str = "msg_1", ts: int = NOW) -> dict[str, str]:
    digest = hmac.new(key, f"{webhook_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    return {
        "webhook-id": webhook_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
    }


def test_accepts_a_valid_standard_webhooks_signature() -> None:
    verify(BODY, sign(KEY), SECRET, now=NOW)


def test_accepts_a_legacy_raw_secret_signature() -> None:
    raw_secret = "legacy-plain-secret"
    verify(BODY, sign(raw_secret.encode()), raw_secret, now=NOW)


def test_accepts_any_matching_signature_during_secret_rotation() -> None:
    headers = sign(KEY)
    headers["webhook-signature"] = "v1,b2xkLXNpZ25hdHVyZQ== " + headers["webhook-signature"]
    verify(BODY, headers, SECRET, now=NOW)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda h, b: (h, b + b" "),  # body changed by one byte
        lambda h, b: ({**h, "webhook-id": "msg_2"}, b),  # id swapped
        lambda h, b: ({**h, "webhook-signature": h["webhook-signature"].replace("v1,", "v2,")}, b),
        lambda h, b: ({**h, "webhook-signature": "v1,not base64!"}, b),
    ],
)
def test_rejects_tampered_requests(mutate) -> None:
    headers, body = mutate(sign(KEY), BODY)
    with pytest.raises(WebhookVerificationError):
        verify(body, headers, SECRET, now=NOW)


def test_rejects_wrong_secret() -> None:
    with pytest.raises(WebhookVerificationError):
        verify(BODY, sign(b"another-key"), SECRET, now=NOW)


def test_rejects_replayed_deliveries() -> None:
    with pytest.raises(WebhookVerificationError, match="replay"):
        verify(BODY, sign(KEY, ts=NOW - 301), SECRET, now=NOW)


@pytest.mark.parametrize("missing", ["webhook-id", "webhook-timestamp", "webhook-signature"])
def test_rejects_missing_headers(missing: str) -> None:
    headers = sign(KEY)
    del headers[missing]
    with pytest.raises(WebhookVerificationError):
        verify(BODY, headers, SECRET, now=NOW)


def test_fails_closed_without_a_secret() -> None:
    with pytest.raises(WebhookVerificationError, match="not configured"):
        verify(BODY, sign(KEY), "", now=NOW)
