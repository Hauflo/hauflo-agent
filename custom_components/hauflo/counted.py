from __future__ import annotations

NBSP = "\xa0"


def counted(number: str, unit: str | None) -> str:
    """«25» + «%» → «25 %» with a no-break space; no unit → the number alone."""
    return f"{number}{NBSP}{unit}" if unit else number
