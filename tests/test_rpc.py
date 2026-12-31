import httpx
import pytest

from solana_sentinel.rpc import RpcError, SolanaRpc

from .conftest import ADDR


def make_rpc(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return SolanaRpc("http://fake", client=client, sleep=lambda _s: None, **kw)


def test_get_balance_and_signatures(chain, rpc):
    chain.balances[ADDR] = 42
    chain.signatures[ADDR] = ["s3", "s2", "s1"]
    assert rpc.get_balance(ADDR) == 42
    assert rpc.get_signatures(ADDR, limit=2) == ["s3", "s2"]
    assert rpc.get_signatures(ADDR, until="s2") == ["s3"]


def test_failed_transactions_are_skipped():
    def handler(_req):
        rows = [
            {"signature": "bad", "slot": 2, "err": {"InstructionError": [0, "Custom"]}},
            {"signature": "ok", "slot": 1, "err": None},
        ]
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": rows})

    assert make_rpc(handler).get_signatures(ADDR) == ["ok"]


def test_jsonrpc_error_raises_without_retry():
    calls = []

    def handler(_req):
        calls.append(1)
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid param"}},
        )

    with pytest.raises(RpcError, match="Invalid param"):
        make_rpc(handler).get_balance(ADDR)
    assert len(calls) == 1


def test_retries_on_429_then_succeeds():
    responses = [
        httpx.Response(429),
        httpx.Response(503),
        httpx.Response(200, json={"result": {"value": 7}}),
    ]
    rpc = make_rpc(lambda _req: responses.pop(0))
    assert rpc.get_balance(ADDR) == 7
    assert not responses


def test_retries_transport_errors_and_gives_up():
    attempts = []

    def handler(_req):
        attempts.append(1)
        raise httpx.ConnectError("boom")

    with pytest.raises(RpcError, match="failed after 3 attempts"):
        make_rpc(handler, retries=2).get_balance(ADDR)
    assert len(attempts) == 3


def test_client_errors_are_not_retried():
    attempts = []

    def handler(_req):
        attempts.append(1)
        return httpx.Response(403)

    with pytest.raises(RpcError, match="HTTP 403"):
        make_rpc(handler).get_balance(ADDR)
    assert len(attempts) == 1


def test_backoff_doubles():
    sleeps = []
    rpc = SolanaRpc(
        "http://fake",
        client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(500))),
        retries=3,
        backoff=1.0,
        sleep=sleeps.append,
    )
    with pytest.raises(RpcError):
        rpc.get_balance(ADDR)
    assert sleeps == [1.0, 2.0, 4.0]


def test_a_page_instead_of_json_is_retried():
    responses = [
        httpx.Response(200, text="<html>One moment, please</html>"),
        httpx.Response(200, json={"result": {"value": 7}}),
    ]
    rpc = make_rpc(lambda _req: responses.pop(0))
    assert rpc.get_balance(ADDR) == 7


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>"), "failed after 4 attempts: response is not JSON"),
        (httpx.Response(301, headers={"Location": "https://other.example"}), "HTTP 301"),
        (httpx.Response(200, json=[]), "getBalance: unexpected response"),
        (httpx.Response(200, json={"id": 1}), "getBalance: unexpected response"),
        (httpx.Response(200, json={"error": "quota exceeded"}), "getBalance: quota exceeded"),
        (httpx.Response(200, json={"result": None}), "getBalance: unexpected response"),
    ],
)
def test_unusable_responses_are_rpc_errors(response, message):
    with pytest.raises(RpcError, match=message):
        make_rpc(lambda _req: response).get_balance(ADDR)


def test_unusable_signature_rows_are_an_rpc_error():
    rpc = make_rpc(lambda _req: httpx.Response(200, json={"result": [{"slot": 1}]}))
    with pytest.raises(RpcError, match="getSignaturesForAddress: unexpected response"):
        rpc.get_signature_page(ADDR)


def test_invalid_url_is_an_rpc_error():
    with pytest.raises(RpcError, match="getBalance: invalid RPC URL"):
        SolanaRpc("http://localhost:port").get_balance(ADDR)
