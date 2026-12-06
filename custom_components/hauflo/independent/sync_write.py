"""The alarm sync's (sync.py) steps after its rules: what goes, the shared objects, the writes and HA's reloads."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .. import own_change, yamlfile
from ..alarm_form import (
    automations as alarm_form_automations,
    common as alarm_form_common,
    groups as alarm_form_groups,
    scripts as alarm_form_scripts,
)
from ..automations import common as automations_common
from ..const import ALARM_PREFIX, CHATTER_PREFIX
from ..guard import contained
from .common import ids
from .helpers import drop_ours
from .sync_pass import SyncPass

_LOGGER = logging.getLogger(__name__)
digest_of = automations_common.digest


def removals(p: SyncPass) -> None:
    """Hauflo's alarm automations of rules gone: removed with their helpers — one edited by hand stays."""
    wanted = {ids(r["id"])["automation"] for r in p.rules}
    p.by_aid = {rec.get("automation"): rec for rec in p.stored.values()}
    p.not_rules = {rec["back"] for rec in [*p.stored.values(), *p.native.values()] if rec.get("back")} | set(
        alarm_form_common.SHARED_IDS
    )
    for aid, cur in p.current.items():
        if not isinstance(aid, str) or not aid.startswith(ALARM_PREFIX) or aid in wanted or (aid in p.not_rules):
            continue
        rec = p.by_aid.get(aid)
        flat_rec = bool(rec and rec.get("form") == alarm_form_common.form())
        if rec is None or (
            alarm_form_automations.digest(*p.flat_objects(rec)) if flat_rec else digest_of(cur)
        ) != rec.get("digest"):
            p.out["warnings"].append({"code": "edited_left", "title": str(cur.get("alias") or aid)})
            continue
        p.writes[aid] = None
        p.out["removed"].append(str(cur.get("alias") or aid))
        p.drop += p.helpers_of(aid)
        if flat_rec:
            if rec.get("back") in p.current:
                p.writes[rec["back"]] = None
            if rec.get("run_script") in p.scripts:
                p.script_writes[rec["run_script"]] = None
            p.gone_groups.append(aid)


async def shared_objects(p: SyncPass) -> None:
    """The shared objects: there while a rule of the flat form is; one edited by hand stays as it is."""
    t = p.t
    p.need = need = any(rec.get("form") == alarm_form_common.form() for rec in p.native.values())
    need_button = any(rec.get("run_script") for rec in p.native.values() if rec.get("form") == alarm_form_common.form())
    if not p.flat:
        return
    wanted_shared: list[tuple[str, str, Any]] = [
        ("script", alarm_form_common.SCRIPT, alarm_form_scripts.push_script(t) if need else None),
        ("automation", alarm_form_common.ACCEPT_ID, alarm_form_automations.accept_automation(t) if need else None),
        (
            "automation",
            alarm_form_common.BUTTON_ID,
            alarm_form_automations.button_automation(t) if need_button else None,
        ),
    ]
    for kind, key, cfg in wanted_shared:
        cur = (p.scripts if kind == "script" else p.current).get(key)
        if cur is not None and alarm_form_automations.digest(cur) not in (
            p.shared_rec.get(key),
            alarm_form_automations.digest(cfg) if cfg else None,
        ):
            p.out["warnings"].append({"code": "shared_edited", "title": str(cur.get("alias") or key)})
            continue
        if cfg is None:
            if cur is not None:
                (p.script_writes if kind == "script" else p.writes)[key] = None
            continue
        p.shared_new[key] = alarm_form_automations.digest(cfg)
        if cur is not None and alarm_form_automations.digest(cur) == p.shared_new[key]:
            continue
        try:
            await (p.script_valid if kind == "script" else p.validate)(p.hass, key, cfg)
        except Exception as err:
            _LOGGER.warning("Hauflo: shared alarm object %s refused by HA: %s", key, err)
            p.out["warnings"].append({"code": "invalid", "title": key})
            p.shared_new.pop(key, None)
            continue
        (p.script_writes if kind == "script" else p.writes)[key] = cfg


