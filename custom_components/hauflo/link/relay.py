"""A channel opened to this HA and a REST request relayed to it: each always answered to Hauflo, whatever fails here."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from types import NoneType
from typing import Any

import aiohttp

from .. import backup
from ..const import LOCKED_CODE
from ..policy.const import max_channels
from ..policy.http import http_refusal
from ..policy.scrub import alice_creds_to_ha, scrub_config, scrub_diagnostics
from ..policy.ws import http_changes, http_locked
from .common import connect_timeout, heartbeat, request_timeout
from .host import AgentHost
from .wire import dumps, ha_message_max

_LOGGER = logging.getLogger(__name__)
_LINK_GONE = (aiohttp.ClientError, ConnectionError)


class AgentRelayMixin(AgentHost):
    """Opens the cloud's channels and answers its REST requests."""

    async def _open_channel(self, ch: int) -> None:
        if len(self.channels) + len(self._opening) >= max_channels() or ch in self.channels or ch in self._opening:
            await self.send({"t": "ws_closed", "ch": ch})
            return
        mine, link = (object(), self.ws)
        self._opening[ch] = mine
        local: aiohttp.ClientWebSocketResponse | None = None
        try:
            async with asyncio.timeout(connect_timeout()):
                local = await self.local_session.ws_connect(
                    f"{self.local_base}/api/websocket", heartbeat=heartbeat(), max_msg_size=ha_message_max()
                )
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.warning("Hauflo: channel %s to HA not opened: %s", ch, err or type(err).__name__)
        except Exception:
            _LOGGER.exception("Hauflo: channel %s to HA not opened", ch)
        wanted = self._opening.get(ch) is mine and self.ws is link
        if self._opening.get(ch) is mine:
            del self._opening[ch]
        if local is None or not wanted:
            if local is not None:
                await local.close()
            if wanted:
                await self.send({"t": "ws_closed", "ch": ch})
            return
        self.channels[ch] = local
        try:
            async for msg in local:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    data = self._track(ch, msg.data) if self._pending or self._note_subs else msg.data
                    await self.send({"t": "ws_msg", "ch": ch, "data": data})
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    _LOGGER.warning("Hauflo: channel %s to HA broke: %s", ch, local.exception() or "error")
        except _LINK_GONE as err:
            _LOGGER.debug("Hauflo: channel %s ended: %s", ch, err)
        except Exception:
            _LOGGER.exception("Hauflo: channel %s failed", ch)
        finally:
            for key in [k for k in self._pending if k[0] == ch]:
                del self._pending[key]
            self._note_subs = {k for k in self._note_subs if k[0] != ch}
            if self.channels.get(ch) is local:
                del self.channels[ch]
                await local.close()
                with contextlib.suppress(*_LINK_GONE):
                    await self.send({"t": "ws_closed", "ch": ch})

    async def _close_channel(self, ch: int, tell: bool) -> None:
        self._opening.pop(ch, None)
        local = self.channels.pop(ch, None)
        if local is not None:
            await local.close()
        if tell:
            await self.send({"t": "ws_closed", "ch": ch})

    async def _http(self, f: dict[str, Any]) -> None:
        try:
            status, body = await self._http_answer(f)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.warning("Hauflo: %s %s — HA didn't answer: %s", f.get("method"), self._path_of(f), err)
            status, body = (502, str(err) or type(err).__name__)
        except Exception:
            _LOGGER.exception("Hauflo: %s %s failed", f.get("method"), self._path_of(f))
            status, body = (500, dumps({"code": "failed"}))
        await self.send({"t": "http_res", "id": f.get("id"), "status": status, "body": body})

    @staticmethod
    def _path_of(f: dict[str, Any]) -> str:
        return str(f.get("path", "")).split("?")[0]

    async def _http_answer(self, f: dict[str, Any]) -> tuple[int, str]:
        path = str(f.get("path", ""))
        method, body = (f.get("method", "GET"), f.get("body"))
        if not isinstance(method, str) or not isinstance(body, (str, NoneType)):
            return (400, dumps({"code": "bad_request"}))
        method = method.upper()
        if self.locked and http_locked(method, path, body):
            _LOGGER.info("Hauflo: %s %s refused — changes by Hauflo are switched off in HA", method, self._path_of(f))
            return (423, dumps({"code": LOCKED_CODE}))
        why = http_refusal(self.hass, method, path, body, self.owned_entries, self._flow_memo, self.owned)
        if why is not None:
            tail = f" ({why})" if why else ""
            _LOGGER.warning("Hauflo: %s %s isn't allowed through the tunnel%s", method, self._path_of(f), tail)
            return (403, f"Hauflo agent: not allowed{tail}")
        if http_changes(method, path) and (not backup.fresh(self.hass)):
            return (428, dumps({"code": "backup_required"}))
        async with self.local_session.request(
            method,
            f"{self.local_base}{path}",
            data=body,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            timeout=aiohttp.ClientTimeout(total=request_timeout()),
        ) as res:
            text = await res.text()
            if res.status == 200 and path.startswith("/api/config/config_entries/flow/"):
                self._track_entry(text)
                text = alice_creds_to_ha(self.hass, text)
            if res.status == 200 and path.split("?")[0].startswith("/api/diagnostics/"):
                text = scrub_diagnostics(text)
            if res.status == 200 and path.split("?")[0] == "/api/config":
                with contextlib.suppress(ValueError):
                    text = dumps(scrub_config(json.loads(text)))
            return (res.status, text)
