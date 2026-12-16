import pytest

from solana_sentinel.address import b58decode, is_valid_address


@pytest.mark.parametrize(
    "address",
    [
        "11111111111111111111111111111111",  # System Program (32 zero bytes)
        "So11111111111111111111111111111111111111112",  # wrapped SOL mint
        "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",  # SPL Token program
    ],
)
def test_known_addresses_are_valid(address):
    assert is_valid_address(address)


@pytest.mark.parametrize(
    "address",
    [
        "",
        "abc",
        "0OIl" * 9,
        "1" * 31,
        "1" * 45,
        "So1111111111111111111111111111111111111111",
        " " * 32,
    ],
)
def test_invalid_addresses(address):
    assert not is_valid_address(address)


def test_decode_keeps_leading_zero_bytes():
    assert b58decode("11111111111111111111111111111111") == bytes(32)
    assert b58decode("112") == b"\x00\x00\x01"


def test_decode_rejects_bad_characters():
    with pytest.raises(ValueError):
        b58decode("0")  # '0' is not in the base58 alphabet
