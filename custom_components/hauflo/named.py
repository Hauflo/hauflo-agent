"""Names and icons of the objects the agent makes in HA (an alarm's helpers and groups): the agent's at first, the person's once he changes one in HA — a later sync never puts the agent's back over his."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import own_change
from .const import DOMAIN

_KEY = "set"


def last_set(hass: HomeAssistant, entity_id: str | None, *, made: bool = False) -> Mapping[str, Any] | None:
    """What the agent set last on this entity's object; None — no record (made by an agent before this one)."""
    if made:
        return None
    ent = er.async_get(hass).async_get(entity_id) if entity_id else None
    got = (ent.options.get(DOMAIN) or {}).get(_KEY) if ent is not None else None
    return got if isinstance(got, Mapping) else None


def to_write(current: Mapping[str, Any], wanted: Mapping[str, Any], last: Mapping[str, Any] | None) -> dict[str, Any]:
    """The fields to change: each one not yet as wanted and still as the agent left it."""
    return {k: v for k, v in wanted.items() if current.get(k) != v and (last is None or current.get(k) == last.get(k))}


def remember(hass: HomeAssistant, entity_id: str | None, wanted: Mapping[str, Any]) -> None:
    """The agent's values recorded as its last word on this entity (also those a person's value kept out)."""
    reg = er.async_get(hass)
    ent = reg.async_get(entity_id) if entity_id else None
    if ent is None or last_set(hass, entity_id) == dict(wanted):
        return
    with own_change.own_write(hass, "named", ("entity_registry_updated", ent.entity_id)):
        reg.async_update_entity_options(ent.entity_id, DOMAIN, {**(ent.options.get(DOMAIN) or {}), _KEY: dict(wanted)})
