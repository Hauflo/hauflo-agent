"""The logbook's line for each action of the journal (journal/): the entity's own «включено» says what, this one says who — «Включено — Выключатель, Прихожая (1.1.23)»."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.logbook import LOGBOOK_ENTRY_ENTITY_ID, LOGBOOK_ENTRY_MESSAGE, LOGBOOK_ENTRY_NAME
from homeassistant.core import Event, HomeAssistant, callback

from . import site_lang
from .const import DOMAIN
from .journal import words
from .journal.common import EVENT
from .langs import SITE_LANGS
from .runtime import journal_of


@callback
def async_describe_events(
    hass: HomeAssistant, async_describe_event: Callable[[str, str, Callable[[Event], dict[str, Any]]], None]
) -> None:

    @callback
    def describe(event: Event) -> dict[str, Any]:
        d = event.data
        j = journal_of(hass)
        ru = site_lang.is_ru(hass)
        w = (j.words if j is not None else {}).get(SITE_LANGS[0] if ru else SITE_LANGS[1], {})
        out = {LOGBOOK_ENTRY_NAME: d.get("nm") or d.get("entity_id") or "", LOGBOOK_ENTRY_MESSAGE: words.line(w, d)}
        if d.get("entity_id"):
            out[LOGBOOK_ENTRY_ENTITY_ID] = d["entity_id"]
        return out

    async_describe_event(DOMAIN, EVENT, describe)
