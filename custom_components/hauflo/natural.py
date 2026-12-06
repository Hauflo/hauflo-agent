"""Natural order for every list a person reads: «Штора 2» before «Штора 10», «Room 9» before «Room 10»."""

from __future__ import annotations

import re

_PARTS = re.compile("(\\d+)")


def _char(c: str) -> tuple[int, int, str]:
    if not c.isalnum():
        return (0, 0, c)
    return (3, 0, c) if 1024 <= ord(c) <= 1279 else (2, 0, c)


def natural_key(text: object) -> tuple[tuple[int, int, str], ...]:
    """Sort key: text and numbers alternate, so «2» < «10» and «Кухня» ~ «кухня» ~ «Кухня»."""
    out: list[tuple[int, int, str]] = []
    for part in _PARTS.split(str(text or "").casefold().replace(chr(1105), chr(1077))):
        if part.isdigit():
            out.append((1, int(part), ""))
        else:
            out.extend(_char(c) for c in part)
    return tuple(out)
