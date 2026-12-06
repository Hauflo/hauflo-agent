"""The agent's own stores that stay in .storage after the entry is removed."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant

from .. import house, locks, order, panel, self_update, titles
from ..automations import common as automations_common
from ..guard import contained
from ..install import common as install_common
from ..link import knx_memory
from ..presence import common as presence_common
from ..scenes import common as scenes_common
from ..signals import canon as signals_canon
from ..storage import HaufloStore

_LOGGER = logging.getLogger(__name__)
STORE_KEYS = (
    house.STORE_KEY,
    locks.STORE_KEY,
    order.STORE_KEY,
    panel.STORE_KEY,
    presence_common.STORE_KEY,
    signals_canon.STORE_KEY,
    titles.STORE_KEY,
    scenes_common.STORE_KEY,
    install_common.STORE_KEY,
    self_update.STORE_KEY,
    automations_common.STORE_KEY,
    knx_memory.STORE_KEY,
)


async def async_remove_stores(hass: HomeAssistant) -> None:
    """Each store on its own: one that can't be removed leaves the rest removed."""
    for key in STORE_KEYS:
        with contained(_LOGGER, f"Hauflo: store {key} not removed"):
            await HaufloStore(hass, key).async_remove()
