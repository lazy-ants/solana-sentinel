from decimal import Decimal

LAMPORTS_PER_SOL = 1_000_000_000


def sol_to_lamports(sol: str | float | Decimal) -> int:
    """Exact conversion (floats go through str to avoid binary rounding surprises)."""
    return int((Decimal(str(sol)) * LAMPORTS_PER_SOL).to_integral_value())


def format_sol(lamports: int) -> str:
    """Formats lamports as SOL with up to 9 decimals, trimming trailing zeros."""
    sign = "-" if lamports < 0 else ""
    whole, frac = divmod(abs(lamports), LAMPORTS_PER_SOL)
    frac_text = f"{frac:09d}".rstrip("0")
    return f"{sign}{whole}" + (f".{frac_text}" if frac_text else "")
