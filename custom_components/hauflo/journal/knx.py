"""Who on the KNX bus moved an entity: the telegrams heard lately, matched to the entity's own addresses by role."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from ..policy.knx import ga_key, knx_data, knx_store
from .common import t_cfg

CMD, STATE = ("cmd", "state")


def ui_roles(config: Any) -> tuple[set[str], set[str]]:
    """(command, status) addresses of one KNX UI entity's config ({"ga_switch": {"write", "state", "passive"}})."""
    cmd: set[str] = set()
    state: set[str] = set()

    def walk(v: Any) -> None:
        if isinstance(v, dict):
            for key, bucket in (("write", cmd), ("state", state)):
                if (ga := ga_key(v.get(key))) is not None:
                    bucket.add(ga)
            passive: Any = v.get("passive")
            for ga in passive if isinstance(passive, list) else ():
                if (k := ga_key(ga)) is not None:
                    cmd.add(k)
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(config)
    return (cmd, state - cmd)


def yaml_roles(config: Any) -> tuple[set[str], set[str]]:
    """(command, status) addresses of HA's KNX YAML: a `*state_address` (and the reports of tuning `report_keys`, a climate's room temperature) is a status; any other `*address` — a list's passive tail too — a command."""
    cmd: set[str] = set()
    state: set[str] = set()
    reports = set(t_cfg()["report_keys"])

    def walk(v: Any) -> None:
        if isinstance(v, dict):
            for key, x in v.items():
                if isinstance(key, str) and key.endswith("address"):
                    bucket = state if "state_address" in key or key in reports else cmd
                    for ga in x if isinstance(x, list) else [x]:
                        if (k := ga_key(ga)) is not None:
                            bucket.add(k)
                else:
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(config)
    return (cmd, state)


def entity_roles(hass: HomeAssistant) -> dict[str, tuple[set[str], set[str]]]:
    """The map entity_id → (command, status) addresses of every running KNX entity: its addresses from KNX's own map, each by the entity's UI config, else by the YAML's role of that address (unknown → a status: never a false press)."""
    knx = knx_data(hass)
    if knx is None:
        return {}
    reg = er.async_get(hass)
    ui = {
        uid: ui_roles(conf.get("knx"))
        for confs in (knx_store(hass) or {}).values()
        for uid, conf in confs.items()
        if isinstance(conf, dict)
    }
    y_cmd, _y_state = yaml_roles(getattr(knx, "config_yaml", None))
    out: dict[str, tuple[set[str], set[str]]] = {}
    for ga, ids in (getattr(knx, "group_address_entities", None) or {}).items():
        if (key := ga_key(str(ga))) is None:
            continue
        for ident in ids or ():
            uid = str(getattr(ident, "unique_id", ""))
            eid = reg.async_get_entity_id(str(getattr(ident, "platform", "")), "knx", uid)
            if eid is None:
                continue
            cmd, state = out.setdefault(eid, (set(), set()))
            own = ui.get(uid)
            is_cmd = key in own[0] if own is not None else key in y_cmd
            (cmd if is_cmd else state).add(key)
    return out


class KnxIndex:
    """The latest write heard per group address, and each KNX entity's addresses by role."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._heard: dict[str, tuple[float, str, str | None]] = {}
        self._roles: dict[str, tuple[set[str], set[str]]] = {}
        self._built = -1.0

    @callback
    def note(self, telegram: dict[str, Any]) -> None:
        """A telegram as HA's KNX integration hands it on (SIGNAL_KNX_TELEGRAM): only a write FROM the bus counts — a read, a response (HA's own sync after a restart) or HA's own write is no one's press."""
        if not str(telegram.get("direction", "")).lower().startswith("incoming"):
            return
        if "write" not in str(telegram.get("telegramtype", "")).lower():
            return
        dest, src = (ga_key(telegram.get("destination")), telegram.get("source"))
        if dest is None or not isinstance(src, str):
            return
        name = telegram.get("source_name")
        self._heard.pop(dest, None)
        self._heard[dest] = (time.monotonic(), src, name if isinstance(name, str) and name else None)
        while len(self._heard) > int(t_cfg()["heard_max"]):
            self._heard.pop(next(iter(self._heard)))

    def roles(self) -> dict[str, tuple[set[str], set[str]]]:
        """The map entity_id → (command, status) addresses, rebuilt now and then (a KNX reload makes new devices)."""
        now = time.monotonic()
        if self._built < 0 or now - self._built > t_cfg()["roles_every_s"]:
            self._built = now
            self._roles = entity_roles(self.hass)
        return self._roles

    def is_knx(self, entity_id: str) -> bool:
        return entity_id in self.roles()

    def evidence(self, entity_id: str, at: float) -> tuple[str, str, str | None] | None:
        """(role, individual address, its name) of the write that moved the entity around `at` (monotonic): a command address first; None — nothing heard on its addresses then."""
        cmd, state = self.roles().get(entity_id, (set(), set()))
        window = t_cfg()["knx_window_s"]
        for role, addresses in ((CMD, cmd), (STATE, state)):
            best: tuple[float, str, str | None] | None = None
            for ga in addresses:
                got = self._heard.get(ga)
                if got and abs(got[0] - at) <= window and (best is None or got[0] > best[0]):
                    best = got
            if best is not None:
                return (role, best[1], best[2])
        return None
