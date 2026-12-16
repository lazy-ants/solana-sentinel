# Contributing

Bug reports and focused pull requests are welcome.

## Setup

Python 3.10 or newer.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest -q
```

CI runs `ruff check .` and `pytest -q` on every push and pull request; run both before you open
one.

## Layout

- `src/solana_sentinel/address.py`: address validation.
- `src/solana_sentinel/units.py`: lamport and SOL conversion.
- `src/solana_sentinel/rpc.py`: the JSON-RPC client.
- `src/solana_sentinel/watcher.py`: balance polling and change detection.
- `src/solana_sentinel/cli.py`: flags, output and the process exit code.
- `tests/`: unit tests; the RPC layer is tested with a fake transport, never a live network.

## Guidelines

- The only runtime dependency is `httpx`; please do not add more.
- Behaviour changes come with tests, including failure paths (bad address, RPC error, timeout).
- Keep commits focused, with a short imperative subject in the `type(scope): summary` style.
- Security issues: do not open a public issue; use GitHub's private vulnerability reporting
  on the repository.
