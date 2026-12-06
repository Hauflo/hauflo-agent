"""What the GuestAccess mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from asyncio.locks import Lock

    from homeassistant.core import HomeAssistant

    from ..dashmerge.access import Access
    from ..storage import HaufloStore
    from .common import Window


class GuestAccessHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _applied: Any

        def _area(self, eid: str) -> str | None: ...

        def _data(self) -> dict[str, Any]: ...

        async def _guest_menu(self, g: dict[str, Any]) -> None: ...

        _later: Any

        def _mark(self) -> None: ...

        def _note(self, entry: dict[str, Any]) -> None: ...

        _pending: set[str]

        def _prune(self) -> None: ...

        async def _remove_user(self, g: dict[str, Any]) -> None: ...

        def _safe(self, eid: Any) -> bool: ...

        def _status(self, g: dict[str, Any]) -> str: ...

        _sync_lock: Lock
        _unsubs: Any

        async def access(self) -> Access: ...

        async def async_load(self) -> None: ...

        async def available(self) -> list[dict[str, Any]]: ...

        bad: Window
        dashboards: Any
        grants: list[dict[str, Any]]
        hass: HomeAssistant
        lock: Lock
        log: list[dict[str, Any]]
        rates: Any
        refused: set[tuple[str, str]]
        store: HaufloStore

        async def sync(self, force: bool = ...) -> None: ...
