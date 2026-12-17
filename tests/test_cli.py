import json

import pytest

from solana_sentinel.cli import main

from .conftest import ADDR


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
