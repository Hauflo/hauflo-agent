"""Every store Hauflo keeps in HA's .storage: one class, so a later shape change is a migration, never a crash."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

VERSION = 1
MINOR_VERSION = 1
_LOCKS = "hauflo_store_locks"
_LOGGER = logging.getLogger(__name__)


class HaufloStore(Store):
    def __init__(self, hass: HomeAssistant, key: str) -> None:
        super().__init__(hass, VERSION, key, minor_version=MINOR_VERSION)

    async def _async_migrate_func(self, old_major_version: int, old_minor_version: int, old_data: Any) -> Any:
        return old_data

    async def async_load(self) -> Any:
        """The saved dict, or None: a file holding a list, a number or a string (a hand edit, a newer agent, a half-written file) reads as «nothing saved» — every reader takes None as a new install, none fails on `.get`."""
        data = await super().async_load()
        if data is None or isinstance(data, dict):
            return data
        _LOGGER.warning("Store %s holds %s, not a dict — read as empty", self.key, type(data).__name__)
        return None


def store_lock(hass: HomeAssistant, key: str) -> asyncio.Lock:
    """One read-change-write of a store at a time: each call makes its own Store, which reads the file, not a write still under way — two requests at once would each save their own change over the other's."""
    return hass.data.setdefault(_LOCKS, {}).setdefault(key, asyncio.Lock())
