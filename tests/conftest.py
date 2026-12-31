import httpx
import pytest

from solana_sentinel.rpc import SolanaRpc

ADDR = "So11111111111111111111111111111111111111112"
OTHER = "11111111111111111111111111111111"


class FakeChain:
    """Scriptable JSON-RPC backend served through httpx.MockTransport."""

    def __init__(self) -> None:
        self.balances: dict[str, int] = {}
        self.signatures: dict[str, list[str]] = {}  # newest first
        self.failed: set[str] = set()
        self.down: set[tuple[str, str]] = set()  # (method, address) pairs answered with an error
        self.calls: list[tuple[str, list]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        method, params = body["method"], body["params"]
        self.calls.append((method, params))
        address = params[0]
        if (method, address) in self.down:
            return httpx.Response(403)
        if method == "getBalance":
            result = {"context": {"slot": 1}, "value": self.balances.get(address, 0)}
        elif method == "getSignaturesForAddress":
            options = params[1]
            history = self.signatures.get(address, [])
            slots = {s: len(history) - i for i, s in enumerate(history)}
            sigs = history
            if "before" in options:
                sigs = sigs[sigs.index(options["before"]) + 1 :]
            if "until" in options and options["until"] in sigs:
                sigs = sigs[: sigs.index(options["until"])]
            result = [
                {
                    "signature": s,
                    "slot": slots[s],
                    "err": {"InstructionError": [0, "Custom"]} if s in self.failed else None,
                }
                for s in sigs[: options["limit"]]
            ]
        else:
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "error": {"code": -32601, "message": "no such method"},
                },
            )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


@pytest.fixture
def chain() -> FakeChain:
    return FakeChain()


@pytest.fixture
def rpc(chain: FakeChain) -> SolanaRpc:
    client = httpx.Client(transport=httpx.MockTransport(chain.handler))
    return SolanaRpc("http://fake", client=client, sleep=lambda _s: None)
