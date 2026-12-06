"""«Журнал действий»: the store, its lifecycle and what the cloud and the logbook read."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
import datetime as dt
import hashlib
import json
import re
import secrets
from typing import Any

from homeassistant.const import EVENT_CALL_SERVICE, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util import dt as dt_util

from .. import own_change
from ..const import DOMAIN
from ..listen import listen_bus, listen_once
from ..storage import HaufloStore
from .common import EVENT, STORE_KEY, t_cfg
from .knx import KnxIndex
from .record import JournalRecordMixin
from .words import load as load_words

IA = "^\\d{1,2}\\.\\d{1,2}\\.\\d{1,3}$"


def devices_hash(devices: dict[str, Any]) -> str:
    """The same map → the same hash, in the agent and in the cloud (backend agent/actions/devices.ts)."""
    text = json.dumps(devices, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def journal_in(hass: HomeAssistant) -> Journal | None:
    """The loaded entry's journal; None — not started."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if (j := getattr(entry.runtime_data, "journal", None)) is not None:
            return j
    return None


def note_ack(hass: HomeAssistant, what: str, who: str, entity_id: str | None = None) -> None:
    """An alarm accepted (notify/delivery.py): one more action of a person."""
    if (j := journal_in(hass)) is not None:
        j.note_ack(what, who, entity_id)


