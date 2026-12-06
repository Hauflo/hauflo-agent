"""The client's own names of the dashboard's blocks: «Кондиционеры» → «Климат», «Свет» → «Освещение»."""

from __future__ import annotations

import re
import time
from typing import Any
import unicodedata

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant

from .house import refuse
from .storage import HaufloStore
from .text_guard import clean_text

STORE_KEY = "hauflo.titles"
MAX_LEN = 40
KINDS = (
    "climate",
    "floor_heating",
    "lights",
    "covers",
    "sockets",
    "scenes",
    "light_scenes",
    "cover_scenes",
    "mixed_scenes",
    "alarm_sensors",
    "house_lights",
    "house_covers",
    "heating",
    "ventilation",
    "water",
    "security",
    "devices",
)
_BLANK = re.compile("[͏ᅟᅠ឴឵⠀ㅤﾠ]+")


def clean(body: Any) -> dict[str, str] | None:
    """The names as kept: known kinds, one trimmed line up to 40 characters; empty = the integrator's."""
    if not isinstance(body, dict):
        return None
    out: dict[str, str] = {}
    for kind, raw in body.items():
        if not isinstance(raw, str) or not isinstance(kind, str):
            return None
        if kind not in KINDS:
            continue
        raw = _BLANK.sub("", "".join(ch for ch in raw if unicodedata.category(ch) != "Cf"))
        text = " ".join(clean_text(raw).split())[:MAX_LEN].strip()
        if any(unicodedata.category(ch)[0] in "LNPS" for ch in text):
            out[kind] = text
    return out


def _store(hass: HomeAssistant) -> HaufloStore:
    return HaufloStore(hass, STORE_KEY)


async def async_load(hass: HomeAssistant) -> dict[str, str]:
    data = await _store(hass).async_load() or {}
    return clean(data.get("titles") or {}) or {}


class TitlesView(HomeAssistantView):
    url = "/api/hauflo/titles"
    name = "api:hauflo:titles"
    requires_auth = True

    async def get(self, request):
        return self.json({"titles": await async_load(request.app[KEY_HASS]), "kinds": list(KINDS), "max": MAX_LEN})

    async def post(self, request):
        try:
            body = await request.json()
        except ValueError:
            return self.json_message("invalid JSON", 400)
        titles = clean(body.get("titles") if isinstance(body, dict) else None)
        if titles is None:
            return self.json_message("titles: a map of block kind → text expected", 400)
        if (no := (await refuse(request))) is not None:
            return no
        user = request["hass_user"]
        hass = request.app[KEY_HASS]
        await _store(hass).async_save({"titles": titles, "at": time.time(), "by": user.name if user else None})
        return self.json({"titles": titles})
