"""One action in the house's words (the logbook line, the customer sees it): «Уставка: 22 °C → 24 °C — Выключатель, Прихожая (1.1.23)»."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.helpers import translation

from ..const import DOMAIN
from ..langs import SITE_LANGS

PRE, SUF = (f"component.{DOMAIN}.exceptions.journal_", ".message")


async def load(hass: Any) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for lang in SITE_LANGS:
        got = await translation.async_get_translations(hass, lang, "exceptions", [DOMAIN])
        out[lang] = {k[len(PRE) : -len(SUF)]: v for k, v in got.items() if k.startswith(PRE) and k.endswith(SUF)}
    return out


def _fmt(w: dict[str, str], key: str, **ph: Any) -> str:
    text = w.get(key, "")
    try:
        return text.format(**ph)
    except (KeyError, IndexError, ValueError):
        return text


def _value(w: dict[str, str], v: Any, unit: Any) -> str:
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (int, float)):
        num = str(v).replace(".", w.get("decimal") or ".")
        return f"{num}{('' if unit == '%' else ' ')}{unit}" if unit else num
    return w.get(f"v_{v}", str(v))


def action(w: dict[str, str], d: Mapping[str, Any]) -> str:
    """What was done: «Включено», «Яркость: 40 → 80 %», «Сцена включена», «Тревога принята»."""
    field, domain = (str(d.get("f", "")), str(d.get("entity_id") or d.get("e") or "").split(".")[0])
    if field == "ack":
        return _fmt(w, "ack")
    if field == "pressed":
        return _fmt(w, "scene" if domain == "scene" else "pressed")
    label = w.get(f"f_{domain}_{field}") or (w.get(f"f_{field}") if field != "state" else None)
    was, now = (_value(w, d.get("o"), d.get("u")), _value(w, d.get("n"), d.get("u")))
    if not label:
        return now
    return _fmt(w, "changed", what=label, was=was, now=now) if was else _fmt(w, "set", what=label, now=now)


def source(w: dict[str, str], d: Mapping[str, Any]) -> str:
    """Who did it: a device on the bus by its name and place (its address as well), a person, an automation."""
    kind, who, ia = (str(d.get("s", "")), d.get("w"), d.get("ia"))
    if kind == "knx":
        name = d.get("dn") or who
        if name and d.get("dp"):
            return _fmt(w, "s_knx_place", device=name, place=d["dp"], address=ia)
        return _fmt(w, "s_knx", device=name, address=ia) if name else _fmt(w, "s_knx_unknown", address=ia)
    if kind in ("user", "service", "rule", "automation", "script") and who:
        return _fmt(w, f"s_{kind}_named", who=who)
    return _fmt(w, f"s_{kind}")


def line(w: dict[str, str], d: Mapping[str, Any]) -> str:
    what, who = (action(w, d), source(w, d))
    return _fmt(w, "message", action=what, source=who) if what and who else what or who
