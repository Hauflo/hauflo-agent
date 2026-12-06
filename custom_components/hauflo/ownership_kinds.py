"""Which entities are Hauflo's and of which kind — the one rule the labels, the sensor and the tunnel go by."""

from __future__ import annotations

import functools

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import ACK_PREFIX, ALARM_PREFIX, CHATTER_PREFIX, DOMAIN, OPEN_PREFIX, PUSH_SCRIPT, RUN_PREFIX
from .tuning import tuning

_AUTOMATION_PREFIX = "hauflo_auto_"
_l = functools.cache(lambda: tuning()["labels"])
kinds_cfg = functools.cache(lambda: _l()["kinds"])
_client_kinds = functools.cache(lambda: set(_l()["client_kinds"]))
_service_kinds = functools.cache(lambda: set(_l()["service_kinds"]))


def label_kinds(kind: str | None, entry: er.RegistryEntry, protected: bool, *, labels: bool = True) -> set[str]:
    """The kind labels an entity of Hauflo's carries (tuning.json labels): none for anything not Hauflo's."""
    if kind is None:
        return set()
    out = {"protected"} if protected else set()
    hidden = entry.hidden_by is not None if labels else entry.hidden_by is er.RegistryEntryHider.INTEGRATION
    if kind in _service_kinds() or (kind in _client_kinds() and (entry.entity_category is not None or hidden)):
        out.add("service")
    elif kind in _client_kinds():
        out.add("client")
    return out


def service_entity(hass: HomeAssistant, entity_id: str) -> bool:
    """«Служебное» of Hauflo's (the label's rule, label_kinds): the agent's own switches / sensors (a rule's on / off, «Зима / Лето автоматически»), the alarms' helpers, a hidden or config / diagnostic entity — never something a rule, a schedule or a picker changes (HA's own area targets skip the hidden and categorised ones too)."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return False
    kind = kind_of(entry, {entry.unique_id}, {entry.config_entry_id} if entry.config_entry_id else set())
    return "service" in label_kinds(kind, entry, False, labels=False)


def kind_of(entry: er.RegistryEntry, owned: set[str], owned_entries: set[str]) -> str | None:
    """Hauflo's own (and which kind) — the same rule the tunnel uses for what Hauflo may change."""
    if entry.platform == "knx":
        return "knx" if entry.unique_id in owned else None
    if entry.platform in ("group", "template") and entry.entity_id.startswith(f"binary_sensor.{ALARM_PREFIX}"):
        return "alarm"
    if entry.platform == "script" and (entry.unique_id == PUSH_SCRIPT or str(entry.unique_id).startswith(RUN_PREFIX)):
        return "alarm"
    if entry.platform == "group":
        return "group" if entry.config_entry_id in owned_entries else None
    if entry.platform == "homeassistant" and entry.domain == "scene":
        return "scene" if str(entry.unique_id).startswith("hauflo_") else None
    if entry.platform == "automation":
        if str(entry.unique_id).startswith(ALARM_PREFIX):
            return "alarm"
        return "automation" if str(entry.unique_id).startswith(_AUTOMATION_PREFIX) else None
    if entry.platform == "input_boolean" and str(entry.unique_id).startswith((ACK_PREFIX, OPEN_PREFIX)):
        return "alarm"
    if entry.platform == "input_text" and str(entry.unique_id).startswith(CHATTER_PREFIX):
        return "alarm"
    if entry.platform == DOMAIN:
        return "agent"
    return None
