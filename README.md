# solana-sentinel

[![CI](https://github.com/lazy-ants/solana-sentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/lazy-ants/solana-sentinel/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A small Python tool that watches Solana wallets over JSON-RPC and prints **balance changes** and
**new transactions** as JSON lines, ready for `jq` or a log shipper, or pushed to your own
HTTP endpoint.

> Solana *programs* (on-chain "contracts") are written in Rust/Anchor. This project is the
> off-chain side: monitoring and alerting for the accounts those programs touch.

```bash
pip install -e ".[dev]"
solana-sentinel So11111111111111111111111111111111111111112 \
    --rpc https://api.mainnet-beta.solana.com --interval 15 --threshold 0.1
```

```json
{"kind": "balance_change", "address": "So11…", "before": 1000000000, "after": 1500000000, "delta": 500000000, "delta_sol": "0.5"}
{"kind": "new_transactions", "address": "So11…", "signatures": ["5xK…", "3fQ…"]}
```

- The first poll only records a baseline; events start with the second poll.
- `--threshold` is in SOL; smaller changes are not reported but still update the baseline.
- Failed transactions are not reported; only `confirmed` data is used.
- All successful transactions since the previous poll are listed, newest first. After a burst the
  watcher reads the history in pages of 1000, so a very busy address costs extra RPC calls.
- Transient errors (HTTP 429/5xx, network errors, a page instead of JSON) are retried with
  exponential backoff; JSON-RPC errors and 4xx responses fail fast.
- If the first poll fails, the watcher stops. Later it prints a warning for each wallet it could not
  read, keeps watching, and reports what happened in the meantime once the node answers again.
- Exit codes: `0` ok, `1` the first poll failed, or the last one of `--rounds` was incomplete,
  `2` bad input.
- Amounts use integer lamports and `Decimal`, never floats.

## Webhooks

```bash
export SOLANA_SENTINEL_WEBHOOK_URL="https://example.com/hooks/solana"
export SOLANA_SENTINEL_WEBHOOK_SECRET="a-long-random-string"   # optional
solana-sentinel <ADDRESS>
```

Each event is still printed, and is also sent as a `POST` with the same JSON object as the body.
`--webhook URL` works too, but if the URL carries a token prefer the environment variable, which
does not show up in the process list. The body is the raw event, so services that expect their own
format (Slack, Telegram) need a small relay in between.

- Network errors, HTTP 429 and 5xx are retried twice with exponential backoff (10 s timeout per
  attempt). Other non-2xx responses are not retried, and redirects are not followed.
- A failed delivery prints a warning (without the URL) and watching continues. The event is not
  queued for later, so keep stdout if you cannot afford to lose it.
- With a secret set, requests carry `X-Sentinel-Timestamp` (Unix seconds) and
  `X-Sentinel-Signature: sha256=<hex>`, the HMAC-SHA256 of `<timestamp>.<raw body>`. Verify it
  with a constant-time comparison and reject old timestamps:

```python
expected = "sha256=" + hmac.new(
    secret.encode(), timestamp.encode() + b"." + raw_body, hashlib.sha256
).hexdigest()
ok = hmac.compare_digest(expected, signature) and abs(time.time() - int(timestamp)) < 300
```

## Library use

```python
from solana_sentinel.rpc import SolanaRpc
from solana_sentinel.watcher import WalletWatcher

watcher = WalletWatcher(SolanaRpc(), ["So11…"], threshold_lamports=100_000_000)
watcher.poll()  # baseline
events = watcher.poll()  # list[Event]
```

If a wallet cannot be read, `poll()` raises `RpcError` and changes nothing, so the next call reports
everything the failed one could not. Pass `on_error=lambda address, exc: ...` to skip only the wallet
that failed.

## Develop

```bash
pytest -q
ruff check .
docker build -t solana-sentinel . && docker run --rm solana-sentinel --rounds 1 <ADDRESS>
```

Tests run against an in-memory fake chain (`httpx.MockTransport`), no network needed.

## License

MIT © Lazy Ants
