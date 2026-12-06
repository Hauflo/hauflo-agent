"""What Hauflo made in this Home Assistant, shown in HA itself so an engineer there can tell it from other entities."""

from __future__ import annotations

from collections.abc import Callable
import functools
import logging
import re
from typing import Any

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    label_registry as lr,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import own_change
from .const import DOMAIN, MONITOR_LABEL
from .ha_ident import ENTITY_ID
from .langs import SITE_LANGS
from .ownership_kinds import kind_of, kinds_cfg, label_kinds, service_entity
from .ownership_labels import LABEL, LABEL_COLOR, LABEL_ICON, LABEL_TEXT, MONITOR_TEXT, SIGNAL, LabelSync
from .storage import HaufloStore
from .tuning import tuning

__all__ = [
    "LABEL",
    "LABEL_COLOR",
    "LABEL_ICON",
    "LABEL_TEXT",
    "LANGS",
    "MAX_LIST",
    "MONITOR_LABEL",
    "MONITOR_TEXT",
    "SIGNAL",
    "STORE_KEY",
    "ZONES_KEY",
    "Ownership",
    "OwnershipSyncView",
    "OwnershipView",
    "clean_plan",
    "entity_area",
    "entity_room",
    "entry_area",
    "kind_of",
    "kinds_cfg",
    "label_kinds",
    "room_area",
    "room_name",
    "service_entity",
    "sync_delay",
    "zones_max",
]
_LOGGER = logging.getLogger(__name__)
STORE_KEY = "hauflo.ownership"
_t = functools.cache(lambda: tuning()["ownership"])
sync_delay = functools.cache(lambda: _t()["sync_delay_s"])
MAX_LIST = 50
_ENTITY = ENTITY_ID
_AREA = re.compile("[a-z0-9_]{1,200}")
zones_max = functools.cache(lambda: _t()["zones_max"])
ZONES_KEY = f"{DOMAIN}_zone_rooms"


def room_area(hass: HomeAssistant, area_id: str | None) -> str | None:
    """The room an area belongs to: a zone area maps to its room's area, any other area to itself."""
    if not area_id:
        return area_id
    return (hass.data.get(ZONES_KEY) or {}).get(area_id, area_id)


def entry_area(hass: HomeAssistant, entry: er.RegistryEntry) -> str | None:
    """The HA area of a registry entry: its own, else its device's."""
    if entry.area_id:
        return entry.area_id
    device = dr.async_get(hass).async_get(entry.device_id) if entry.device_id else None
    return device.area_id if device else None


def entity_area(hass: HomeAssistant, entity_id: str) -> str | None:
    """The HA area of an entity as HA has it: its own, else its device's."""
    entry = er.async_get(hass).async_get(entity_id)
    return None if entry is None else entry_area(hass, entry)


def entity_room(hass: HomeAssistant, entity_id: str) -> str | None:
    """The room an entity is in — its area, a zone area taken as its room."""
    return room_area(hass, entity_area(hass, entity_id))


def room_name(hass: HomeAssistant, entity_id: str) -> str | None:
    """The name of the room an entity is in, as HA's area registry has it (never the area id's slug)."""
    area_id = entity_room(hass, entity_id)
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


LANGS = SITE_LANGS


