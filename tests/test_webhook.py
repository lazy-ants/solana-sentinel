import hashlib
import hmac
import json

import httpx
import pytest

from solana_sentinel.cli import main
from solana_sentinel.webhook import Webhook, WebhookError, is_valid_webhook_url

from .conftest import ADDR

URL = "https://hooks.example/secret-token"


def make(handler, **kwargs):
    sleeps: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Webhook(URL, client=client, sleep=sleeps.append, **kwargs), sleeps


def test_posts_event_as_json_without_signature_by_default():
    seen = []
    hook, _ = make(lambda r: seen.append(r) or httpx.Response(204))
    hook.send({"kind": "balance_change"})
    assert seen[0].method == "POST"
    assert json.loads(seen[0].content) == {"kind": "balance_change"}
    assert "x-sentinel-signature" not in seen[0].headers


def test_signs_timestamp_and_body():
    seen = []
    hook, _ = make(
        lambda r: seen.append(r) or httpx.Response(200), secret="k", clock=lambda: 1000.9
    )
    hook.send({"a": 1})
    expected = hmac.new(b"k", b"1000." + seen[0].content, hashlib.sha256).hexdigest()
    assert seen[0].headers["x-sentinel-timestamp"] == "1000"
    assert seen[0].headers["x-sentinel-signature"] == f"sha256={expected}"


@pytest.mark.parametrize("status", [429, 500, 503])
def test_retries_transient_statuses_then_succeeds(status):
    responses = [httpx.Response(status), httpx.Response(200)]
    hook, sleeps = make(lambda _r: responses.pop(0))
    hook.send({})
    assert responses == []
    assert sleeps == [0.5]


@pytest.mark.parametrize("status", [302, 400, 401, 404])
def test_permanent_statuses_fail_without_retry(status):
    calls = []
    hook, sleeps = make(
        lambda r: calls.append(r) or httpx.Response(status, headers={"Location": URL})
    )
    with pytest.raises(WebhookError, match=f"HTTP {status}"):
        hook.send({})
    assert len(calls) == 1
    assert sleeps == []


def test_network_error_gives_up_without_leaking_the_url():
    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    hook, sleeps = make(boom)
    with pytest.raises(WebhookError) as exc:
        hook.send({})
    assert str(exc.value) == "webhook delivery failed: ConnectError"
    assert sleeps == [0.5, 1.0]


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://example.com/x", True),
        ("http://localhost:8080", True),
        ("ftp://example.com", False),
        ("example.com/x", False),
        ("https://", False),
    ],
)
def test_url_validation(url, ok):
    assert is_valid_webhook_url(url) is ok


def test_cli_rejects_bad_webhook_url(capsys):
    assert main([ADDR, "--webhook", "file:///etc/passwd"]) == 2
    assert "http(s)" in capsys.readouterr().err


def _deposit_on_second_poll(chain, rpc, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _s: None)
    chain.balances[ADDR] = 1_000_000_000
    original = rpc.get_balance
    calls = []

    def bumping(address):
        calls.append(address)
        if len(calls) == 2:
            chain.balances[ADDR] = 1_500_000_000
        return original(address)

    monkeypatch.setattr(rpc, "get_balance", bumping)


@pytest.mark.parametrize("from_env", [False, True])
def test_cli_delivers_the_printed_event(chain, rpc, capsys, monkeypatch, from_env):
    _deposit_on_second_poll(chain, rpc, monkeypatch)
    sent = []
    hook, _ = make(lambda r: sent.append(json.loads(r.content)) or httpx.Response(200))
    argv = [ADDR, "--rounds", "2"]
    if from_env:
        monkeypatch.setenv("SOLANA_SENTINEL_WEBHOOK_URL", URL)
    else:
        argv += ["--webhook", URL]

    assert main(argv, rpc=rpc, webhook=hook) == 0
    printed = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert sent == printed
    assert sent[0]["delta_sol"] == "0.5"


def test_cli_keeps_watching_when_delivery_fails(chain, rpc, capsys, monkeypatch):
    _deposit_on_second_poll(chain, rpc, monkeypatch)
    hook, _ = make(lambda _r: httpx.Response(400))

    assert main([ADDR, "--rounds", "3", "--webhook", URL], rpc=rpc, webhook=hook) == 0
    captured = capsys.readouterr()
    assert "balance_change" in captured.out
    assert "warning: webhook delivery failed: HTTP 400" in captured.err
    assert "secret-token" not in captured.err
