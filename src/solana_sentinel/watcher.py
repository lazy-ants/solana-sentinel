"""Polling logic: turns RPC snapshots into balance-change and new-transaction events."""

from __future__ import annotations

from dataclasses import dataclass, field

from .rpc import SolanaRpc


@dataclass(frozen=True)
class Event:
    kind: str  # "balance_change" | "new_transactions"
    address: str
    detail: dict


@dataclass
class _State:
    balance: int
    last_signature: str | None


@dataclass
class WalletWatcher:
    rpc: SolanaRpc
    addresses: list[str]
    threshold_lamports: int = 0
    _state: dict[str, _State] = field(default_factory=dict, init=False)

    def poll(self) -> list[Event]:
        """One polling round. The first round only records a baseline and emits nothing."""
        events: list[Event] = []
        for address in self.addresses:
            balance = self.rpc.get_balance(address)
            previous = self._state.get(address)

            if previous is None:
                signatures = self.rpc.get_signatures(address, limit=1)
                self._state[address] = _State(balance, signatures[0] if signatures else None)
                continue

            delta = balance - previous.balance
            if delta != 0 and abs(delta) >= self.threshold_lamports:
                events.append(
                    Event(
                        "balance_change",
                        address,
                        {"before": previous.balance, "after": balance, "delta": delta},
                    )
                )

            new = self.rpc.get_signatures(address, until=previous.last_signature)
            if new:
                events.append(Event("new_transactions", address, {"signatures": new}))
                previous.last_signature = new[0]
            previous.balance = balance
        return events
