# solana-sentinel

[![CI](https://github.com/lazy-ants/solana-sentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/lazy-ants/solana-sentinel/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A small Python tool that watches Solana wallets over JSON-RPC and prints **balance changes** and
**new transactions** as JSON lines, ready for `jq`, a log shipper or a Telegram webhook.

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
- Failed transactions are ignored; only `confirmed` data is used.
- Transient errors (HTTP 429/5xx, network errors) are retried with exponential backoff;
  JSON-RPC errors and 4xx responses fail fast. Exit codes: `0` ok, `1` RPC failure, `2` bad input.
- Amounts use integer lamports and `Decimal`, never floats.

## Library use

```python
from solana_sentinel.rpc import SolanaRpc
from solana_sentinel.watcher import WalletWatcher

watcher = WalletWatcher(SolanaRpc(), ["So11…"], threshold_lamports=100_000_000)
watcher.poll()  # baseline
events = watcher.poll()  # list[Event]
```

## Develop

```bash
pytest -q
ruff check .
docker build -t solana-sentinel . && docker run --rm solana-sentinel --rounds 1 <ADDRESS>
```

Tests run against an in-memory fake chain (`httpx.MockTransport`), no network needed.

## License

MIT © Lazy Ants Agency
