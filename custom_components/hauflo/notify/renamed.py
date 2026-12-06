"""The alarms' subscriber of the rename hub (renames/hub.py): the rules carried to the new ids (rekey.py), then the automations HA runs for them written again by the one writer (independent/sync.py) — HA's automation, its «все датчики» group, its «снова в норме» and the button's script watch the renamed entity."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant

from ..independent import sync as independent_sync
from .engine import NotifyEngine
from .rekey import rename_config, rule_ids

_LOGGER = logging.getLogger(__name__)
__all__ = ["apply_renames", "rename_config", "rule_ids"]


async def apply_renames(hass: HomeAssistant, engine: NotifyEngine, mapping: dict[str, str]) -> bool:
    """Carry a map old → new into the rules and HA's automations for them; False — none kept a renamed id."""
    if not await engine.async_renamed(mapping):
        return False
    if engine.native:
        res = await independent_sync.async_sync(hass, engine)
        if res.get("error") or res.get("kept_edited"):
            _LOGGER.warning(
                "Hauflo: after a rename the alarm automations were not all written again: %s",
                res.get("error") or res.get("kept_edited"),
            )
    return True
