import json

import pytest

from solana_sentinel.cli import main

from .conftest import ADDR, OTHER


def test_rejects_invalid_address(capsys):
    assert main(["not-an-address"]) == 2
    assert "invalid address" in capsys.readouterr().err


def test_rejects_invalid_threshold(capsys):
    assert main([ADDR, "--threshold", "abc"]) == 2
    assert "invalid threshold" in capsys.readouterr().err


def test_prints_json_lines_for_events(chain, rpc, capsys, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _s: None)
    chain.balances[ADDR] = 1_000_000_000
    chain.signatures[ADDR] = ["s1"]

    original = rpc.get_balance
    state = {"calls": 0}

    def bumping_get_balance(address):
        state["calls"] += 1
        if state["calls"] == 2:  # second poll sees a deposit of 0.5 SOL
            chain.balances[ADDR] = 1_500_000_000
        return original(address)

    rpc.get_balance = bumping_get_balance  # type: ignore[method-assign]

    assert main([ADDR, "--rounds", "2", "--threshold", "0.1"], rpc=rpc) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(lines) == 1
    assert lines[0]["kind"] == "balance_change"
    assert lines[0]["delta_sol"] == "0.5"


def test_rpc_failure_returns_1(capsys, monkeypatch):
    import httpx

    from solana_sentinel.rpc import SolanaRpc

    broken = SolanaRpc(
        "http://fake",
        client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(500))),
        retries=0,
        sleep=lambda _s: None,
    )
    assert main([ADDR, "--rounds", "1"], rpc=broken) == 1
    assert "error:" in capsys.readouterr().err


def test_version_flag(capsys):
    from solana_sentinel import __version__

    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


@pytest.mark.parametrize(
    ("flag", "value", "message"),
    [
        ("--interval", "-1", "invalid interval"),
        ("--interval", "nan", "invalid interval"),
        ("--interval", "inf", "invalid interval"),
        ("--rounds", "-1", "invalid rounds"),
        ("--threshold", "-0.5", "invalid threshold"),
    ],
)
def test_rejects_out_of_range_options(flag, value, message, rpc, capsys):
    assert main([ADDR, f"{flag}={value}"], rpc=rpc) == 2
    assert message in capsys.readouterr().err


def _script_rounds(monkeypatch, *steps):
    """Runs one step in each pause between two polls."""
    remaining = list(steps)
    monkeypatch.setattr("time.sleep", lambda _s: remaining.pop(0)())


def test_an_outage_does_not_stop_the_watcher_or_lose_events(chain, rpc, capsys, monkeypatch):
    chain.signatures[ADDR] = ["s1"]

    def goes_down():
        chain.down = {("getBalance", ADDR)}
        chain.signatures[ADDR] = ["s2", "s1"]

    _script_rounds(monkeypatch, goes_down, lambda: chain.down.clear())
    assert main([ADDR, "--rounds", "3"], rpc=rpc) == 0

    captured = capsys.readouterr()
    assert captured.err == f"warning: {ADDR}: HTTP 403; will try again\n"
    assert [json.loads(line)["signatures"] for line in captured.out.splitlines()] == [["s2"]]


def test_a_wallet_that_fails_does_not_hold_back_the_others(chain, rpc, capsys, monkeypatch):
    def change():
        chain.down = {("getBalance", ADDR)}
        chain.balances[OTHER] = 5

    _script_rounds(monkeypatch, change)
    # The last round was incomplete, which a script running a fixed number of rounds has to see.
    assert main([ADDR, OTHER, "--rounds", "2"], rpc=rpc) == 1
    assert json.loads(capsys.readouterr().out)["address"] == OTHER


def test_a_wallet_that_cannot_be_read_at_the_start_stops_the_watcher(chain, rpc, capsys):
    chain.down = {("getBalance", OTHER)}
    assert main([ADDR, OTHER], rpc=rpc) == 1
    assert capsys.readouterr().err == "error: HTTP 403\n"
