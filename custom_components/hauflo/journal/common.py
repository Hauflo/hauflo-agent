"""The journal's canon (tuning.json `journal`) and what one state change did, field by field."""

from __future__ import annotations

import functools
from typing import Any

from homeassistant.core import State

from ..tuning import tuning

FEATURE = "actions_journal"
STORE_KEY = "hauflo.journal"
EVENT = "hauflo_action"
NOT_A_STATE = ("unavailable", "unknown")
MOVING = ("opening", "closing")
t_cfg = functools.cache(lambda: tuning()["journal"])
KNX, DEVICE, USER, SERVICE, HAUFLO, RULE, AUTOMATION, SCRIPT, SYSTEM = (
    "knx",
    "device",
    "user",
    "service",
    "hauflo",
    "rule",
    "automation",
    "script",
    "system",
)
PRESSED = "pressed"
PERCENT_OF = {"brightness": 255, "volume_level": 1}


def fields(domain: str) -> list[str]:
    return t_cfg()["fields"].get(domain, [])


def device_field(domain: str, field: str) -> bool:
    """A field a person sets AT the device itself (a thermostat's setpoint, a lock): its change without a command is still someone's action — unlike a lamp's or a blind's status, which a timer or a central function moves too."""
    return field in t_cfg()["device_fields"].get(domain, [])


def _value(st: State, field: str) -> Any:
    if field == "state":
        return st.state
    v = st.attributes.get(field)
    if field in PERCENT_OF and isinstance(v, (int, float)) and (not isinstance(v, bool)):
        return round(v * 100 / PERCENT_OF[field])
    if isinstance(v, float):
        return round(v, 1)
    return v if isinstance(v, (str, int)) else None


def changes(domain: str, old: State, new: State) -> list[tuple[str, Any, Any]]:
    """(field, was, now) of every listed field that moved."""
    if old.state in NOT_A_STATE or new.state in NOT_A_STATE:
        return []
    out: list[tuple[str, Any, Any]] = []
    for field in fields(domain):
        if field == PRESSED:
            if new.state != old.state:
                out.append((field, None, None))
            continue
        if field == "brightness" and (not old.state == new.state == "on"):
            continue
        a, b = (_value(old, field), _value(new, field))
        if b is None or a == b:
            continue
        if field == "state" and domain in ("cover", "valve") and (new.attributes.get("current_position") is not None):
            continue
        out.append((field, a, b))
    return out


def unit_of(hass: Any, st: State, field: str) -> str | None:
    if field in t_cfg()["temperature_fields"]:
        return str(hass.config.units.temperature_unit)
    if field in t_cfg()["percent_fields"]:
        return "%"
    if field == "state" and st.domain in ("number", "input_number"):
        u = st.attributes.get("unit_of_measurement")
        return str(u) if u else None
    return None
