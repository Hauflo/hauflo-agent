"""The canon files the agent reads — tuning, tunnel, servers, rules, recipes, integrations, theme, room pictures, cards, stock-card table, intercom presets and their labels, alarm kinds, name readers, own changes — read once, in the executor, before anything on the event loop needs them."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from . import alarm_kinds, cards, own_change, room_pictures, stock, theme
from .canon import rules_canon
from .install.common import integrations
from .intercom.door_config import presets_cfg
from .intercom.setup import preset_labels
from .recipes import recipes_data
from .servers import servers_cfg
from .signals import words
from .tuning import tuning
from .tunnel import tunnel_cfg


def preload() -> None:
    """Read every canon file (blocking: run it in the executor)."""
    tuning()
    words.readers()
    alarm_kinds.kinds()
    tunnel_cfg()
    servers_cfg()
    rules_canon()
    recipes_data()
    integrations()
    presets_cfg()
    preset_labels()
    room_pictures.pictures_canon()
    cards.own_cards()
    stock.table()
    theme.aura()
    theme.extra()
    own_change.canon()
    theme.asset_tag()


async def async_preload(hass: HomeAssistant) -> None:
    await hass.async_add_executor_job(preload)