def chatter_memories(p: SyncPass) -> None:
    """A chatter memory of before 0.31 whose automation is gone (deleted in HA by hand): nothing reads it any more."""
    if (memories := p.colls["input_text"]) is not None:
        p.drop += [
            o
            for o in memories.data
            if str(o).startswith(CHATTER_PREFIX)
            and ALARM_PREFIX + str(o).removeprefix(CHATTER_PREFIX) not in p.current
            and (o not in p.drop)
        ]


async def write_scripts(p: SyncPass) -> None:
    """The scripts first: an automation never calls a script HA hasn't loaded."""
    hass, out = (p.hass, p.out)
    if p.script_writes and (not p.dry_run):
        new_scripts = {k: v for k, v in {**p.scripts, **p.script_writes}.items() if v is not None}
        kept_scripts: list[str] = []
        try:
            await alarm_form_scripts.write_scripts(
                hass,
                new_scripts,
                p.sbefore,
                alarm_form_scripts.rebase_scripts(p.script_writes, p.scripts, kept_scripts),
            )
            await hass.services.async_call("script", "reload", {}, blocking=True)
        except Exception as err:
            _LOGGER.exception("Hauflo: alarm scripts not written: %s", err)
            p.script_failed = True
        if p.need and (not hass.services.has_service("script", alarm_form_common.SCRIPT)):
            _LOGGER.warning(
                "Hauflo: script.%s not loaded — scripts.yaml isn't the scripts HA loads", alarm_form_common.SCRIPT
            )
            p.script_failed = True
        for key in kept_scripts:
            out["warnings"].append({"code": "edited_left", "title": key})
    script = alarm_form_common.SCRIPT
    if p.dry_run and p.need and (script in p.scripts) and (not hass.services.has_service("script", script)):
        p.script_failed = True
    if not p.script_failed:
        return
    out["error"], out["error_code"] = (p.t["script_failed"], "script")
    for rule_id in p.flat_now:
        r = next(x for x in p.rules if x["id"] == rule_id)
        the = ids(rule_id)
        for key in ("added", "updated", "restored", "unchanged"):
            if r["title"] in out[key]:
                out[key].remove(r["title"])
        p.writes.pop(the["automation"], None)
        p.writes.pop(alarm_form_common.back_id(the["automation"]), None)
        p.drop = [o for o in p.drop if o not in (the["open"], the["chatter"])]
        if (rec := p.stored.get(rule_id)) is not None:
            p.native[rule_id] = rec
        else:
            p.native.pop(rule_id, None)
            p.to_engine(r, "script")
            p.drop.extend(p.made.get(rule_id, []))
            if rule_id in p.made_groups:
                p.gone_groups.append(p.made_groups[rule_id])
    for key in alarm_form_common.SHARED_IDS:
        p.writes.pop(key, None)
    p.shared_new = dict(p.shared_rec)


