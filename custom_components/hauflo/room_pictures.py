"""Pictures for rooms by name: a boiler room, a water node or a switchboard get one of three pictures of ours until the room has a photo."""

from __future__ import annotations

import functools
import json
from pathlib import Path
import re
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
import voluptuous as vol

from . import own_change, site_lang
from .house import may_edit
from .langs import RU, lang_code
from .policy.lovelace import image_ok

FILE = Path(__file__).with_name("room_pictures.json")


@functools.cache
def pictures_canon() -> dict[str, Any]:
    """The room pictures, room_pictures.json, read on first use — off the event loop: async_setup_entry and the config flow preload it in the executor."""
    return json.loads(FILE.read_text(encoding="utf-8"))


base = functools.cache(lambda: pictures_canon()["base"])
types = functools.cache(lambda: pictures_canon()["types"])
_res = functools.cache(lambda: [(t, [re.compile(p, re.IGNORECASE) for p in t["match"]]) for t in types()])
fallback = functools.cache(lambda: next(t for t in types() if t["id"] == pictures_canon()["fallback"]))
zones = functools.cache(lambda: pictures_canon()["zones"]["types"])
_zone_res = functools.cache(lambda: [(t, [re.compile(p, re.IGNORECASE) for p in t["match"]]) for t in zones()])
zone_fallback = functools.cache(lambda: next(t for t in zones() if t["id"] == pictures_canon()["zones"]["fallback"]))
OPTIONS = "hauflo/room_picture_options"
SET = "hauflo/area_picture"


def kind_of(name: Any) -> dict[str, Any] | None:
    """The room type a room's name says (first of the canon that matches), else None."""
    if not isinstance(name, str):
        return None
    return next((t for t, res in _res() if any(r.search(name) for r in res)), None)


def zone_kind_of(name: Any) -> dict[str, Any]:
    """A zone's / floor's type by its name (canon `zones`, first that matches), else the canon's fallback (a floor)."""
    text = name if isinstance(name, str) else ""
    return next((t for t, res in _zone_res() if any(r.search(text) for r in res)), zone_fallback())


def urls_of(kind: dict[str, Any]) -> list[str]:
    return [base() + f for f in kind["files"]]


def default_picture(name: Any) -> str | None:
    """The picture a room without a photo shows by itself: the first of its type's (always the same one) — utility types only (`auto`); a living room shows none until chosen."""
    kind = kind_of(name)
    return urls_of(kind)[0] if kind and kind.get("auto") else None


def labels(kind: dict[str, Any], lang: str, group: bool = False) -> list[dict[str, str]]:
    """«Вариант n» of the kind's pictures; `group` — «<type> · Вариант n» (an option among every type's)."""
    ru = lang == RU
    text = pictures_canon()["variant_labels"][lang_code(ru)]
    head = f"{kind['label'][lang_code(ru)]} · " if group else ""
    return [{"url": u, "label": head + text.replace("{n}", str(i + 1))} for i, u in enumerate(urls_of(kind))]


def choices(own: dict[str, Any], lang: str, every: bool = False) -> list[dict[str, str]]:
    """The own type's three first; `every` — then every room type of the canon (a set already offered is not repeated)."""
    out = labels(own, lang)
    if every:
        seen = {o["url"] for o in out}
        for kind in types():
            more = [o for o in labels(kind, lang, group=True) if o["url"] not in seen]
            seen.update(o["url"] for o in more)
            out += more
    return out


def options_for(hass: HomeAssistant, area_id: Any, every: bool = False) -> list[dict[str, str]] | None:
    """The room's choices; None — no such room."""
    area = ar.async_get(hass).async_get_area(area_id) if isinstance(area_id, str) else None
    if area is None:
        return None
    return choices(kind_of(area.name) or fallback(), site_lang.lang_of(hass), every)


@websocket_api.websocket_command(
    {
        vol.Required("type"): OPTIONS,
        vol.Exclusive("area_id", "of"): str,
        vol.Exclusive("name", "of"): str,
        vol.Optional("zone", default=False): bool,
        vol.Optional("all", default=False): bool,
    }
)
@websocket_api.async_response
async def _options(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    lang = site_lang.lang_of(hass)
    if "name" in msg:
        own = zone_kind_of(msg["name"]) if msg["zone"] else kind_of(msg["name"]) or fallback()
        connection.send_result(msg["id"], choices(own, lang, msg["all"]))
        return
    if "area_id" not in msg:
        connection.send_error(msg["id"], "invalid_format", "area_id or name expected")
        return
    found = options_for(hass, msg["area_id"], msg["all"])
    if found is None:
        connection.send_error(msg["id"], "not_found", "no such room")
        return
    connection.send_result(msg["id"], found)


@websocket_api.websocket_command(
    {vol.Required("type"): SET, vol.Required("area_id"): str, vol.Required("picture"): vol.Any(str, None)}
)
@websocket_api.async_response
async def _set(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    if not await may_edit(hass, connection.user):
        connection.send_error(
            msg["id"], "not_allowed", "a restricted (child) profile can't change the house's settings"
        )
        return
    picture = msg["picture"]
    if picture is not None and (not image_ok(picture)):
        connection.send_error(msg["id"], "invalid_format", "an image address of this home expected")
        return
    areas = ar.async_get(hass)
    if areas.async_get_area(msg["area_id"]) is None:
        connection.send_error(msg["id"], "not_found", "no such room")
        return
    with own_change.own_write(hass, "room_pictures", ("area_registry_updated", msg["area_id"])):
        areas.async_update(msg["area_id"], picture=picture)
    connection.send_result(msg["id"], {"picture": picture})


def register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, _options)
    websocket_api.async_register_command(hass, _set)
