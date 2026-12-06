"""Text from outside (a name the integrator or the family types, HA's own names) as the agent keeps and writes it: the one set of characters it never carries — controls, the bidi overrides that turn a name around, a BOM (tuning.json «text», the server's backend/src/lib/externalText.json mirrored)."""

from __future__ import annotations

import functools
import re

from .tuning import tuning

_unsafe = functools.cache(lambda: re.compile(tuning()["text"]["unsafe"]))
_breaks = functools.cache(lambda: re.compile(tuning()["text"]["breaks"] + "+"))


def unsafe_in(text: str, one_line: bool = True) -> bool:
    """Does the text hold a character of the set — or, for one line, a line break / tab (refused, not cleaned)."""
    return _unsafe().search(text) is not None or (one_line and _breaks().search(text) is not None)


def clean_text(text: str, multiline: bool = False) -> str:
    """The unsafe characters removed; one line: line breaks / tabs one space; several: \\r\\n, \\r, NEL, U+2028/2029 a newline."""
    safe = _unsafe().sub("", text)
    if multiline:
        return re.sub("\r\n|[\r\x85\u2028\u2029]", "\n", safe).strip()
    return _breaks().sub(" ", safe).strip()
