"""Writes and removes the alarm automations to match the rules."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.components.script.config import async_validate_config_item as script_valid
from homeassistant.core import HomeAssistant

from ..alarm_form import (
    automations as alarm_form_automations,
    common as alarm_form_common,
    scripts as alarm_form_scripts,
)
from ..automations import common as automations_common, engine as automations_engine
from ..const import ALARM_PREFIX
from ..langs import lang_code
from ..listtext import list_text
from ..notify.engine import NotifyEngine
from ..storage import HaufloStore
from .build import automation_for
from .common import ICON, OPEN_ICON, PREFIX, ids, say, texts
from .helpers import ack_entity, collection, empty, ensure_helper, helpers
from .sync_flat import flat_rule
from .sync_pass import SyncPass
from .sync_write import apply, chatter_memories, none_loaded, removals, shared_objects, write_automations, write_scripts

__all__ = ["async_sync", "none_loaded"]
_LOGGER = logging.getLogger(__name__)


async def async_sync(
    hass: HomeAssistant,
    engine: NotifyEngine,
    *,
    dry_run: bool = False,
    config: dict[str, Any] | None = None,
    migrate: bool = False,
) -> dict[str, Any]:
    """The engine's rules as automations + helpers in HA (one write of automations.yaml, then one reload); the engine is told which rules HA now runs (``async_set_native`` — open alarms move over)."""
    english = engine.english(config)
    lang = lang_code(not english)
    out = empty()
    rules = [r for r in (config or engine.config).get("rules") or [] if r.get("enabled") and r.get("sources")]
    out["rules"] = len(rules)
    stored: dict[str, dict[str, Any]] = dict(engine.native)

    def to_engine(rule: dict[str, Any], reason: str) -> None:
        out["engine"].append({"id": rule["id"], "title": rule["title"], "reason": reason})

    for r in [r for r in rules if r.get("policy")]:
        to_engine(r, "policy")
    rules = [r for r in rules if not r.get("policy")]
    t = await texts(hass, english)
    if "automation" not in hass.config.components:
        for r in rules:
            to_engine(r, "no_automation")
        if rules:
            out["error"], out["error_code"] = (t["no_automation"], "no_automation")
        if not dry_run and stored:
            await engine.async_set_native({})
        return out
    locked = bool(engine.locked is not None and engine.locked())
    coll = None if dry_run else await helpers(hass)
    seen = coll if coll is not None else await collection(hass) if dry_run else None
    if not dry_run and coll is None:
        for r in rules:
            if r["id"] not in stored:
                to_engine(r, "helper")
        return out
    colls = {
        "input_boolean": coll,
        "input_text": None
        if dry_run or "input_text" not in hass.config.components
        else await collection(hass, "input_text"),
    }
    names = {r["action"]["entity_id"]: engine.name_of(r["action"]["entity_id"]) for r in rules if r.get("action")}
    file = automations_engine.Automations(hass, lambda _eid: False)
    digest_of = automations_common.digest
    flat = "script" in hass.config.components
    scripts: dict[str, Any] = {}
    sbefore: str | None = None
    if flat:
        try:
            scripts, sbefore = await alarm_form_scripts.read_scripts(hass)
        except alarm_form_common.NotPlainScripts:
            flat = False
            out["warnings"].append({"code": "scripts_not_plain", "title": alarm_form_common.SCRIPTS})
    shared_store = HaufloStore(hass, alarm_form_common.SHARED_STORE)
    async with automations_common.FILE_LOCK:
        shared_rec: dict[str, str] = dict(await shared_store.async_load() or {})
        try:
            data, before = await file.read_file()
        except automations_common.NotPlain:
            out["error"], out["error_code"] = (
                automations_common.NotPlain.EN if english else automations_common.NotPlain.RU,
                "not_plain",
            )
            for r in rules:
                if r["id"] not in stored:
                    to_engine(r, "not_plain")
            return out
        current = {a.get("id"): a for a in data if isinstance(a, dict)}
        in_file = [a for a in (ids(r["id"])["automation"] for r in rules) if a in current]
        if hass.is_running and none_loaded(hass, in_file):
            return await _include_missing(engine, rules, stored, t, out, to_engine, dry_run)
        p = SyncPass(
            hass=hass,
            engine=engine,
            t=t,
            lang=lang,
            dry_run=dry_run,
            out=out,
            rules=rules,
            stored=stored,
            to_engine=to_engine,
            coll=coll,
            colls=colls,
            names=names,
            flat=flat,
            scripts=scripts,
            sbefore=sbefore,
            file=file,
            data=data,
            before=before,
            current=current,
            shared_store=shared_store,
            shared_rec=shared_rec,
            ensure=ensure_helper,
            present=None if seen is None else set(seen.data),
            validate=async_validate_config_item,
            script_valid=script_valid,
        )
        for r in rules:
            the = ids(r["id"])
            aid = the["automation"]
            slug = aid.removeprefix(ALARM_PREFIX)
            cur, rec = (current.get(aid), stored.get(r["id"]))
            if cur is None and locked:
                to_engine(r, "locked")
                continue
            p.rule_of[aid] = r
            targets = engine.targets(r, config)
            was_flat = bool(rec and rec.get("form") == alarm_form_common.form())
            old_form = cur is not None and (not was_flat)
            if was_flat and (not flat):
                out["kept_edited"].append(r["title"])
                p.native[r["id"]] = dict(rec or {})
                continue
            if was_flat:
                if cur is not None and alarm_form_automations.digest(*p.flat_objects(rec)) != (rec or {}).get("digest"):
                    out["kept_edited"].append(r["title"])
                    p.native[r["id"]] = dict(rec or {})
                    continue
            elif (
                cur is not None
                and (not (rec and digest_of(cur) == rec.get("digest")))
                and (
                    digest_of(cur)
                    != digest_of(
                        automation_for(
                            r, targets, t, ack_entity(hass, the["helper"]), ack_entity(hass, the["open"]), names=names
                        )
                    )
                )
            ):
                out["kept_edited"].append(r["title"])
                p.native[r["id"]] = (
                    dict(rec)
                    if rec
                    else {
                        "automation": aid,
                        "helper": ack_entity(hass, the["helper"]),
                        "digest": "",
                        "ack": the["ack"],
                        "run": the["run"],
                        "lang": lang,
                    }
                )
                continue
            if old_form and flat and (not migrate):
                out["migrate"].append(r["title"])
            if flat and (not old_form or migrate):
                if await flat_rule(p, r, targets, the, slug, cur, rec):
                    p.flat_now.append(r["id"])
                continue
            lost = p.missing([the["helper"], the["open"]])
            if coll is not None:
                p.made[r["id"]] = lost
            try:
                if coll is not None:
                    ack = await ensure_helper(hass, coll, the["helper"], say(t, "helper", title=r["title"]), ICON)
                    opn = await ensure_helper(
                        hass, coll, the["open"], say(t, "open_helper", title=r["title"]), OPEN_ICON
                    )
                else:
                    ack, opn = (ack_entity(hass, the["helper"]), ack_entity(hass, the["open"]))
            except Exception:
                _LOGGER.exception("Hauflo: helpers for %s not made", r["id"])
                if cur is not None and rec:
                    p.native[r["id"]] = rec
                    out["warnings"].append({"code": "helper", "title": r["title"]})
                else:
                    to_engine(r, "helper")
                    p.drop.extend(p.made.pop(r["id"], []))
                continue
            cfg = automation_for(r, targets, t, ack, opn, names=names)
            digest = digest_of(cfg)
            if cur is not None and digest_of(cur) == digest:
                state = "restored" if lost else "unchanged"
            else:
                try:
                    await async_validate_config_item(hass, aid, cfg)
                except Exception as err:
                    _LOGGER.warning("Hauflo: alarm automation %s refused by HA: %s", aid, err)
                    if cur is not None and rec:
                        p.native[r["id"]] = rec
                        out["warnings"].append({"code": "invalid", "title": r["title"]})
                    else:
                        to_engine(r, "invalid")
                        p.drop.extend(p.made.pop(r["id"], []))
                    continue
                state = "updated" if cur is not None else "restored" if rec else "added"
                p.writes[aid] = cfg
            out[state].append(r["title"])
            p.native[r["id"]] = {
                "automation": aid,
                "helper": ack,
                "open": opn,
                "digest": digest,
                "ack": the["ack"],
                "run": the["run"],
                "lang": lang,
            }
            p.drop.append(the["chatter"])
        removals(p)
        await shared_objects(p)
        chatter_memories(p)
        await write_scripts(p)
        if not await write_automations(p):
            return out
    if not dry_run:
        await apply(p)
    if old := [
        str(a.get("alias") or a.get("id"))
        for a in data
        if isinstance(a, dict) and str(a.get("id") or "").startswith(PREFIX)
    ]:
        out["warnings"].append({"code": "double", "title": list_text(old)})
    return out


async def _include_missing(
    engine: NotifyEngine,
    rules: list[dict[str, Any]],
    stored: dict[str, Any],
    t: dict[str, str],
    out: dict[str, Any],
    to_engine: Any,
    dry_run: bool,
) -> dict[str, Any]:
    out["error"], out["error_code"] = (t["automation_include"], "automation_include")
    for r in rules:
        to_engine(r, "automation_include")
    if not dry_run and stored:
        await engine.async_set_native({})
    return out
