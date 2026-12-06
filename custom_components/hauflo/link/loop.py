"""The link to Hauflo: knocks, says hello, takes the «welcome», relays frames, knocks again when it drops."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import logging
import random
from typing import Any

import aiohttp
from homeassistant.components import persistent_notification
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.util import dt as dt_util

from .. import issues, servers
from ..const import DATA_UNLINKED, VERSION
from ..guard import contained
from ..signals import store as signals_store
from . import wire
from .common import (
    FEATURES,
    connect_timeout,
    good_hosts,
    heartbeat,
    local_token,
    reconnect_first,
    reconnect_hint_wait,
    reconnect_max,
    unlinked_retry,
    welcome_timeout,
)
from .host import AgentHost

_LOGGER = logging.getLogger(__name__)
_NETWORK = (aiohttp.ClientError, TimeoutError, OSError)


def _next_wait(delay: float, hinted: bool, uniform: Callable[[float, float], float] = random.uniform) -> float:
    if hinted:
        return uniform(*reconnect_hint_wait())
    return delay * uniform(0.5, 1.5)


@dataclass
class Knock:
    """Where the next knock goes and how long it waits; the flags of the knock now (reset at each)."""

    hosts: list[str]
    delay: float
    missed: int = 0
    hinted: bool = False
    welcomed: bool = False
    unlinked: bool = False


@dataclass
class LinkTrouble:
    """For diagnostics: since when the link is down, the last error's kind and how many knocks failed in a row."""

    down_since: str | None = None
    last_error: str | None = None
    failures: int = 0
    _kinds: list[str] = field(default_factory=list, repr=False)

    def down(self, err: BaseException | None) -> None:
        if self.down_since is None:
            self.down_since = dt_util.utcnow().isoformat()
        if err is not None:
            self.last_error = type(err).__name__
            self.failures += 1

    def up(self) -> None:
        self.down_since = None
        self.failures = 0

    def facts(self) -> dict[str, Any]:
        return {"down_since": self.down_since, "last_error": self.last_error, "failures": self.failures}


class AgentLinkMixin(AgentHost):
    """`run` of the agent (link/agent.py): the hosts of its region, the back-off, the «welcome»."""

    async def run(self) -> None:
        self._watch_link(False)
        with contained(_LOGGER, "Hauflo: the monitoring label not made", level=logging.ERROR):
            await self._ensure_label()
        k = Knock(hosts=servers.same_region(self.server, good_hosts(self.hass)), delay=reconnect_first())
        while not self.stopped:
            k.hinted = k.welcomed = k.unlinked = False
            host = k.hosts[k.missed % len(k.hosts)]
            try:
                if self.refresh is None:
                    self.refresh = await local_token(self.hass, self.entry)
                await self._knock(host, k)
            except _NETWORK as err:
                _LOGGER.debug("Hauflo link down: %s", err)
                self.trouble.down(err)
            except Exception as err:
                _LOGGER.exception("Hauflo: the link failed, reconnecting")
                self.trouble.down(err)
            finally:
                await self._link_closed()
            if self.stopped:
                break
            if k.unlinked:
                await asyncio.sleep(unlinked_retry())
                continue
            if not k.welcomed:
                k.missed += 1
                if k.missed % len(k.hosts):
                    continue
            await asyncio.sleep(_next_wait(k.delay, k.hinted))
            k.delay = min(k.delay * 2, reconnect_max())

    async def _knock(self, host: str, k: Knock) -> None:
        async with contextlib.AsyncExitStack() as stack:
            async with asyncio.timeout(connect_timeout()):
                ws = await stack.enter_async_context(
                    self.session.ws_connect(servers.ws_url(host), heartbeat=heartbeat(), max_msg_size=wire.frame_max())
                )
            self.ws = ws
            await self.send(
                {
                    "t": "hello",
                    "token": self.secret,
                    "version": VERSION,
                    "haVersion": HA_VERSION,
                    "instance": await self._instance(),
                    "features": FEATURES,
                    "boot": wire.BOOT,
                    "signalsHash": signals_store.current_hash(self.hass),
                }
            )
            async with asyncio.timeout(welcome_timeout()) as waiting:
                async for msg in ws:
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        continue
                    try:
                        frame = await self._parse(msg.data)
                    except ValueError:
                        _LOGGER.warning("Hauflo: unreadable frame dropped")
                        continue
                    if not isinstance(frame, dict):
                        continue
                    if frame.get("t") == "reconnect":
                        k.hinted = True
                        continue
                    if frame.get("t") == "welcome":
                        waiting.reschedule(None)
                        self._welcome(frame, host, k, ws)
                        continue
                    with contained(_LOGGER, "Hauflo: frame %s failed", frame.get("t"), level=logging.ERROR):
                        await self._on_frame(frame)
            if ws.close_code == 4003:
                k.unlinked = True
                self.hass.data[DATA_UNLINKED] = True
                issues.raise_issue(self.hass, issues.UNLINKED)
                self.entry.async_start_reauth(self.hass)
                return
            k.hinted = k.hinted or ws.close_code in (1001, 1012)

    def _welcome(self, frame: dict[str, Any], host: str, k: Knock, ws: aiohttp.ClientWebSocketResponse) -> None:
        self._set_linked(True)
        self.trouble.up()
        k.delay = reconnect_first()
        k.welcomed = True
        k.missed = 0
        self._spawn(self._status_loop(ws))
        if engine := self.engine:
            engine.on_change = self.status_now
        steps: list[tuple[str, Callable[[], None]]] = [
            ("the good host", lambda: self._remember_host(host, k)),
            ("the wire", lambda: self.wire.peer(frame)),
            ("«unlinked» cleared", self._linked_again),
            (
                "version check",
                lambda: issues.sync_version(self.hass, VERSION, frame.get("minVersion"), frame.get("latest")),
            ),
            ("bus memory", lambda: self.knx_memory.from_cloud(frame.get("knxHeardAt"))),
        ]
        for name, step in steps:
            with contained(_LOGGER, "Hauflo: welcome — %s failed", name, level=logging.ERROR):
                step()

    def _remember_host(self, host: str, k: Knock) -> None:
        if host != k.hosts[0]:
            good_hosts(self.hass).remember(host)
            k.hosts = servers.same_region(self.server, good_hosts(self.hass))

    def _linked_again(self) -> None:
        self.hass.data.pop(DATA_UNLINKED, None)
        persistent_notification.async_dismiss(self.hass, "hauflo_unlinked")
        issues.clear_issue(self.hass, issues.UNLINKED)

    async def _link_closed(self) -> None:
        self.ws = None
        self.wire.reset()
        self._opening.clear()
        self._set_linked(False)
        if not self.linked and (not self.stopped):
            self.trouble.down(None)
        for ch in list(self.channels):
            with contained(_LOGGER, "Hauflo: channel %s not closed", ch):
                await self._close_channel(ch, tell=False)
