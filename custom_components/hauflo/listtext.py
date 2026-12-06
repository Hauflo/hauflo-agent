"""A list of names inside a sentence for a person (class 41): one separator, never a hand-made ", ".join."""

from __future__ import annotations

from collections.abc import Iterable

SEP = ", "
STRONG = "; "


def list_text(items: Iterable[object], strong: bool = False) -> str:
    """The items as one phrase; empty items are skipped, an empty list is ''."""
    parts = [s for s in (str(i) for i in items) if s != ""]
    return (STRONG if strong else SEP).join(parts)
