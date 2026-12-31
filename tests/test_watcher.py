import pytest

from solana_sentinel.rpc import RpcError
from solana_sentinel.watcher import WalletWatcher

from .conftest import ADDR, OTHER


def test_first_poll_is_a_silent_baseline(chain, rpc):
    chain.balances[ADDR] = 1_000
    chain.signatures[ADDR] = ["s1"]
    w = WalletWatcher(rpc, [ADDR])
    assert w.poll() == []


def test_balance_change_and_new_transactions(chain, rpc):
    chain.balances[ADDR] = 1_000
    chain.signatures[ADDR] = ["s1"]
    w = WalletWatcher(rpc, [ADDR])
    w.poll()

    chain.balances[ADDR] = 2_500
    chain.signatures[ADDR] = ["s3", "s2", "s1"]
    events = w.poll()

    assert [e.kind for e in events] == ["balance_change", "new_transactions"]
    assert events[0].detail == {"before": 1_000, "after": 2_500, "delta": 1_500}
    assert events[1].detail["signatures"] == ["s3", "s2"]


def test_no_events_when_nothing_changed(chain, rpc):
    chain.balances[ADDR] = 5
    chain.signatures[ADDR] = ["s1"]
    w = WalletWatcher(rpc, [ADDR])
    w.poll()
    assert w.poll() == []


def test_threshold_filters_small_changes_but_tracks_balance(chain, rpc):
    chain.balances[ADDR] = 1_000
    w = WalletWatcher(rpc, [ADDR], threshold_lamports=500)
    w.poll()

    chain.balances[ADDR] = 1_400  # +400, below threshold
    assert w.poll() == []

    chain.balances[ADDR] = 1_900  # +500 relative to the *latest* balance
    events = w.poll()
    assert events[0].detail["delta"] == 500


def test_negative_delta_is_reported(chain, rpc):
    chain.balances[ADDR] = 10_000
    w = WalletWatcher(rpc, [ADDR], threshold_lamports=1)
    w.poll()
    chain.balances[ADDR] = 4_000
    assert w.poll()[0].detail["delta"] == -6_000


def test_multiple_wallets_are_independent(chain, rpc):
    chain.balances.update({ADDR: 1, OTHER: 1})
    w = WalletWatcher(rpc, [ADDR, OTHER])
    w.poll()
    chain.balances[OTHER] = 99
    events = w.poll()
    assert [(e.kind, e.address) for e in events] == [("balance_change", OTHER)]


def test_wallet_without_history_gets_first_signature_later(chain, rpc):
    chain.balances[ADDR] = 1
    w = WalletWatcher(rpc, [ADDR])
    w.poll()  # no signatures yet
    chain.signatures[ADDR] = ["s1"]
    events = w.poll()
    assert events[0].kind == "new_transactions"
    assert events[0].detail["signatures"] == ["s1"]


def test_failed_newest_transaction_at_start_does_not_replay_history(chain, rpc):
    chain.signatures[ADDR] = ["s3", "s2", "s1"]
    chain.failed = {"s3"}
    w = WalletWatcher(rpc, [ADDR])
    w.poll()
    assert w.poll() == []

    chain.signatures[ADDR] = ["s4", "s3", "s2", "s1"]
    assert w.poll()[0].detail["signatures"] == ["s4"]


def test_failed_transactions_are_not_reported_and_not_read_again(chain, rpc):
    chain.signatures[ADDR] = ["s1"]
    w = WalletWatcher(rpc, [ADDR])
    w.poll()

    chain.signatures[ADDR] = ["s2", "s1"]
    chain.failed = {"s2"}
    assert w.poll() == []

    w.poll()
    assert chain.calls[-1][1][1]["until"] == "s2"


def test_burst_larger_than_a_page_is_reported_in_full(chain, rpc):
    chain.signatures[ADDR] = ["s0"]
    w = WalletWatcher(rpc, [ADDR])
    w.poll()

    burst = [f"s{i}" for i in range(2_500, 0, -1)]
    chain.signatures[ADDR] = [*burst, "s0"]
    assert w.poll()[0].detail["signatures"] == burst
    assert w.poll() == []


def test_node_that_does_not_know_the_last_signature_does_not_replay_history(chain, rpc):
    chain.signatures[ADDR] = ["s3", "s2", "s1"]
    w = WalletWatcher(rpc, [ADDR])
    w.poll()

    chain.signatures[ADDR] = ["s2", "s1"]  # answered by a node that lags behind
    assert w.poll() == []

    chain.signatures[ADDR] = ["s4", "s3", "s2", "s1"]
    assert w.poll()[0].detail["signatures"] == ["s4"]


def test_a_repeated_address_is_reported_once(chain, rpc):
    w = WalletWatcher(rpc, [ADDR, ADDR])
    w.poll()
    chain.balances[ADDR] = 5
    assert len(w.poll()) == 1


def _both_wallets_change_while_one_is_down(chain, rpc):
    chain.signatures = {ADDR: ["a1"], OTHER: ["b1"]}
    w = WalletWatcher(rpc, [ADDR, OTHER])
    w.poll()
    chain.balances = {ADDR: 5, OTHER: 7}
    chain.signatures = {ADDR: ["a2", "a1"], OTHER: ["b2", "b1"]}
    chain.down = {("getSignaturesForAddress", OTHER)}  # its balance can still be read
    return w


def test_a_failed_poll_changes_nothing_so_the_next_one_reports_everything(chain, rpc):
    w = _both_wallets_change_while_one_is_down(chain, rpc)
    with pytest.raises(RpcError):
        w.poll()

    chain.down = set()
    assert [(e.kind, e.address) for e in w.poll()] == [
        ("balance_change", ADDR),
        ("new_transactions", ADDR),
        ("balance_change", OTHER),
        ("new_transactions", OTHER),
    ]
    assert w.poll() == []


def test_on_error_skips_only_the_wallet_that_failed(chain, rpc):
    w = _both_wallets_change_while_one_is_down(chain, rpc)
    errors = []
    events = w.poll(on_error=lambda address, exc: errors.append((address, str(exc))))
    assert [(e.kind, e.address) for e in events] == [
        ("balance_change", ADDR),
        ("new_transactions", ADDR),
    ]
    assert errors == [(OTHER, "HTTP 403")]

    chain.down = set()
    assert [(e.kind, e.address) for e in w.poll()] == [
        ("balance_change", OTHER),
        ("new_transactions", OTHER),
    ]
