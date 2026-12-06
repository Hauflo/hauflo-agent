"""«График вокруг события»: what an event's graph shows, by the kind of the thing (a loop, a numeric sensor, a binary one)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
import functools
import math
import re
import statistics
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .analytics.common import loop_metrics, readers
from .derived import num
from .tuning import tuning

_cfg = functools.cache(lambda: tuning()["history"])
kind_re = functools.cache(lambda: re.compile(_cfg()["kind_re"]))
_src = functools.cache(lambda: _cfg()["source"])
Point = tuple[float, float]
Raw = tuple[float, Any]


def raws_of(states: Iterable[Any], attribute: str | None) -> list[Raw]:
    """(epoch ms, the raw value) of each recorded state, in time order: the state itself (since it changed) or one of its attributes (since it was updated); a dict is the recorder's minimal response."""
    out: list[Raw] = []
    for s in states:
        if isinstance(s, State):
            raw = s.attributes.get(attribute) if attribute else s.state
            when = s.last_updated if attribute else s.last_changed
        elif isinstance(s, dict):
            raw = (s.get("attributes") or {}).get(attribute) if attribute else s.get("state")
            when = dt_util.parse_datetime(str(s.get("last_updated" if attribute else "last_changed") or ""))
        else:
            continue
        if when is not None:
            out.append((when.timestamp() * 1000, raw))
    out.sort(key=lambda p: p[0])
    return out


def numbers(raws: list[Raw]) -> list[Point]:
    """The numeric ones; `unavailable` / text dropped (the value before holds)."""
    return [(t, v) for t, raw in raws if (v := num(raw)) is not None]


def changes(points: list[Point]) -> list[Point]:
    """Only where the value changed (a setpoint re-sent with every update is one step, not a thousand points)."""
    out: list[Point] = []
    for p in points:
        if not out or out[-1][1] != p[1]:
            out.append(p)
    return out


def means(
    points: list[Point], a_ms: float, b_ms: float, limit: int
) -> tuple[list[Point], list[tuple[float, float, float]] | None, float | None]:
    """At most `limit` points: as they are when they fit (None, None after them), else the window cut in `limit` buckets — each one's time-weighted mean at its middle (a value holds until the next one, the last to `b_ms`), its min / max as the envelope, and the bucket's length."""
    if len(points) <= limit:
        return (points, None, None)
    n = max(1, limit)
    size = (b_ms - a_ms) / n or 1.0
    acc = [[0.0, 0.0, 0.0, 0, math.inf, -math.inf] for _ in range(n)]
    for i, (t, v) in enumerate(points):
        end = points[i + 1][0] if i + 1 < len(points) else b_ms
        t0 = min(max(t, a_ms), b_ms)
        t1 = min(max(end, t0), b_ms)
        j = min(n - 1, max(0, int((t0 - a_ms) // size)))
        first = True
        while True:
            lo_edge = a_ms + j * size
            hi_edge = lo_edge + size
            dt = max(0.0, min(t1, hi_edge) - max(t0, lo_edge))
            c = acc[j]
            if dt > 0 or first:
                c[0] += v * dt
                c[1] += dt
                c[2] += v
                c[3] += 1
                c[4] = min(c[4], v)
                c[5] = max(c[5], v)
            first = False
            if t1 <= hi_edge or j >= n - 1:
                break
            j += 1
    line: list[Point] = []
    band: list[tuple[float, float, float]] = []
    for j, (sv, sdt, s, cnt, lo, hi) in enumerate(acc):
        if not cnt:
            continue
        mid = round(a_ms + (j + 0.5) * size)
        line.append((mid, round(sv / sdt if sdt > 0 else s / cnt, 3)))
        band.append((mid, round(lo, 3), round(hi, 3)))
    return (line, band, size)


def activity(raws: list[Raw], active: re.Pattern[str]) -> tuple[list[Point], str | None] | None:
    """A loop's working as steps (1 — its action active: heating, cooling…, 0 — anything else, off and unavailable too) and the active word it said most."""
    if not any((raw is not None for _, raw in raws)):
        return None
    words: Counter[str] = Counter()
    pts: list[Point] = []
    for t, raw in raws:
        on = isinstance(raw, str) and bool(active.search(raw))
        if on:
            words[raw] += 1
        pts.append((t, 1.0 if on else 0.0))
    return (changes(pts), words.most_common(1)[0][0] if words else None)


def spec_of(entity_id: str, asked: str | None) -> str:
    """«loop» — a loop's domain (its measured value, setpoint and action are known: analytics.readers), else «state»; `series=state` asks for the single line anyway."""
    r = readers().get(entity_id.split(".")[0])
    return "loop" if asked != "state" and r is not None and r.get("current") else "state"


def loop_type_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """The loop type analytics found for the entity (floor, radiator, ahu…), None — not one of its loops (yet)."""
    from .runtime import insights_of

    ins = insights_of(hass)
    det = ins.owner.get(loop_metrics()["duty"]) if ins is not None else None
    lp = (getattr(det, "loops", None) or {}).get(entity_id)
    return lp.get("t") if isinstance(lp, dict) else None


def source_of(spec: str, entity_id: str, loop_type: str | None, temp_unit: str, values: list[float]) -> str:
    """What the value is of."""
    if spec != "loop":
        return "state"
    cfg = _src()
    if loop_type in cfg["by_type"]:
        return cfg["by_type"][loop_type]
    domain = entity_id.split(".")[0]
    if domain in cfg["supply_domains"] and values:
        bar = cfg["supply_c"] * 9 / 5 + 32 if temp_unit == "°F" else cfg["supply_c"]
        if statistics.median(values) >= bar:
            return "supply"
    return cfg["by_domain"].get(domain, "room")


def loop_series(
    states: list[Any], entity_id: str, a_ms: float, b_ms: float, limit: int, may_read: Callable[[str], bool]
) -> dict[str, Any]:
    """A loop's extra series from the same recorded states: `target` (its setpoint's changes) and `active` (its working as 0/1 steps — a share per bucket when thinned) with `act` (the word: heating / cooling…); an attribute the tunnel may not read or never recorded is left out (the graph is then the single line)."""
    r = readers()[entity_id.split(".")[0]]
    out: dict[str, Any] = {}
    if r.get("target") and may_read(r["target"]):
        tgt = changes(clip(numbers(raws_of(states, r["target"])), a_ms))
        if tgt:
            out["target"] = [[round(t), v] for t, v in means(tgt, a_ms, b_ms, limit)[0]]
    if r.get("action") and r.get("active") is not None and may_read(r["action"]):
        got = activity(clip(raws_of(states, r["action"]), a_ms), r["active"])
        if got is not None:
            steps, word = got
            line, _, bucket = means(steps, a_ms, b_ms, limit)
            out["active"] = [[round(t), round(v, 3)] for t, v in line]
            out["activeBucket"] = round(bucket) if bucket else None
            out["act"] = word
    return out


def clip(points: list[Any], a_ms: float) -> list[Any]:
    """The value before the window (include_start_time_state) drawn from the window's start."""
    return [(max(p[0], a_ms), *p[1:]) for p in points]
