from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr


def field(hass: HomeAssistant, device: Any, name: str) -> Any:
    """``name`` of the device, of its nearest full parent for a child; None — no such field or no full device."""
    seen: set[str] = set()
    while device is not None and (not isinstance(device, dr.DeviceEntry)):
        parent = getattr(device, "parent_device_id", None)
        if not parent or parent in seen:
            return None
        seen.add(parent)
        device = dr.async_get(hass).async_get(parent)
    return getattr(device, name, None) if device is not None else None