class Journal(JournalRecordMixin):
    """One per loaded entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        agent_user: Callable[[], str | None],
        engines: Callable[[], list[Any]],
        area: Callable[[str], str | None],
    ) -> None:
        self.hass = hass
        self.agent_user = agent_user
        self.engines = engines
        self.area = area
        self.store = HaufloStore(hass, STORE_KEY)
        self.data: dict[str, Any] = {"epoch": secrets.token_hex(4), "seq": 0, "rows": [], "devices": {}}
        self.knx = KnxIndex(hass)
        self._since: float | None = None
        self._runs: OrderedDict[str, tuple[str, str | None, bool]] = OrderedDict()
        self._calls: deque[str] = deque(maxlen=int(t_cfg()["ctx_max"]))
        self._scene_ctx: deque[str] = deque(maxlen=int(t_cfg()["ctx_max"]))
        self._users: dict[str, tuple[str, bool]] = {}
        self._moving: dict[str, tuple[Any, Any, float, dt.datetime]] = {}
        self._waiting: set[Callable[[], None]] = set()
        self._open: dict[tuple[str, str], tuple[dict[str, Any], float, Callable[[], None]]] = {}
        self._unsubs: list[Callable[[], None]] = []
        self.words: dict[str, dict[str, str]] = {}

    async def async_start(self) -> None:
        stored = await self.store.async_load()
        if isinstance(stored, dict) and isinstance(stored.get("rows"), list):
            for k in ("epoch", "seq", "rows", "devices"):
                if isinstance(stored.get(k), type(self.data[k])):
                    self.data[k] = stored[k]
        await self._load_users()
        self.words = await load_words(self.hass)
        self._unsubs += [
            listen_bus(self.hass, "state_changed", self._changed),
            listen_bus(self.hass, "automation_triggered", self._run),
            listen_bus(self.hass, "script_started", self._run),
            listen_bus(self.hass, EVENT_CALL_SERVICE, self._called),
            own_change.listen(self.hass, "user_added", self._users_changed, skip=()),
            own_change.listen(self.hass, "user_updated", self._users_changed, skip=()),
            async_track_time_interval(self.hass, self._prune_tick, dt.timedelta(seconds=t_cfg()["prune_every_s"])),
        ]
        if self.hass.state is CoreState.running:
            self._since = dt_util.utcnow().timestamp() + t_cfg()["start_delay_s"]
        else:

            @callback
            def _up(_event: Event) -> None:
                self._since = dt_util.utcnow().timestamp() + t_cfg()["start_delay_s"]

            self._unsubs.append(listen_once(self.hass, EVENT_HOMEASSISTANT_STARTED, _up))
        self.prune()

    async def async_stop(self) -> None:
        """Unloaded or HA stopping: the open rows written and told, the journal saved now (a delayed save is lost)."""
        for unsub in [*self._unsubs, *self._waiting]:
            unsub()
        self._unsubs.clear()
        self._waiting.clear()
        for key in list(self._open):
            self._settle(key)
        await self.store.async_save(self.data)

    async def _load_users(self) -> None:
        self._users = {u.id: (u.name or "", u.system_generated) for u in await self.hass.auth.async_get_users()}

    async def _users_changed(self, _event: Event) -> None:
        await self._load_users()

    def put(self, row: dict[str, Any]) -> None:
        """A new action."""
        key = (row["e"] or row["nm"], row["f"])
        now = dt_util.utcnow().timestamp()
        if (got := self._open.get(key)) is not None:
            prev, t, cancel = got
            same = all(prev.get(k) == row.get(k) for k in ("s", "w", "ia"))
            if same and now - t <= t_cfg()["settle_s"]:
                cancel()
                prev["n"] = row["n"]
                self._open[key] = (prev, now, self._later(key))
                self._save()
                return
            cancel()
            self._settle(key)
        self.data["seq"] += 1
        row = {"id": self.data["seq"], **row}
        self.data["rows"].append(row)
        self._open[key] = (row, now, self._later(key))
        self.prune()
        self._save()

    def _later(self, key: tuple[str, str]) -> Callable[[], None]:

        @callback
        def _fire(_now: Any) -> None:
            self._settle(key)

        return async_call_later(self.hass, t_cfg()["settle_s"], _fire)

    @callback
    def _settle(self, key: tuple[str, str]) -> None:
        got = self._open.pop(key, None)
        if got is None:
            return
        row, _, cancel = got
        cancel()
        if row.get("o") is not None and row.get("o") == row.get("n"):
            self.data["rows"] = [r for r in self.data["rows"] if r["id"] != row["id"]]
            self._save()
            return
        if row["s"] == "knx" and (dev := self.device(row.get("ia"))):
            row = {**row, "dn": dev.get("name"), "dp": dev.get("place")}
        self.hass.bus.async_fire(EVENT, {"entity_id": row["e"], **{k: v for k, v in row.items() if k != "e"}})

    def rows(
        self, after: int | None = None, since: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """Settled rows after `after` (a seq) / from `since` (ISO), oldest first."""
        stop = min((r["id"] for r, _, _ in self._open.values()), default=None)
        cap = min(int(limit or t_cfg()["page_max"]), int(t_cfg()["page_max"]))
        out: list[dict[str, Any]] = []
        for r in self.data["rows"]:
            if stop is not None and r["id"] >= stop:
                break
            if (after is not None and r["id"] <= after) or (since and str(r.get("at", "")) < since):
                continue
            out.append(r)
            if len(out) >= cap:
                break
        return out

    def summary(self) -> dict[str, Any]:
        """For the status: the newest settled row's time (the cloud pulls when it moved — a row still being turned moves it once it settles) and the device map it holds."""
        stop = min((r["id"] for r, _, _ in self._open.values()), default=None)
        at = next((r["at"] for r in reversed(self.data["rows"]) if stop is None or r["id"] < stop), None)
        return {
            "at": at,
            "epoch": self.data["epoch"],
            "devices": devices_hash(self.data["devices"]) if self.data["devices"] else None,
        }

    def prune(self) -> None:
        rows = self.data["rows"]
        cut = (dt_util.utcnow() - dt.timedelta(days=t_cfg()["keep_days"])).isoformat()
        drop = 0
        while drop < len(rows) and (len(rows) - drop > t_cfg()["max_rows"] or str(rows[drop].get("at", "")) < cut):
            drop += 1
        if drop:
            del rows[:drop]
            self._save()

    @callback
    def _prune_tick(self, _now: Any) -> None:
        self.prune()

    def _save(self) -> None:
        self.store.async_delay_save(lambda: self.data, t_cfg()["save_delay_s"])

    def set_devices(self, devices: Any) -> bool:
        """{ia: {"name", "place"}} as the cloud sends it — kept to the known keys and sizes; False — not such a map."""
        if not isinstance(devices, dict) or len(devices) > t_cfg()["devices_max"]:
            return False
        out: dict[str, dict[str, str]] = {}
        for ia, d in devices.items():
            if not isinstance(ia, str) or not re.match(IA, ia) or (not isinstance(d, dict)):
                return False
            got = {k: d[k][: int(t_cfg()["text_max"])] for k in ("name", "place") if isinstance(d.get(k), str) and d[k]}
            if got:
                out[ia] = got
        self.data["devices"] = out
        self._save()
        return True

    def device(self, ia: Any) -> dict[str, str] | None:
        return self.data["devices"].get(ia) if isinstance(ia, str) else None
