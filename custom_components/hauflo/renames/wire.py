"""The rename hub set up with the entry: the modules that keep entity_ids subscribed (the alarm rules, the names Hauflo set), the cloud told through the status, a rules' copy from the cloud with an id renamed here read with the new id."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ..notify import renamed as notify_renamed
from .hub import Renames

if TYPE_CHECKING:
    from ..link.agent import Agent


async def async_wire(hass: HomeAssistant, entry: ConfigEntry, agent: Agent) -> Renames:
    hub = Renames(hass)
    hub.on_change = agent.status_now

    def _notify_ids() -> set[str]:
        return agent.engine.kept_ids() if agent.engine is not None else set()

    async def _notify(mapping: dict[str, str]) -> None:
        if agent.engine is not None:
            await notify_renamed.apply_renames(hass, agent.engine, mapping)

    hub.subscribe("alarm rules", _notify_ids, _notify)

    def _names_ids() -> set[str]:
        return set(agent.ownership.names) if agent.ownership is not None else set()

    async def _names(mapping: dict[str, str]) -> None:
        if agent.ownership is not None:
            for old, new in mapping.items():
                agent.ownership.remember_name(new, old_entity_id=old, named=False)

    hub.subscribe("Hauflo's names", _names_ids, _names)
    if agent.engine is not None:
        engine = agent.engine

        def _fresh(raw: Any) -> Any:
            return notify_renamed.rename_config(raw, hub.recent_map()) or raw

        engine.renamed = _fresh
        engine.on_rules = hub.touch
    await hub.async_start()
    agent.renames = hub
    entry.async_on_unload(hub.async_stop)
    return hub