class Ownership(LabelSync):
    """One per config entry: the label kept in sync, the sensor's facts, the last plan Hauflo told."""

    def __init__(
        self,
        hass: HomeAssistant,
        owned: Callable[[], set[str]],
        owned_entries: Callable[[], set[str]],
        locked: Callable[[], bool],
        protected: Callable[[], set[str]] | None = None,
    ) -> None:
        self.hass = hass
        self._protected = protected or set
        self.kind_ids: dict[str, str] = {}
        self.kind_names: dict[str, dict[str, str]] = {}
        self.kind_texts: dict[str, dict[str, str]] = {}
        self._owned = owned
        self._owned_entries = owned_entries
        self._locked = locked
        self.store: HaufloStore = HaufloStore(hass, STORE_KEY)
        self.label_id: str | None = None
        self.plan: dict[str, Any] | None = None
        self.names: dict[str, str] = {}
        self._unsub: list[Callable[[], None]] = []
        self._timer: Callable[[], None] | None = None
        self.loaded = False
        self._dirty = False

    async def async_start(self) -> None:
        data = await self.store.async_load()
        if isinstance(data, dict) and isinstance(data.get("plan"), dict):
            self.plan = data["plan"]
        self._publish_zones()
        if isinstance(data, dict) and isinstance(data.get("labels"), dict):
            self.kind_ids = {k: v for k, v in data["labels"].items() if k in kinds_cfg() and isinstance(v, str)}
        await self._load_kind_names()
        if isinstance(data, dict) and isinstance(data.get("names"), dict):
            self.names = {k: v for k, v in data["names"].items() if isinstance(k, str) and isinstance(v, str)}
        else:
            owned, entries = (self._owned(), self._owned_entries())
            self.names = {
                e.entity_id: e.name
                for e in er.async_get(self.hass).entities.values()
                if e.name and kind_of(e, owned, entries) == "group"
            }
            self._save()
        self.loaded = True
        self._unsub.append(
            own_change.listen(self.hass, er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed, skip=("ownership",))
        )
        self._unsub.append(
            own_change.listen(self.hass, lr.EVENT_LABEL_REGISTRY_UPDATED, self._registry_changed, skip=("ownership",))
        )
        self.async_sync()

    @callback
    def _publish_zones(self) -> None:
        zones = (self.plan or {}).get("zones")
        self.hass.data[ZONES_KEY] = dict(zones) if isinstance(zones, dict) else {}

    @callback
    def async_stop(self) -> None:
        self.hass.data.pop(ZONES_KEY, None)
        for unsub in self._unsub:
            unsub()
        self._unsub.clear()
        if self._timer:
            self._timer()
            self._timer = None

    def _data(self) -> dict[str, Any]:
        return {"plan": self.plan, "names": self.names, "labels": self.kind_ids}

    @callback
    def _save(self) -> None:
        self._dirty = True
        self.store.async_delay_save(self._data, 1)

    async def async_flush(self) -> None:
        if self._dirty:
            self._dirty = False
            await self.store.async_save(self._data())

    @callback
    def remember_name(self, entity_id: Any, name: Any = None, old_entity_id: Any = None, named: bool = True) -> None:
        """Hauflo changed an entity's registry entry through the tunnel (config/entity_registry/update): the name it set (named) is Hauflo's, a cleared one is forgotten; a new entity_id takes the remembered name along."""
        if not isinstance(entity_id, str):
            return
        before = dict(self.names)
        if isinstance(old_entity_id, str) and old_entity_id != entity_id and (old_entity_id in self.names):
            self.names[entity_id] = self.names.pop(old_entity_id)
        if named:
            if isinstance(name, str) and name:
                self.names[entity_id] = name
            else:
                self.names.pop(entity_id, None)
        if self.names != before:
            self._save()
            async_dispatcher_send(self.hass, SIGNAL)

    @callback
    def _registry_changed(self, _event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        self.schedule()

    @callback
    def schedule(self, delay: float | None = None) -> None:
        """A sync soon — once, after the last of a burst of changes (sync_delay by default)."""
        delay = sync_delay() if delay is None else delay
        if self._timer:
            self._timer()
        self._timer = async_call_later(self.hass, delay, self._run)

    @callback
    def _run(self, _now: Any) -> None:
        self._timer = None
        self.async_sync()

    def _named_by_hauflo(self, entry: er.RegistryEntry, kind: str) -> bool:
        if kind != "alarm" or not entry.config_entry_id:
            return False
        ce = self.hass.config_entries.async_get_entry(entry.config_entry_id)
        return ce is not None and ce.title == entry.name

    @callback
    def facts(self) -> dict[str, Any]:
        owned, entries = (self._owned(), self._owned_entries())
        by_kind: dict[str, int] = {}
        renamed: list[str] = []
        disabled: list[str] = []
        for entry in er.async_get(self.hass).entities.values():
            kind = kind_of(entry, owned, entries)
            if kind is None or kind == "agent":
                continue
            by_kind[kind] = by_kind.get(kind, 0) + 1
            if (
                entry.name
                and entry.name != self.names.get(entry.entity_id)
                and (not self._named_by_hauflo(entry, kind))
            ):
                renamed.append(entry.entity_id)
            if entry.disabled_by is er.RegistryEntryDisabler.USER:
                disabled.append(entry.entity_id)
        plan = self.plan or {}
        kept = [e for e in plan.get("kept", []) if isinstance(e, str)]
        return {
            "owned": sum(by_kind.values()),
            "by_kind": by_kind,
            "label": LABEL,
            "hand_edited": sorted(set(renamed) | set(disabled) | set(kept))[:MAX_LIST],
            "renamed": sorted(renamed)[:MAX_LIST],
            "disabled": sorted(disabled)[:MAX_LIST],
            "kept_by_plan": sorted(kept)[:MAX_LIST],
            "next_deploy": {k: v for k, v in plan.items() if k not in ("kept", "zones", "lang")} or None,
        }

    async def async_set_plan(self, raw: Any) -> dict[str, Any]:
        was = self.lang()
        self.plan = clean_plan(raw)
        if self.lang() != was and self.loaded:
            self.async_sync()
        self._publish_zones()
        self._dirty = False
        await self.store.async_save(self._data())
        async_dispatcher_send(self.hass, SIGNAL)
        return self.plan


_COUNTS = ("create", "update", "leftovers", "leftover_rooms", "kept_count")


def clean_plan(raw: Any) -> dict[str, Any]:
    """What Hauflo says the next deploy would do — numbers, a time, entity ids; anything else from the wire is dropped."""
    if not isinstance(raw, dict):
        raise ValueError("not an object")
    out: dict[str, Any] = {"at": dt_util.utcnow().isoformat()}
    for key in _COUNTS:
        v = raw.get(key)
        if isinstance(v, int) and (not isinstance(v, bool)) and (0 <= v <= 1000000):
            out[key] = v
    if isinstance(raw.get("dashboard"), bool):
        out["dashboard"] = raw["dashboard"]
    if isinstance(raw.get("project"), str):
        out["project"] = raw["project"][:120]
    if raw.get("lang") in LANGS:
        out["lang"] = raw["lang"]
    kept = raw.get("kept")
    out["kept"] = (
        sorted({k for k in kept if isinstance(k, str) and _ENTITY.fullmatch(k)})[:MAX_LIST]
        if isinstance(kept, list)
        else []
    )
    zones = raw.get("zones")
    if isinstance(zones, dict):
        ok = sorted(
            (
                (k, v)
                for k, v in zones.items()
                if isinstance(k, str) and isinstance(v, str) and (k != v) and _AREA.fullmatch(k) and _AREA.fullmatch(v)
            )
        )
        if ok:
            out["zones"] = dict(ok[: zones_max()])
    return out


class OwnershipView(HomeAssistantView):
    """Hauflo tells what the next deploy would change (after each plan) — shown in HA, changes nothing."""

    url = "/api/hauflo/ownership"
    name = "api:hauflo:ownership"
    requires_auth = True

    def __init__(self, of: Callable[[HomeAssistant], Ownership | None]) -> None:
        self._of = of

    async def get(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        own = self._of(request.app[KEY_HASS])
        if own is None:
            return self.json({})
        try:
            pending = own.labels_pending()
        except Exception as err:
            _LOGGER.warning("Hauflo: label count not known: %s", err)
            return self.json(own.facts())
        return self.json({**own.facts(), "labels_pending": pending, "labels_lost": own.labels_lost()})

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        own = self._of(request.app[KEY_HASS])
        if own is None:
            return self.json_message("not ready", 503)
        try:
            body = await request.json()
            return self.json(await own.async_set_plan(body))
        except ValueError:
            return self.json_message("bad request", 400)


class OwnershipSyncView(HomeAssistantView):
    """The run's end: Hauflo's labels put now (backend apply/agentLabels.ts), not ~20 s after the last registry change (the run's own writes keep moving that timer)."""

    url = "/api/hauflo/ownership/sync"
    name = "api:hauflo:ownership:sync"
    requires_auth = True

    def __init__(self, of: Callable[[HomeAssistant], Ownership | None]) -> None:
        self._of = of

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        own = self._of(request.app[KEY_HASS])
        if own is None:
            return self.json_message("not ready", 503)
        added, removed = own.async_sync()
        return self.json({"put": added, "removed": removed, "labels_pending": own.labels_pending()})