async def write_automations(p: SyncPass) -> bool:
    out = p.out
    if not p.writes or p.dry_run:
        return True
    kept = [p.writes[a["id"]] if isinstance(a, dict) and a.get("id") in p.writes else a for a in p.data]
    new = [a for a in kept if a is not None] + [c for a, c in p.writes.items() if c is not None and a not in p.current]
    theirs: list[str] = []
    same = lambda a, b: digest_of(a) == digest_of(b)
    try:
        await p.file.write_file(new, p.before, yamlfile.rebase(p.writes, p.current, same, theirs))
    except Exception as err:
        _LOGGER.exception("Hauflo: alarm automations not written: %s", err)
        out["error"], out["error_code"] = (p.t["write_failed"], "write")
        for rule in p.rules:
            if rule["id"] not in p.stored:
                p.to_engine(rule, "write")
                p.native.pop(rule["id"], None)
                for object_id in p.made.get(rule["id"], []):
                    await drop_ours(p.hass, p.colls, object_id)
                if rule["id"] in p.made_groups:
                    await alarm_form_groups.drop_group(p.hass, p.made_groups[rule["id"]])
        return False
    for aid in theirs:
        p.writes.pop(aid, None)
        if aid in p.not_rules or aid.endswith(alarm_form_common.BACK):
            continue
        if (r := p.rule_of.get(aid)) is None:
            gone = set(p.helpers_of(aid))
            p.drop = [o for o in p.drop if o not in gone]
            p.gone_groups = [g for g in p.gone_groups if g != aid]
            out["removed"] = [x for x in out["removed"] if x != str((p.current.get(aid) or {}).get("alias") or aid)]
            out["warnings"].append(
                {"code": "edited_left", "title": str((p.current.get(aid) or {}).get("alias") or aid)}
            )
            continue
        p.drop = [o for o in p.drop if o not in (ids(r["id"])["chatter"], ids(r["id"])["open"])]
        for key in ("added", "updated", "restored"):
            if r["title"] in out[key]:
                out[key].remove(r["title"])
        if (rec := p.stored.get(r["id"])) is not None:
            out["kept_edited"].append(r["title"])
            p.native[r["id"]] = rec
        else:
            p.native.pop(r["id"], None)
            p.to_engine(r, "write")
            p.drop.extend(p.made.get(r["id"], []))
            if r["id"] in p.made_groups:
                p.gone_groups.append(p.made_groups[r["id"]])
    return True


def none_loaded(hass: HomeAssistant, automation_ids: list[str]) -> bool:
    """Hauflo's automations are in automations.yaml and HA runs none (a state restored from before is no run)."""
    reg = er.async_get(hass)
    for aid in automation_ids:
        eid = reg.async_get_entity_id("automation", "automation", aid)
        state = hass.states.get(eid) if eid else None
        if state is not None and (not state.attributes.get("restored")):
            return False
    return bool(automation_ids)


async def apply(p: SyncPass) -> None:
    """After the file lock: HA reloads, the registry entries and helpers of what went go, the engine told which rules HA now runs."""
    hass, out = (p.hass, p.out)
    reg = er.async_get(hass)
    if p.writes:
        await hass.services.async_call("automation", "reload", {}, blocking=True)
        written = [a for a, cfg in p.writes.items() if cfg is not None and a in p.rule_of]
        if none_loaded(hass, written):
            out["error"], out["error_code"] = (p.t["automation_include"], "automation_include")
            for aid in written:
                r = p.rule_of[aid]
                for key in ("added", "updated", "restored"):
                    if r["title"] in out[key]:
                        out[key].remove(r["title"])
                p.native.pop(r["id"], None)
                p.to_engine(r, "automation_include")
        for aid, cfg in p.writes.items():
            if cfg is None and (eid := reg.async_get_entity_id("automation", "automation", aid)):
                with own_change.own_write(hass, "independent", ("entity_registry_updated", eid)):
                    reg.async_remove(eid)
    if p.script_writes and (not p.script_failed):
        for key, cfg in p.script_writes.items():
            if cfg is None and (eid := reg.async_get_entity_id("script", "script", key)):
                with own_change.own_write(hass, "independent", ("entity_registry_updated", eid)):
                    reg.async_remove(eid)
    for object_id in p.drop:
        await drop_ours(hass, p.colls, object_id)
    for object_id in p.gone_groups:
        await alarm_form_groups.drop_group(hass, object_id)
    if p.flat and p.shared_new != p.shared_rec:
        await p.shared_store.async_save(p.shared_new)
    if flat_recs := [rec for rec in p.native.values() if rec.get("form") == alarm_form_common.form()]:
        with contained(_LOGGER, "Hauflo: alarm category not set", level=logging.ERROR):
            alarm_form_groups.categorize(hass, p.t["category"], alarm_form_groups.category_members(hass, flat_recs))
    await p.engine.async_set_native(p.native)
