"""One key for a place of the house by its id, never by its name: `room:<id>`, `floor:<id>`, `block:<id>`, `house`."""

from __future__ import annotations

from typing import Any

SEP = ":"
ROOM = "room"
FLOOR = "floor"
BLOCK = "block"
HOUSE = "house"
VIEW_KEY = "hauflo_key"
_KINDS = (ROOM, FLOOR, BLOCK)


def place_key(kind: str, pid: str) -> str:
    """`<kind>:<id>`."""
    return f"{kind}{SEP}{pid}"


def parse_place_key(key: Any) -> tuple[str, str] | None:
    """A key back into kind and id; anything else (`house`, a name, an empty id) is None."""
    if not isinstance(key, str):
        return None
    kind, sep, pid = key.partition(SEP)
    return (kind, pid) if sep and kind in _KINDS and pid else None


def view_key(view: Any) -> str | None:
    """A dashboard page's place key, if it has one."""
    k = view.get(VIEW_KEY) if isinstance(view, dict) else None
    return k if parse_place_key(k) else None
