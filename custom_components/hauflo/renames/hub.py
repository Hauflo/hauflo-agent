"""The one listener for an entity_id renamed in HA's entity registry (Settings → Entities → «ID объекта»)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
import functools
import logging
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .. import own_change
from ..guard import contained
from ..storage import HaufloStore
from ..tuning import tuning
from . import chain

_LOGGER = logging.getLogger(__name__)
STORE_KEY = "hauflo.renames"
flush_delay = functools.cache(lambda: tuning()["renames"]["flush_delay_s"])
log_max = functools.cache(lambda: int(tuning()["renames"]["log_max"]))
index_save = functools.cache(lambda: tuning()["renames"]["index_save_s"])
Ids = Callable[[], Iterable[str]]
Apply = Callable[[dict[str, str]], Awaitable[None]]


@callback
def _is_rename(data: er.EventEntityRegistryUpdatedData) -> bool:
    return (
        data.get("action") == "update"
        and isinstance((old := data.get("old_entity_id")), str)
        and (old != data.get("entity_id"))
    )


class Renames:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store: HaufloStore = HaufloStore(hass, STORE_KEY)
        self.pending: dict[str, str] = {}
        self._inflight: dict[str, str] = {}
        self.log: list[dict[str, str]] = []
        self.index: dict[str, list[str]] = {}
        self._subs: list[tuple[str, Ids, Apply]] = []
        self._lock = asyncio.Lock()
        self._timer: Callable[[], None] | None = None
        self._unsub: Callable[[], None] | None = None
        self._unsub_started: Callable[[], None] | None = None
        self.on_change: Callable[[], None] | None = None

    def subscribe(self, name: str, ids: Ids, apply: Apply) -> None:
        """A module that keeps entity_ids: `ids` — the ones it keeps now, `apply(map)` — carries old → new into its store and what is built from it; called with a map that may name ids it doesn't keep (then nothing changes)."""
        self._subs.append((name, ids, apply))

    def watched(self) -> set[str]:
        out: set[str] = set()
        for name, ids, _apply in self._subs:
            with contained(_LOGGER, "Hauflo: the ids %s keeps not read", name):
                out.update(i for i in ids() if isinstance(i, str))
        return out

    async def async_start(self) -> None:
        saved = await self.store.async_load()
        saved = saved if isinstance(saved, dict) else {}
        pend = saved.get("pending")
        if isinstance(pend, dict):
            self.pending = {k: v for k, v in pend.items() if isinstance(k, str) and isinstance(v, str) and (k != v)}
        self.log = [
            {"old": x["old"], "new": x["new"], "at": x["at"]}
            for x in saved.get("log") or []
            if isinstance(x, dict) and all(isinstance(x.get(f), str) for f in ("old", "new", "at"))
        ][-log_max() :]
        idx = saved.get("index")
        if isinstance(idx, dict):
            self.index = {
                k: [str(v[0]), str(v[1])] for k, v in idx.items() if isinstance(v, list) and len(v) == 2 and all(v)
            }
        self._unsub = own_change.listen(
            self.hass, er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry, skip=(), event_filter=_is_rename
        )
        self._unsub_started = async_at_started(self.hass, self._started)

    async def _started(self, _hass: HomeAssistant) -> None:
        self._unsub_started = None
        for old, new in self._missed():
            self._add(old, new)
        await self.async_flush()

    @callback
    def async_stop(self) -> None:
        for unsub in (self._unsub, self._timer, self._unsub_started):
            if unsub:
                unsub()
        self._unsub = self._timer = self._unsub_started = None

    def _data(self) -> dict[str, Any]:
        pending = dict(self._inflight)
        for old, new in self.pending.items():
            chain.add(pending, old, new)
        return {"pending": pending, "log": self.log, "index": self._index()}

    def _index(self) -> dict[str, list[str]]:
        reg = er.async_get(self.hass)
        out: dict[str, list[str]] = {}
        for eid in self.watched():
            if (entry := reg.async_get(eid)) is not None:
                out[eid] = [entry.platform, entry.unique_id]
            elif eid in self.index:
                out[eid] = self.index[eid]
        for eid, key in self.index.items():
            if eid not in out and reg.async_get(eid) is None and (self._by_key(eid, key) not in (None, eid)):
                out[eid] = key
        return out

    @callback
    def touch(self) -> None:
        """What a module keeps changed: the watched ids written again a while later (and at HA's stop)."""
        self.store.async_delay_save(self._data, index_save())

    def _by_key(self, eid: str, key: list[str]) -> str | None:
        return er.async_get(self.hass).async_get_entity_id(eid.partition(".")[0], key[0], key[1])

    def _missed(self) -> list[tuple[str, str]]:
        reg = er.async_get(self.hass)
        out = []
        for eid, key in self.index.items():
            if reg.async_get(eid) is None and (new := self._by_key(eid, key)) and (new != eid):
                out.append((eid, new))
        return out

    @callback
    def _on_registry(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        data = event.data
        if self._add(str(data.get("old_entity_id")), str(data["entity_id"])):
            self.schedule()

    @callback
    def _add(self, old: str, new: str) -> bool:
        if old not in self.watched() and old not in self.index and (old not in self.pending.values()):
            return False
        chain.add(self.pending, old, new)
        self.log = [*self.log, {"old": old, "new": new, "at": dt_util.utcnow().isoformat()}][-log_max() :]
        self.store.async_delay_save(self._data, 0)
        return True

    @callback
    def schedule(self) -> None:
        if self._timer:
            self._timer()

        async def _run(_now: Any) -> None:
            self._timer = None
            await self.async_flush()

        self._timer = async_call_later(self.hass, flush_delay(), _run)

    async def async_flush(self) -> None:
        """The renames heard so far carried into every module, one burst at a time."""
        async with self._lock:
            if not self.pending:
                return
            self._inflight, self.pending = (self.pending, {})
            mapping = dict(self._inflight)
            _LOGGER.info("Hauflo: entities renamed in HA, carried into Hauflo's rules: %s", mapping)
            for name, _ids, apply in self._subs:
                with contained(_LOGGER, "Hauflo: renamed entities not carried into %s", name, level=logging.ERROR):
                    await apply(mapping)
            self._inflight = {}
            for old in mapping:
                self.index.pop(old, None)
            self.index = self._index()
            await self.store.async_save(self._data())
        if self.on_change:
            self.on_change()

    def recent_map(self) -> dict[str, str]:
        """The logged renames whose old id is gone from HA: the cloud's copy of the rules may still say it."""
        reg = er.async_get(self.hass)
        mapping = chain.compose([(x["old"], x["new"]) for x in self.log])
        return {old: new for old, new in mapping.items() if reg.async_get(old) is None}

    def recent(self) -> list[dict[str, str]]:
        """For the cloud (the status): the last renames of watched ids, oldest first, each with its time."""
        return list(self.log)
