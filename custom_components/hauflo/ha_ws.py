from __future__ import annotations

import asyncio
import contextvars
import functools
import json
import logging
from typing import Any

from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.auth.models import User
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import CONF_REFRESH_TOKEN_ID, CONF_USER_ID, DOMAIN
from .tuning import tuning

_LOGGER = logging.getLogger(__name__)
_USER_LOCK = f"{DOMAIN}_user_lock"
timeout = functools.cache(lambda: tuning()["notify"]["helper_command_s"])


class CommandError(Exception):
    """HA refused a command (its code and message), or it is not there."""


async def agent_user(hass: HomeAssistant, entry: ConfigEntry) -> User:
    """The agent's own system user (an admin, made once and kept with the entry) — the tunnel's tokens and the local commands are its."""
    async with hass.data.setdefault(_USER_LOCK, asyncio.Lock()):
        if (uid := entry.data.get(CONF_USER_ID)) and (user := (await hass.auth.async_get_user(uid))) is not None:
            return user
        user = await hass.auth.async_create_system_user("Hauflo agent", group_ids=[GROUP_ID_ADMIN])
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_USER_ID: user.id, CONF_REFRESH_TOKEN_ID: None}
        )
        return user


class LocalCommands:
    """One in-process websocket connection: ``call(type, **fields)`` answers as HA answers the frontend."""

    def __init__(self, hass: HomeAssistant, user: User, name: str = "local") -> None:
        self.hass = hass
        self._id = 0
        self._waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        log = logging.LoggerAdapter(_LOGGER, {"connid": f"{DOMAIN}-{name}"})
        self._conn = contextvars.copy_context().run(
            websocket_api.ActiveConnection, log, hass, self._answer, user, None, None
        )

    @callback
    def _answer(self, msg: bytes | str | dict[str, Any]) -> None:
        if isinstance(msg, (bytes, str)):
            msg = json.loads(msg)
        if isinstance(msg, dict) and (fut := self._waiting.pop(msg.get("id"), None)) is not None and (not fut.done()):
            fut.set_result(msg)

    async def call(self, command: str, **fields: Any) -> Any:
        self._id += 1
        msg_id = self._id
        fut: asyncio.Future[dict[str, Any]] = self.hass.loop.create_future()
        self._waiting[msg_id] = fut
        self._conn.async_handle({"id": msg_id, "type": command, **fields})
        try:
            msg = await asyncio.wait_for(fut, timeout())
        finally:
            self._waiting.pop(msg_id, None)
        if not msg.get("success"):
            err = msg.get("error") or {}
            raise CommandError(f"{command}: {err.get('code')} {err.get('message')}")
        return msg.get("result")


async def async_try(hass: HomeAssistant, command: str, **fields: Any) -> tuple[bool, Any]:
    """(answered, result) of HA's public command; not answered when the agent isn't set up or HA has no such command (its integration not loaded) — the caller then uses HA's own data, as before."""
    if "websocket_api" not in hass.config.components or not (entries := hass.config_entries.async_entries(DOMAIN)):
        return (False, None)
    try:
        return (True, await LocalCommands(hass, await agent_user(hass, entries[0]), command).call(command, **fields))
    except (CommandError, TimeoutError) as err:
        _LOGGER.debug("Hauflo: %s not answered (%s): HA's own data used instead", command, err)
        return (False, None)


async def async_read(hass: HomeAssistant, command: str, **fields: Any) -> Any | None:
    """A read through HA's public command; None when it wasn't answered (see ``async_try``)."""
    return (await async_try(hass, command, **fields))[1]
