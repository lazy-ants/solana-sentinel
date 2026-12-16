from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence

from . import __version__
from .address import is_valid_address
from .rpc import RpcError, SolanaRpc
from .units import format_sol, sol_to_lamports
from .watcher import WalletWatcher


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="solana-sentinel", description="Watch Solana wallets.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("addresses", nargs="+", help="wallet addresses (base58)")
    p.add_argument("--rpc", default="https://api.mainnet-beta.solana.com", help="JSON-RPC URL")
    p.add_argument("--interval", type=float, default=15.0, help="seconds between polls")
    p.add_argument("--threshold", default="0", help="minimum balance change in SOL to report")
    p.add_argument("--rounds", type=int, default=0, help="stop after N polls (0 = run forever)")
    return p


def main(argv: Sequence[str] | None = None, rpc: SolanaRpc | None = None) -> int:
    args = build_parser().parse_args(argv)

    bad = [a for a in args.addresses if not is_valid_address(a)]
    if bad:
        print(f"error: invalid address: {', '.join(bad)}", file=sys.stderr)
        return 2
    try:
        threshold = sol_to_lamports(args.threshold)
    except Exception:
        print(f"error: invalid threshold: {args.threshold}", file=sys.stderr)
        return 2

    watcher = WalletWatcher(rpc or SolanaRpc(args.rpc), args.addresses, threshold)
    round_number = 0
    try:
        while True:
            round_number += 1
            for event in watcher.poll():
                line = {"kind": event.kind, "address": event.address, **event.detail}
                if event.kind == "balance_change":
                    line["delta_sol"] = format_sol(event.detail["delta"])
                print(json.dumps(line), flush=True)
            if args.rounds and round_number >= args.rounds:
                return 0
            time.sleep(args.interval)
    except RpcError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
