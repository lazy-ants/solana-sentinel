"""Delivery of events to an HTTP endpoint, optionally signed with HMAC-SHA256."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable

import httpx

SIGNATURE_HEADER = "X-Sentinel-Signature"
TIMESTAMP_HEADER = "X-Sentinel-Timestamp"


class WebhookError(Exception):
    """An event could not be delivered. The message never contains the URL or the secret."""


def is_valid_webhook_url(url: str) -> bool:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.host)


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """Signature over "<timestamp>.<body>", so a captured request cannot be re-dated."""
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return f"sha256={digest.hexdigest()}"


class Webhook:
    def __init__(
        self,
        url: str,
        secret: str | None = None,
        client: httpx.Client | None = None,
        retries: int = 2,
        backoff: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._url = url
        self._secret = secret
        self._client = client or httpx.Client(timeout=10.0)
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep
        self._clock = clock

    def send(self, payload: dict) -> None:
        """POST one event. Retries network errors, 429 and 5xx; other statuses fail at once."""
        body = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        if self._secret:
            timestamp = str(int(self._clock()))
            headers[TIMESTAMP_HEADER] = timestamp
            headers[SIGNATURE_HEADER] = sign(self._secret, timestamp, body)

        reason = ""
        for attempt in range(self._retries + 1):
            if attempt:
                self._sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = self._client.post(self._url, content=body, headers=headers)
            except httpx.HTTPError as exc:
                reason = type(exc).__name__  # str(exc) may include the URL and its token
                continue
            if response.is_success:
                return
            reason = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        raise WebhookError(f"webhook delivery failed: {reason}")
