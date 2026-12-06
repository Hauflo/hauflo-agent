"""What the Insights mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .detector import Detector


class InsightsHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        detectors: list[Detector]
        hass: HomeAssistant
        not_windows: set[str]
        owns: Any
