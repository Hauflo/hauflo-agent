"""The name of an entity as a person says it (class 59): one chain for every text the agent shows or sends."""

from __future__ import annotations

import re

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er

FRIENDLY = "friendly_name"


def friendly(state: State | None) -> str:
    """HA's friendly name of the state, stripped; «» without a state or a name."""
    return str(state.attributes.get(FRIENDLY) or "").strip() if state else ""


def label(hass: HomeAssistant, entity_id: str, state: State | None = None) -> str:
    """What a person calls the device: HA's friendly name, else the registry's name, else its device's name, and the raw object id only when nothing else exists."""
    if name := friendly(state or hass.states.get(entity_id)):
        return plain(once(name))
    entry = er.async_get(hass).async_get(entity_id)
    if entry:
        if name := (entry.name or entry.original_name or ""):
            return plain(once(str(name)))
        if (
            entry.device_id
            and (device := dr.async_get(hass).async_get(entry.device_id))
            and (name := (device.name_by_user or device.name or ""))
        ):
            return plain(once(str(name)))
    return plain(entity_id.partition(".")[2] or entity_id)


_SNAKE = re.compile("\\b[a-z0-9]+(?:_[a-z0-9]+)+\\b")


def plain(name: str) -> str:
    """A machine id said as words: the snake_case tokens spaced, as HA itself says an entity without a name."""
    out = _SNAKE.sub(lambda m: m.group(0).replace("_", " "), name.strip())
    return out[:1].upper() + out[1:] if out != name.strip() else out


def once(name: str) -> str:
    """Collapses a name that says the same thing twice («Звонок в дверь Звонок в дверь» → «Звонок в дверь»)."""
    half, rest = (len(name) // 2, len(name) % 2)
    if rest and name[half] == " " and (name[:half] == name[half + 1 :]):
        return name[:half]
    return name


def jinja_label(e: str) -> str:
    """The Jinja of an entity's name in a native push (`e` is the entity expression): its friendly name, else its object id in words («leak_bath» → «Leak bath», as label() and HA say an unnamed entity) — never the raw id."""
    return f"(state_attr({e}, '{FRIENDLY}') or ({e}.split('.')[1] | replace('_', ' ') | capitalize))"
