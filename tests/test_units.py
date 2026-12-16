import pytest

from solana_sentinel.units import format_sol, sol_to_lamports


@pytest.mark.parametrize(
    ("lamports", "text"),
    [
        (0, "0"),
        (1, "0.000000001"),
        (1_000_000_000, "1"),
        (1_500_000_000, "1.5"),
        (-250_000_000, "-0.25"),
    ],
)
def test_format_sol(lamports, text):
    assert format_sol(lamports) == text


def test_sol_to_lamports_is_exact():
    assert sol_to_lamports("0.1") == 100_000_000
    assert sol_to_lamports(0.1) == 100_000_000  # float 0.1 must not become 99_999_999
    assert sol_to_lamports("2") == 2_000_000_000
    assert sol_to_lamports("0") == 0
