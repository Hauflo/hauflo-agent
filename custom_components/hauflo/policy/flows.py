"""Config flow steps the cloud may answer."""

from __future__ import annotations

import ipaddress
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import UnknownFlow

from ..foreign import common as foreign_common, refusals as foreign_refusals
from ..guard import contained
from .areas import forbidden, label_ok, lan_host
from .const import (
    HK_FILTER_KEYS,
    KNX_SECURE_KEYS,
    PRIVATE_STATE,
    sax,
    sax_keys,
    sax_option_keys,
    tpl,
    tpl_classes,
    tpl_keys,
    tpl_menu,
    tpl_option_keys,
    tpl_tokens,
)
from .knx import owned_knx
from .own import hauflo_entity, own_entity, platform

_LOGGER = logging.getLogger(__name__)
STEP = "flow_step"
KEYS = "flow_keys"
VALUE = "flow_value"
FOREIGN = "foreign_entity"


def _homekit_refusal(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    memo: dict[str, list[str]] | None,
    flow_id: str,
    step: str | None,
    owned: set[str] | None = None,
    owned_entries: set[str] | None = None,
) -> str | None:
    if step == "user":
        return None if data.get("include_domains") == ["person"] and set(data) <= {"include_domains"} else VALUE
    if step == "pairing":
        return None if not data else KEYS
    if step == "init":
        domains = data.get("domains")
        if (
            data.get("mode") != "bridge"
            or data.get("include_exclude_mode") != "include"
            or (not isinstance(domains, list))
            or (not domains)
        ):
            return VALUE
        if not all(isinstance(d, str) for d in domains) or memo is None:
            return VALUE
        memo[flow_id] = list(domains)
        return None
    if step == "include":
        entities = data.get("entities")
        if (
            memo is None
            or flow_id not in memo
            or (not isinstance(entities, list))
            or (not all(isinstance(e, str) for e in entities))
        ):
            return VALUE
        picked = {e.split(".")[0] for e in entities}
        if any(d not in picked for d in memo.pop(flow_id)):
            return VALUE
        if not all(hauflo_entity(hass, e, owned, owned_entries) for e in entities):
            return FOREIGN
        return None if set(data) <= {"entities"} else KEYS
    if step in ("cameras", "climate", "bridged_device_triggers"):
        return KEYS if set(data) & HK_FILTER_KEYS else None
    return STEP


def flow_step(manager: Any, flow_id: str) -> str | None:
    with contained(_LOGGER, "Hauflo: flow %s unknown — no step", flow_id, expect=UnknownFlow):
        return str(manager.async_get(flow_id).get("step_id"))
    return None


def _template_entities(text: Any) -> list[str] | None:
    if not isinstance(text, str) or not text.strip() or len(text) > tpl()["max_state"]:
        return None
    return _template_reads(text)


def _template_reads(text: str) -> list[str] | None:
    pos, ents = (0, [])
    while pos < len(text):
        for rx, group in tpl_tokens():
            m = rx.match(text, pos)
            if m is not None and m.end() > pos:
                if group:
                    ents.append(m.group(group))
                pos = m.end()
                break
        else:
            return None
    return ents


def _template_refusal(text: Any) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return KEYS
    if len(text) > tpl()["max_state"]:
        return f"template_too_long: {len(text)} > {tpl()['max_state']}"
    return None if _template_reads(text) is not None else "template_grammar"


def _rule_read_refusal(
    hass: HomeAssistant | None, eid: str, owned: set[str] | None, owned_entries: set[str] | None
) -> str | None:
    if eid.split(".")[0] in PRIVATE_STATE:
        return f"template_reads_private: {eid}"
    if own_entity(hass, eid, owned_entries) and (platform(hass, eid) != "knx" or owned_knx(hass, eid, owned)):
        return None
    return f"template_reads_foreign: {eid}"


def _template_step_refusal(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    step: str | None,
    owned: set[str] | None,
    owned_entries: set[str] | None,
    options: bool,
) -> str | None:
    if step == "user" and (not options):
        if set(data) != {"next_step_id"}:
            return KEYS
        return None if str(data.get("next_step_id")) in tpl_menu() else VALUE
    keys = (tpl_option_keys() if options else tpl_keys()).get(str(step))
    if keys is None:
        return STEP
    if not set(data) <= keys or any(k not in data for k in tpl()["required"]):
        return KEYS
    if "device_class" in data and str(data["device_class"]) not in tpl_classes():
        return VALUE
    if "name" in data and (not (isinstance(data["name"], str) and 0 < len(data["name"]) <= tpl()["max_name"])):
        return "name_too_long" if isinstance(data["name"], str) and data["name"] else VALUE
    why = _template_refusal(data.get("state"))
    if why is not None:
        return why
    for eid in _template_reads(data["state"]) or []:
        why = _rule_read_refusal(hass, eid, owned, owned_entries)
        if why is not None:
            return why
    return None


def _switch_as_x_refusal(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    step: str | None,
    owned: set[str] | None,
    owned_entries: set[str] | None,
    options: bool,
) -> str | None:
    keys = (sax_option_keys() if options else sax_keys()).get(str(step))
    if keys is None:
        return STEP
    if not set(data) <= keys:
        return KEYS
    if "invert" in data and (not isinstance(data["invert"], bool)):
        return VALUE
    if options:
        return None
    if any(k not in data for k in sax()["required"]):
        return KEYS
    if str(data.get("target_domain")) not in sax()["target_domains"]:
        return VALUE
    eid = data.get("entity_id")
    if not isinstance(eid, str) or eid.split(".", 1)[0] not in sax()["source_domains"]:
        return VALUE
    return None if hauflo_entity(hass, eid, owned, owned_entries) else FOREIGN


