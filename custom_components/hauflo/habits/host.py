"""What the Habits mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections import deque
    from datetime import datetime

    from homeassistant.core import HomeAssistant


class HabitsHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _auto_ctx: deque[str]
        _last: dict[str, tuple[float, str]]
        _mined: list[dict[str, Any]] | None
        _rest: dict[str, str]

        def _save_soon(self) -> None: ...

        _scene_ctx: deque[str]
        _since: float | None
        _sun: dict[tuple[int, str], datetime | None]
        _travel: dict[str, tuple[float, Any]]
        area: Any
        data: dict[str, Any]
        engines: Any
        hass: HomeAssistant

        def mine(self) -> list[dict[str, Any]]: ...

        def observed(self, day: int | None = ...) -> None: ...

        pickable: Any
