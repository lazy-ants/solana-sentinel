"""Polling logic: turns RPC snapshots into balance-change and new-transaction events."""

from __future__ import annotations

from dataclasses import dataclass, field

from .rpc import MAX_SIGNATURES, SignatureInfo, SolanaRpc


@dataclass(frozen=True)
class Event:
    kind: str  # "balance_change" | "new_transactions"
    address: str
    detail: dict


@dataclass
class _State:
    balance: int
    latest: SignatureInfo | None  # newest transaction already seen, successful or not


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
                newest = self.rpc.get_signature_page(address, limit=1)
                self._state[address] = _State(balance, newest[0] if newest else None)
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

            new = self._transactions_since(address, previous.latest)
            signatures = [row.signature for row in new if not row.failed]
            if signatures:
                events.append(Event("new_transactions", address, {"signatures": signatures}))
            if new:
                previous.latest = new[0]
            previous.balance = balance
        return events

    def _transactions_since(self, address: str, seen: SignatureInfo | None) -> list[SignatureInfo]:
        """Every transaction newer than `seen`, newest first, failed ones included."""
        found: list[SignatureInfo] = []
        while True:
            page = self.rpc.get_signature_page(
                address,
                until=seen.signature if seen else None,
                before=found[-1].signature if found else None,
            )
            for row in page:
                # A node that lags behind may not know `seen` yet and then ignores `until`,
                # so older history has to be recognised here.
                if seen and (row.signature == seen.signature or row.slot < seen.slot):
                    return found
                found.append(row)
            if len(page) < MAX_SIGNATURES:
                return found