def _group_refusal(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    step: str | None,
    owned: set[str] | None,
    owned_entries: set[str] | None,
) -> str | None:
    ents = data.get("entities")
    if not isinstance(ents, list):
        return VALUE
    rest = [e for e in ents if not hauflo_entity(hass, e, owned, owned_entries)]
    if not rest:
        return None
    ok = (
        step in foreign_common.MEMBER_DOMAINS
        and (not data.get("hide_members"))
        and all(isinstance(e, str) and e.split(".", 1)[0] == step and foreign_refusals.member_ok(hass, e) for e in rest)
    )
    return None if ok else FOREIGN


def _yandex_refusal(
    hass: HomeAssistant | None, data: dict[str, Any], owned: set[str] | None, owned_entries: set[str] | None
) -> str | None:
    if any(str(k).startswith(("skill", "cloud", "instance", "user_id", "token")) for k in data):
        return KEYS
    if not (data.get("filter_source", "label") == "label" and data.get("connection_type", "cloud") == "cloud"):
        return VALUE
    if "label" in data and (not label_ok(hass, data.get("label"), owned, owned_entries)):
        return "foreign_label"
    return None


def _knx_refusal(data: dict[str, Any], step: str | None) -> str | None:
    if step is not None and (step.startswith(("secure", "knxkeys")) or "postgres" in step):
        return "knx_secure" if "postgres" not in step else "knx_telegram_store"
    if any(str(k).startswith(KNX_SECURE_KEYS) for k in data):
        return "knx_secure"
    for k, v in data.items():
        if str(k) == "telegram_store_section":
            if (
                not isinstance(v, dict)
                or v.get("telegram_db_backend", "sqlite") != "sqlite"
                or any("postgres" in str(x) for x in v)
            ):
                return "knx_telegram_store"
        elif str(k).startswith("telegram_"):
            return "knx_telegram_store"
    if "rate_limit" in data and (
        not (
            isinstance(data["rate_limit"], int)
            and (not isinstance(data["rate_limit"], bool))
            and (1 <= data["rate_limit"] <= 60)
        )
    ):
        return VALUE
    if "state_updater" in data and (not isinstance(data["state_updater"], bool)):
        return VALUE
    if not all(lan_host(data.get(k)) for k in ("host", "local_ip", "gateway")):
        return "knx_not_lan"
    mcast = data.get("multicast_group")
    if mcast not in (None, ""):
        try:
            return None if ipaddress.ip_address(str(mcast)).is_multicast else VALUE
        except ValueError:
            return VALUE
    return None


def flow_refusal(
    hass: HomeAssistant,
    domain: str | None,
    data: dict[str, Any],
    memo: dict[str, list[str]] | None = None,
    flow_id: str = "",
    step: str | None = None,
    owned: set[str] | None = None,
    owned_entries: set[str] | None = None,
    options: bool = False,
) -> str | None:
    """Why a flow step may not set this (None means it may): never a lock, alarm or valve for a voice assistant or a group, and HomeKit only as a bridge of the integrator's choosing."""
    if forbidden(data):
        return "protected_domain"
    if domain == "homekit":
        return _homekit_refusal(hass, data, memo, flow_id, step, owned, owned_entries)
    if domain == "template":
        return _template_step_refusal(hass, data, step, owned, owned_entries, options)
    if domain == "switch_as_x":
        return _switch_as_x_refusal(hass, data, step, owned, owned_entries, options)
    if domain == "group" and ("entities" in data or data.get("hide_members")):
        return _group_refusal(hass, data, step, owned, owned_entries)
    if domain == "yandex_smart_home":
        return _yandex_refusal(hass, data, owned, owned_entries)
    if domain == "knx":
        return _knx_refusal(data, step)
    return None


def flow_input_ok(
    hass: HomeAssistant,
    domain: str | None,
    data: dict[str, Any],
    memo: dict[str, list[str]] | None = None,
    flow_id: str = "",
    step: str | None = None,
    owned: set[str] | None = None,
    owned_entries: set[str] | None = None,
    options: bool = False,
) -> bool:
    """What a flow step may set (flow_refusal says why not)."""
    return flow_refusal(hass, domain, data, memo, flow_id, step, owned, owned_entries, options) is None


def _homekit_step_ok(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    memo: dict[str, list[str]] | None,
    flow_id: str,
    step: str | None,
    owned: set[str] | None = None,
    owned_entries: set[str] | None = None,
) -> bool:
    return _homekit_refusal(hass, data, memo, flow_id, step, owned, owned_entries) is None


def _template_step_ok(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    step: str | None,
    owned: set[str] | None,
    owned_entries: set[str] | None,
    options: bool,
) -> bool:
    return _template_step_refusal(hass, data, step, owned, owned_entries, options) is None


def _switch_as_x_step_ok(
    hass: HomeAssistant | None,
    data: dict[str, Any],
    step: str | None,
    owned: set[str] | None,
    owned_entries: set[str] | None,
    options: bool,
) -> bool:
    return _switch_as_x_refusal(hass, data, step, owned, owned_entries, options) is None
