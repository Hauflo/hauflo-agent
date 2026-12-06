"""The alarm rules and their open alarms after an entity_id renamed in HA (renames/hub.py): every id a rule keeps — its sensors, the integrator's picks, the levels of each sensor, the siren, the button's device, the people — carried to the new id and the rules kept again; an open alarm moves to the new id quietly (no second push, «Принято», its count and the time it began kept), as after a restart."""

from __future__ import annotations

import copy
from typing import Any

from ..renames.chain import rename, rename_keys, rename_list
from .host import NotifyEngineHost
from .rules import clean_rules

NATIVE_IDS = ("helper", "open", "group")
KEEP = ("since", "acked_by", "acked_at", "count", "group", "own", "last", "pushed")


def rule_ids(config: dict[str, Any]) -> set[str]:
    """Every entity_id the rules keep."""
    out: set[str] = set()
    for g in config.get("groups") or []:
        if isinstance(g, dict):
            out.update(p for p in g.get("people") or [] if isinstance(p, str))
    out.update(k for k in config.get("audience") or {} if "." in k)
    out.update(k for k in config.get("rings") or {} if "." in k)
    for r in config.get("rules") or []:
        if not isinstance(r, dict):
            continue
        out.update(x for x in (*(r.get("sources") or []), *(r.get("picked") or [])) if isinstance(x, str))
        out.update(k for k in r.get("thresholds") or {} if isinstance(k, str))
        out.update(o["entity_id"] for o in r.get("outputs") or [] if isinstance(o, dict) and o.get("entity_id"))
        if isinstance(r.get("action"), dict) and r["action"].get("entity_id"):
            out.add(r["action"]["entity_id"])
        out.update(p for p in (r.get("recipients") or {}).get("people") or [] if isinstance(p, str))
    return out


def rename_config(config: Any, mapping: dict[str, str]) -> dict[str, Any] | None:
    """The rules with every kept entity_id through the map; None when none of them was renamed."""
    if not isinstance(config, dict) or not mapping or (not rule_ids(config) & set(mapping)):
        return None
    out = copy.deepcopy(config)
    for g in out.get("groups") or []:
        if isinstance(g, dict):
            g["people"] = rename_list(g.get("people"), mapping)
    for key in ("audience", "rings"):
        if key in out:
            out[key] = rename_keys(out[key], mapping)
    for r in out.get("rules") or []:
        if not isinstance(r, dict):
            continue
        for key in ("sources", "picked"):
            if key in r:
                r[key] = rename_list(r[key], mapping)
        for key in ("thresholds", "policy", "holds"):
            if key in r:
                r[key] = rename_keys(r[key], mapping)
        for o in r.get("outputs") or []:
            if isinstance(o, dict):
                o["entity_id"] = rename(o.get("entity_id"), mapping)
        if isinstance(r.get("action"), dict):
            r["action"]["entity_id"] = rename(r["action"].get("entity_id"), mapping)
        if isinstance(r.get("recipients"), dict) and "people" in r["recipients"]:
            r["recipients"]["people"] = rename_list(r["recipients"]["people"], mapping)
    return out


def _key(key: str, mapping: dict[str, str]) -> str:
    rule_id, _, eid = key.partition("|")
    return f"{rule_id}|{rename(eid, mapping)}"


class NotifyRenameMixin(NotifyEngineHost):
    """Renamed entities carried into the engine's rules and its open alarms."""

    def kept_ids(self) -> set[str]:
        """The ids the rules keep and the helpers of the rules HA runs itself (what the rename hub watches)."""
        out = rule_ids(self.config)
        for rec in self.native.values():
            out.update(str(rec[k]) for k in NATIVE_IDS if rec.get(k))
        return out

    async def async_renamed(self, mapping: dict[str, str]) -> bool:
        """Carry a map old → new into the rules; False — none of them kept a renamed id."""
        stored = await self.store.async_load()
        base = stored if isinstance(stored, dict) and isinstance(stored.get("rules"), list) else self.config
        renamed = rename_config(base, mapping) or rename_config(self.config, mapping)
        native_hit = False
        for rec in self.native.values():
            for k in NATIVE_IDS:
                if rec.get(k) and rename(rec[k], mapping) != rec[k]:
                    rec[k], native_hit = (rename(rec[k], mapping), True)
        if native_hit:
            await self.native_store.async_save(self.native)
            self._watch_helpers()
        if renamed is None:
            return native_hit
        self.config = clean_rules(renamed, self.hass, self.owns)
        if stored is not None:
            await self.store.async_save(self.config)
        self._move_incidents(mapping)
        self._apply()
        self._changed()
        return True

    def _move_incidents(self, mapping: dict[str, str]) -> None:
        self._restored = {_key(k, mapping): v for k, v in self._restored.items()}
        for key in [k for k in self.active if _key(k, mapping) != k]:
            inc = self.active[key]
            self._restored[_key(key, mapping)] = {f: inc.get(f) for f in KEEP}
            self._end_quietly(key)
        for key in [k for k in self._nodata_timers if _key(k, mapping) != k]:
            self._nodata_timers.pop(key)()
        self.unacked_rtn = {_key(k, mapping): v for k, v in self.unacked_rtn.items()}
        self.house_acks = rename_keys(self.house_acks, mapping)
        self._seen_ok = {rename(e, mapping) for e in self._seen_ok}
        self._missed_src = {r: rename_list(v, mapping) for r, v in self._missed_src.items()}
        self._sounding = {r: {rename(e, mapping) for e in v} for r, v in self._sounding.items()}
