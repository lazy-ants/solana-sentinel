"""Small JSON-RPC client for the Solana endpoints the watcher needs."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RpcError(Exception):
    """The node answered with a JSON-RPC error or the request kept failing."""


class SolanaRpc:
    def __init__(
        self,
        url: str = "https://api.mainnet-beta.solana.com",
        *,
        client: httpx.Client | None = None,
        retries: int = 3,
        backoff: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = url
        self._client = client or httpx.Client(timeout=10.0)
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep
        self._next_id = 0

    def _call(self, method: str, params: list[Any]) -> Any:
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}

        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            if attempt:
                self._sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = self._client.post(self._url, json=payload)
            except httpx.TransportError as exc:
                last_error = exc
                continue
            if response.status_code in RETRYABLE_STATUS:
                last_error = RpcError(f"HTTP {response.status_code}")
                continue
            if response.status_code >= 400:
                raise RpcError(f"HTTP {response.status_code}")

            body = response.json()
            if "error" in body:
                err = body["error"]
                raise RpcError(f"{method}: {err.get('message', err)} (code {err.get('code')})")
            return body["result"]

        raise RpcError(f"{method} failed after {self._retries + 1} attempts: {last_error}")

    def get_balance(self, address: str) -> int:
        """Balance in lamports (confirmed commitment)."""
        result = self._call("getBalance", [address, {"commitment": "confirmed"}])
        return int(result["value"])

    def get_signatures(
        self, address: str, *, limit: int = 20, until: str | None = None
    ) -> list[str]:
        """Newest-first transaction signatures; `until` stops at an already-seen signature."""
        options: dict[str, Any] = {"limit": limit, "commitment": "confirmed"}
        if until:
            options["until"] = until
        rows = self._call("getSignaturesForAddress", [address, options])
        return [row["signature"] for row in rows if row.get("err") is None]
