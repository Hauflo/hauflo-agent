"""The signal canon's classless words: a sensor without a class read by the words of its name."""

from __future__ import annotations

from collections.abc import Callable
import functools
import json
from pathlib import Path
import re
from typing import Any
import unicodedata

_DIGITS = "0123456789"
_SEPARATORS = re.compile("[\\s_-]+")


def _camel_split(seg: str) -> list[str]:
    out: list[str] = []
    cats = [unicodedata.category(ch) for ch in seg]
    word = ""
    for i, ch in enumerate(seg):
        if i:
            prev, cat = (cats[i - 1], cats[i])
            nxt = cats[i + 1] if i + 1 < len(seg) else ""
            if (
                (prev == "Ll" and cat == "Lu")
                or (prev == "Lu" and cat == "Lu" and (nxt == "Ll"))
                or (seg[i - 1] in _DIGITS and cat.startswith("L"))
            ):
                out.append(word)
                word = ""
        word += ch
    return [*out, word] if word else out


def name_words(name: str | None, joined: str = "") -> str:
    whole = re.compile(f"(?:{joined})", re.I) if joined else None
    out: list[str] = []
    for seg in _SEPARATORS.split(name or ""):
        for w in _camel_split(seg):
            if out and whole and whole.fullmatch(out[-1] + w):
                out[-1] += w
            elif w:
                out.append(w)
    return " ".join(out)


def start_marks(words: str, start: str) -> str:
    """A word list's ``^`` outside a character class as the canon's word start (the cloud's startMarks)."""
    out: list[str] = []
    i, cls = (0, False)
    while i < len(words):
        ch = words[i]
        if ch == "\\":
            out.append(words[i : i + 2])
            i += 1
        elif cls:
            cls = ch != "]"
            out.append(ch)
        elif ch == "[":
            cls = True
            if words[i + 1 : i + 2] == "^":
                out.append("[^")
                i += 1
            else:
                out.append(ch)
        else:
            out.append(start if ch == "^" else ch)
        i += 1
    return "".join(out)


@functools.cache
def readers() -> frozenset[str]:
    """The agent's name readers, data (readers.json): one column each of tests/fixtures/name_words.json ``readers.agent`` (tests/test_name_words.py holds the two equal, and the readers the sources call equal to them by the AST)."""
    return frozenset(json.loads(Path(__file__).with_name("readers.json").read_text(encoding="utf-8"))["readers"])


def word_test(reader: str, classless: dict[str, Any], words: str, label: str = "") -> Callable[[str | None], bool]:
    if not isinstance(reader, str) or not isinstance(words, str):
        raise TypeError("word_test(reader, classless, words): a reader is named")
    if reader not in readers():
        raise TypeError(f"word_test: «{reader}» is no reader of signals/readers.json")
    rx = re.compile(start_marks(words, classless["wordStart"]).replace("\\p{L}", "[^\\W\\d_]"), re.I)
    joined = classless.get("joined", "")

    def test(name: str | None) -> bool:
        return bool(rx.search(name_words(name, joined)))

    return test


class Words:
    """The canon's classless words read one way with the cloud (lib/classlessWords.ts) and the cards: each at a word start, only the PRESENCE of a role counts (no position, no neighbour, no order), and the first rule that holds decides."""

    def __init__(self, c: dict[str, Any]) -> None:
        start, nf, lw = (c["wordStart"], c["notFault"], c["loudWords"])
        self._joined = c.get("joined", "")

        def has(w: str) -> Callable[[str], bool]:
            r = re.compile(f"{start}(?:{w})", re.I)
            return lambda t: bool(r.search(t))

        self._r = {k: has(lw[k]) for k in lw}
        self._n = {k: has(nf[k]) for k in nf if k != "lightKind"}
        self._fault, self._overheat = (has(c["faultWords"]), has(c["overheatWords"]))
        self._kind = re.compile(f"{start}(?:{nf['lightKind']})", re.I)

    def _rest(self, t: str) -> str:
        return self._kind.sub(" ", t) if self._n["light"](t) else t

    def _low(self, t: str) -> bool:
        return self._n["battery"](t) and self._n["low"](t)

    def _strong(self, t: str) -> bool:
        return self._n["strong"](self._rest(t)) or self._low(t)

    def _other(self, t: str) -> bool:
        n = self._n
        return (n["weather"](t) or n["security"](t)) and (not n["equipment"](t))

    def _own(self, t: str) -> bool:
        r = self._r
        n = self._n
        guarded = (n["weather"](t) or n["guard"](t)) and (not n["equipment"](t))
        weak = r["accident"](self._rest(t)) and (not guarded) and (not r["detector"](t))
        kit = r["equipment"](t) and (not self._event(t))
        device = kit or any(r[k](t) for k in ("alarm", "shutoff", "system"))
        return (self._strong(t) and (device or r["detector"](t))) or (weak and device)

    def _event(self, t: str) -> bool:
        r = self._r
        medium = r["medium"](t) and (not r["plain"](t)) and (not r["equipment"](t)) and (not r["shutoff"](t))
        return r["water"](t) or r["events"](t) or medium

    def loud(self, name: str) -> bool:
        """Loud by the canon, read over the name's words (name_words: «WaterLeak» is «Water Leak»)."""
        return self._loud(name_words(name, self._joined))

    def fault(self, name: str) -> bool:
        """The device's fault by the canon, read over the name's words («BoilerFault» is «Boiler Fault»)."""
        return self._fault_said(name_words(name, self._joined))

    def _loud(self, t: str) -> bool:
        r, n = (self._r, self._n)
        if (n["weather"](t) and (not n["equipment"](t)) and (not r["equipment"](t))) or n["light"](t) or self._own(t):
            return False
        kit, event = (r["equipment"](t), self._event(t))
        if r["detector"](t) and (r["substance"](t) or event):
            return not (kit and r["measure"](t))
        if event or (r["alarm"](t) and r["substance"](t)):
            return not (r["shutoff"](t) and (not r["alarm"](t)))
        return r["substance"](t) and (not (kit or r["shutoff"](t) or r["measure"](t)))

    def _fault_said(self, t: str) -> bool:
        vetoed = self._other(t) and (not self._strong(t))
        return self._own(t) or ((self._fault(self._rest(t)) or self._low(t)) and (not vetoed))
