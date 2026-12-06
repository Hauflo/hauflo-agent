"""HA's default themes Hauflo set, and what they were before: removing the integration puts back only its own pick."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import ha_ws, theme
from .storage import HaufloStore, store_lock

STORE_KEY = "hauflo.theme_defaults"
FIELDS = {"name": "frontend_default_theme", "name_dark": "frontend_default_dark_theme"}
HA_OWN = "default"
NO_THEME = "none"
ANSWER = {"name": "default_theme", "name_dark": "default_dark_theme"}


async def _themes(hass: HomeAssistant) -> tuple[dict[str, Any], dict[str, Any]]:
    got = await ha_ws.async_read(hass, "frontend/get_themes")
    if isinstance(got, dict):
        return (dict(got.get("themes") or {}), {field: got.get(key) for field, key in ANSWER.items()})
    return (dict(hass.data.get("frontend_themes") or {}), {field: hass.data.get(key) for field, key in FIELDS.items()})


async def async_note(hass: HomeAssistant, service_data: Any) -> None:
    """Before Hauflo's frontend.set_theme goes to HA: what it sets and what each default is now."""
    if not isinstance(service_data, dict):
        return
    async with store_lock(hass, STORE_KEY):
        store = HaufloStore(hass, STORE_KEY)
        data = dict(await store.async_load() or {})
        defaults = (await _themes(hass))[1]
        for field in FIELDS:
            new = service_data.get(field)
            if not isinstance(new, str):
                continue
            had = data.get(field) or {}
            now = defaults[field]
            was = had.get("was") if had and now == had.get("set") else now
            data[field] = {"set": new, "was": was}
        await store.async_save(data)


async def async_restore(hass: HomeAssistant) -> dict[str, str]:
    """The integration removed: each default still Hauflo's goes back."""
    store = HaufloStore(hass, STORE_KEY)
    data = await store.async_load() or {}
    themes, defaults = await _themes(hass)
    back: dict[str, str] = {}
    for field in FIELDS:
        rec = data.get(field)
        if not isinstance(rec, dict) or rec.get("set") is None or defaults[field] != rec["set"]:
            continue
        was = rec.get("was")
        mine = isinstance(was, str) and (was == HA_OWN or (was in themes and was not in theme.names()))
        back[field] = was if mine and isinstance(was, str) else NO_THEME
    if back and hass.services.has_service("frontend", "set_theme"):
        await hass.services.async_call("frontend", "set_theme", back, blocking=True)
    await store.async_remove()
    return back
