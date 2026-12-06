"""The engines' one-off tasks, tied to Hauflo's config entry."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LIVE = (ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.LOADED, ConfigEntryState.UNLOAD_IN_PROGRESS)


def spawn[R](
    hass: HomeAssistant, target: Coroutine[Any, Any, R], name: str | None = None, *, eager_start: bool = True
) -> asyncio.Task[R]:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state in _LIVE:
            return entry.async_create_task(hass, target, name or "hauflo", eager_start)
    return hass.async_create_task(target, name, eager_start)
