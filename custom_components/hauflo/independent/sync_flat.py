"""One alarm rule written in the flat form (alarm_form.py) by the sync (sync.py)."""

from __future__ import annotations

import logging
from typing import Any

from ..alarm_form import automations as alarm_form_automations, common as alarm_form_common, groups as alarm_form_groups
from ..const import DO_ACTION, OK_ACTION
from ..listtext import list_text
from ..notify.common import RUN_SERVICES
from .common import ICON, alarm_groups, alarm_hold, back_after, lit, outputs, say
from .helpers import ack_entity
from .sync_pass import SyncPass

_LOGGER = logging.getLogger(__name__)


async def flat_rule(
    p: SyncPass,
    r: dict[str, Any],
    targets: list[dict[str, Any]],
    the: dict[str, str],
    slug: str,
    cur: Any,
    rec: dict[str, Any] | None,
) -> bool:
    """One rule in the flat form (alarm_form.py): its helpers, automation(s) and button script."""
    hass, t = (p.hass, p.t)
    aid = the["automation"]
    back_key = alarm_form_common.back_id(aid)
    run_key = alarm_form_common.run_key(slug)
    was_flat = bool(rec and rec.get("form") == alarm_form_common.form())
    lost = bool(p.missing([the["helper"]])) or aid not in alarm_form_automations.our_entries(hass)
    if p.coll is not None:
        p.made[r["id"]] = p.missing([the["helper"]])
    try:
        if p.coll is not None:
            ack = await p.ensure(hass, p.coll, the["helper"], say(t, "helper", title=r["title"]), ICON)
            if aid not in alarm_form_automations.our_entries(hass):
                p.made_groups[r["id"]] = aid
            group = await alarm_form_groups.ensure_group(hass, aid, r, say(t, "group", title=r["title"]))
        else:
            ack, group = (ack_entity(hass, the["helper"]), alarm_form_groups.group_entity(hass, aid))
    except Exception:
        _LOGGER.exception("Hauflo: helpers for %s not made", r["id"])
        if cur is not None and rec:
            p.native[r["id"]] = rec
            p.out["warnings"].append({"code": "helper", "title": r["title"]})
        else:
            p.to_engine(r, "helper")
            p.drop.extend(p.made.pop(r["id"], []))
            if r["id"] in p.made_groups:
                await alarm_form_groups.drop_group(hass, p.made_groups.pop(r["id"]))
        return False
    act = r.get("action") if (r.get("action") or {}).get("service") in RUN_SERVICES else None
    button_text = button = None
    if act:
        button_text = say(
            t,
            "close" if act["service"] == "valve.close_valve" else "off",
            name=p.names.get(act["entity_id"]) or act["entity_id"],
        )[:60]
        button = lit(button_text)
    cfgs = alarm_form_automations.rule_configs(
        r,
        targets,
        t,
        ack,
        group,
        slug=slug,
        aid=aid,
        hold_groups=alarm_groups(r, list(r["sources"])),
        hold=alarm_hold(r),
        back_s=back_after(r),
        outputs_on=outputs(r, "on_start"),
        outputs_off=outputs(r, "on_end"),
        button=button,
        button_text=button_text,
        act=act,
        title=lit(r["title"]),
        names={e: p.engine.name_of(e) for e in r["sources"]},
        who=list_text(
            dict.fromkeys(
                p.engine.name_of(x["person"])
                if x.get("person") and hass.states.get(x["person"])
                else str(x.get("name") or x["service"])
                for x in targets
            )
        ),
    )
    digest = alarm_form_automations.digest(cfgs["automation"], cfgs["back"], cfgs["run"])
    if (
        was_flat
        and cur is not None
        and (alarm_form_automations.digest(cur, p.current.get(back_key), p.scripts.get(run_key)) == digest)
    ):
        state = "restored" if lost else "unchanged"
    else:
        try:
            await p.validate(hass, aid, cfgs["automation"])
            if cfgs["back"]:
                await p.validate(hass, back_key, cfgs["back"])
            if cfgs["run"]:
                await p.script_valid(hass, run_key, cfgs["run"])
        except Exception as err:
            _LOGGER.warning("Hauflo: alarm automation %s refused by HA: %s", aid, err)
            if cur is not None and rec:
                p.native[r["id"]] = rec
                p.out["warnings"].append({"code": "invalid", "title": r["title"]})
            else:
                p.to_engine(r, "invalid")
                p.drop.extend(p.made.pop(r["id"], []))
                if r["id"] in p.made_groups:
                    await alarm_form_groups.drop_group(hass, p.made_groups.pop(r["id"]))
            return False
        state = "updated" if cur is not None else "restored" if rec else "added"
        p.writes[aid] = cfgs["automation"]
        if cfgs["back"] is not None or back_key in p.current:
            p.writes[back_key] = cfgs["back"]
        if cfgs["run"] is not None or run_key in p.scripts:
            p.script_writes[run_key] = cfgs["run"]
    p.out[state].append(r["title"])
    p.native[r["id"]] = {
        "automation": aid,
        "helper": ack,
        "group": group,
        "back": back_key if cfgs["back"] else None,
        "run_script": run_key if cfgs["run"] else None,
        "digest": digest,
        "ack": OK_ACTION + slug.upper(),
        "run": DO_ACTION + slug.upper(),
        "lang": p.lang,
        "form": alarm_form_common.form(),
    }
    p.drop += [the["open"], the["chatter"]]
    return True
