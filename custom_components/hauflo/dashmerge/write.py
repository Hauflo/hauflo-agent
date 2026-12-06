"""The one place a dashboard's config is written to HA, and the one mark of «this is what Hauflo left there»."""

from __future__ import annotations

from collections.abc import MutableMapping
import logging
from typing import Any

from homeassistant.components.lovelace.const import LOVELACE_DATA, ConfigNotFound
from homeassistant.core import HomeAssistant

from .. import order, own_change
from .plan import digest

_LOGGER = logging.getLogger(__name__)


async def write_dashboard(
    hass: HomeAssistant,
    key: str,
    cfg: Any,
    *,
    ours: bool,
    reason: str,
    written: MutableMapping[str, str] | None = None,
    dash: Any = None,
) -> Any:
    """Saves `cfg` as the dashboard `key` and returns what HA reads back."""
    dash = dash or hass.data[LOVELACE_DATA].dashboards.get(None if key in ("", "lovelace") else key)
    if dash is None or getattr(dash, "mode", "storage") != "storage":
        raise ValueError(f"no storage dashboard {key!r}")
    with own_change.own_write(hass, "dashboards", ("lovelace_updated", getattr(dash, "url_path", None) or key)):
        await dash.async_save(cfg)
    try:
        back = await dash.async_load(False)
    except ConfigNotFound:
        back = None
    _LOGGER.info("Hauflo: dashboard %s written (%s, %s)", key, reason, "ours" if ours else "not marked")
    if ours:
        if written is not None:
            written[key] = digest(back if back is not None else cfg)
        else:
            await order.record_written(hass, key)
    return back
