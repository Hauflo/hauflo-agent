"""What the Presence mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections import deque
    import datetime as dt
    from random import Random

    from homeassistant.core import HomeAssistant, State

    from ..storage import HaufloStore


class PresenceHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        tonight: dict[str, Any] | None
        _boot: float | None

        def _cancel(self) -> None: ...

        _claims: Any
        _ctx: deque[str]

        def _expired(self) -> bool: ...

        def _log(self, item: dict[str, Any]) -> None: ...

        _n: int
        _outs: Any

        def _person_since(self, st: State) -> bool: ...

        def _pickable(self, eid: str) -> bool: ...

        async def _send(self, ev: dict[str, Any], name: str) -> bool: ...

        _sent: dict[str, float]

        def _sun(self, day: dt.date) -> tuple[dt.datetime, dt.datetime] | None: ...

        async def _switch_off(self, why: str) -> None: ...

        _t0: float | None

        def _unlit(self, eid: str) -> None: ...

        _waits: Any

        def async_stop(self) -> None: ...

        def candidates(self, every: bool = ...) -> dict[str, dict[str, Any]]: ...

        data: dict[str, Any]
        hass: HomeAssistant
        pending: Any
        rng: Random

        def rooms(self, eids: list[str]) -> dict[str, tuple[str, str]]: ...

        store: HaufloStore
