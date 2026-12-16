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
