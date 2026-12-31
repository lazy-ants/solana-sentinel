from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Sequence

from . import __version__
from .address import is_valid_address
from .rpc import RpcError, SolanaRpc
from .units import format_sol, sol_to_lamports
from .watcher import WalletWatcher
from .webhook import Webhook, WebhookError, is_valid_webhook_url


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="solana-sentinel", description="Watch Solana wallets.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("addresses", nargs="+", help="wallet addresses (base58)")
    p.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="JSON-RPC URL")
    p.add_argument("--interval", type=float, default=15.0, help="seconds between polls")
    p.add_argument("--threshold", default="0", help="minimum balance change in SOL to report")
    p.add_argument("--rounds", type=int, default=0, help="stop after N polls (0 = run forever)")
    p.add_argument(
        "--webhook",
        help="POST each event to this URL (or set SOLANA_SENTINEL_WEBHOOK_URL); "
        "set SOLANA_SENTINEL_WEBHOOK_SECRET to sign requests",
    )
    return p


def main(
    argv: Sequence[str] | None = None,
    rpc: SolanaRpc | None = None,
    webhook: Webhook | None = None,
) -> int:
    args = build_parser().parse_args(argv)

    bad = [a for a in args.addresses if not is_valid_address(a)]
    if bad:
        print(f"error: invalid address: {', '.join(bad)}", file=sys.stderr)
        return 2
    if not (math.isfinite(args.interval) and args.interval >= 0):
        print(f"error: invalid interval: {args.interval}", file=sys.stderr)
        return 2
    if args.rounds < 0:
        print(f"error: invalid rounds: {args.rounds}", file=sys.stderr)
        return 2
    try:
        threshold = sol_to_lamports(args.threshold)
        if threshold < 0:
            raise ValueError("negative")
    except Exception:
        print(f"error: invalid threshold: {args.threshold}", file=sys.stderr)
        return 2

    url = args.webhook or os.environ.get("SOLANA_SENTINEL_WEBHOOK_URL")
    if url:
        if not is_valid_webhook_url(url):
            print("error: webhook URL must be an http(s) URL", file=sys.stderr)
            return 2
        webhook = webhook or Webhook(url, os.environ.get("SOLANA_SENTINEL_WEBHOOK_SECRET"))

    watcher = WalletWatcher(rpc or SolanaRpc(args.rpc), args.addresses, threshold)
    round_number = 0
    failed: list[str] = []

    def keep_watching(address: str, exc: RpcError) -> None:
        failed.append(address)
        print(f"warning: {address}: {exc}; will try again", file=sys.stderr)

    try:
        while True:
            round_number += 1
            failed.clear()
            # Without a baseline there is nothing to watch, and the cause is usually a wrong URL or
            # key, so the first round has to succeed. Later failures are outages to sit out.
            for event in watcher.poll(on_error=keep_watching if round_number > 1 else None):
                line = {"kind": event.kind, "address": event.address, **event.detail}
                if event.kind == "balance_change":
                    line["delta_sol"] = format_sol(event.detail["delta"])
                print(json.dumps(line), flush=True)
                if url and webhook:
                    try:
                        webhook.send(line)
                    except WebhookError as exc:
                        print(f"warning: {exc}", file=sys.stderr)
            if args.rounds and round_number >= args.rounds:
                return 1 if failed else 0
            time.sleep(args.interval)
    except RpcError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
