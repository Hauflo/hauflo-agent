"""HA's helpers (input_boolean, input_text…) made, renamed and removed through HA's own websocket commands — what HA's helper editor sends (``<domain>/list|create|update|delete``), run in-process on a websocket connection of the agent's own system user (``ha_ws``)."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .ha_ws import CommandError as HelperError, LocalCommands, agent_user

__all__ = ["HelperCommands", "HelperError", "agent_user", "async_store"]
_LOGGER = logging.getLogger(__name__)


class HelperCommands(LocalCommands):
    """One helper domain's items (``data``: id → item, as HA's ``<domain>/list`` gives them) and its changes — each a websocket command with the same checks (schema, admin) as the helper editor's."""

    def __init__(self, hass: HomeAssistant, domain: str, user: User) -> None:
        super().__init__(hass, user, domain)
        self.domain = domain
        self.data: dict[str, dict[str, Any]] = {}

    async def _call(self, command: str, **fields: Any) -> Any:
        return await self.call(f"{self.domain}/{command}", **fields)

    async def async_load(self) -> None:
        self.data = {str(i["id"]): i for i in await self._call("list") or [] if isinstance(i, dict) and "id" in i}

    async def async_create_item(self, data: dict[str, Any]) -> dict[str, Any]:
        item = await self._call("create", **data)
        self.data[str(item["id"])] = item
        return item

    async def async_update_item(self, item_id: str, data: dict[str, Any]) -> dict[str, Any]:
        item = await self._call("update", **{f"{self.domain}_id": item_id}, **data)
        self.data[str(item["id"])] = item
        return item

    async def async_delete_item(self, item_id: str) -> None:
        await self._call("delete", **{f"{self.domain}_id": item_id})
        self.data.pop(item_id, None)


async def async_store(hass: HomeAssistant, domain: str) -> HelperCommands | None:
    """A helper domain's store with its items read; None when HA has no such commands (the domain not set up) or the agent isn't set up (no user of its own)."""
    if domain not in hass.config.components or not (entries := hass.config_entries.async_entries(DOMAIN)):
        return None
    try:
        store = HelperCommands(hass, domain, await agent_user(hass, entries[0]))
        await store.async_load()
    except Exception as err:
        _LOGGER.warning("Hauflo: %s helpers out of reach: %s", domain, err)
        return None
    return store
