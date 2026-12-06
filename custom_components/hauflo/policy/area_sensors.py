"""A room's own temperature / humidity sensor on its HA area, and what Hauflo itself put there."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar

from .const import CREATES
from .own import hauflo_entity

AREA_SENSOR_FIELDS = ("temperature_entity_id", "humidity_entity_id")
AREA_UPDATE = "config/area_registry/update"
_MARK = "area_sensor"


def _mark_prefix(field: str, area_id: str) -> str:
    return f"{_MARK}:{field}:{area_id}="


def marked(owned_entries: set[str] | None, area_id: str, field: str) -> str | None:
    """The sensor Hauflo last set in this area's field, if any."""
    prefix = _mark_prefix(field, area_id)
    return next((e[len(prefix) :] for e in owned_entries or () if e.startswith(prefix)), None)


def _sensor_ok(hass: HomeAssistant | None, value: Any, owned: set[str] | None, owned_entries: set[str] | None) -> bool:
    return value is None or (
        isinstance(value, str) and value.startswith("sensor.") and hauflo_entity(hass, value, owned, owned_entries)
    )


def area_sensors_ok(
    hass: HomeAssistant | None, msg: dict[str, Any], owned: set[str] | None, owned_entries: set[str] | None, mine: bool
) -> bool:
    """The sensor fields of an area update: each Hauflo's own sensor or none."""
    fields = [f for f in AREA_SENSOR_FIELDS if f in msg]
    if not all(_sensor_ok(hass, msg[f], owned, owned_entries) for f in fields):
        return False
    if mine:
        return True
    area_id = msg.get("area_id")
    if not fields or not set(msg) <= {"id", "type", "area_id", *AREA_SENSOR_FIELDS} or (not isinstance(area_id, str)):
        return False
    area = ar.async_get(hass).async_get_area(area_id) if hass is not None else None
    if area is None:
        return False
    return all(not (now := getattr(area, f, None)) or now == marked(owned_entries, area_id, f) for f in fields)


def area_sensors_sent(msg: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """An area update setting a sensor field: (its area, the fields) — noted as Hauflo's once HA takes it."""
    if msg.get("type") != AREA_UPDATE or not isinstance(msg.get("area_id"), str):
        return None
    fields = {f: msg[f] for f in AREA_SENSOR_FIELDS if f in msg}
    return (msg["area_id"], fields) if fields else None


def note_owned(owned_entries: set[str], kind: str, ref: Any, r: dict[str, Any]) -> bool:
    """HA took Hauflo's create / area sensor: a room / floor / label it made, a sensor it set in a room — its own to change later."""
    res = r.get("result")
    if not r.get("success"):
        return False
    if kind in CREATES:
        k = CREATES[kind]
        if isinstance(res, dict) and isinstance(res.get(f"{k}_id"), str):
            owned_entries.add(f"{k}:{res[f'{k}_id']}")
            return True
        return False
    if kind != AREA_UPDATE or not isinstance(ref, tuple):
        return False
    area_id, fields = ref
    for field, value in fields.items():
        prefix = _mark_prefix(field, area_id)
        owned_entries.difference_update({e for e in owned_entries if e.startswith(prefix)})
        if isinstance(value, str):
            owned_entries.add(prefix + value)
    return True
