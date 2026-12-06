"""What the Season mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..storage import HaufloStore


class SeasonHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        at: float | None
        last_resend: float | None
        _facts: Any

        def _lang(self) -> str: ...

        def _rule(self) -> tuple[Any, dict[str, Any] | None]: ...

        async def _save(self) -> None: ...

        async def apply(self, mode: str, user: str | None) -> dict[str, Any]: ...

        async def async_sync_rule(self, force: bool = ...) -> None: ...

        auto_checked: str | None
        auto_day: str | None

        def auto_on(self) -> bool: ...

        def changed(self, force: bool = ...) -> None: ...

        def chosen(self) -> list[Any]: ...

        config: dict[str, Any]

        def current(self) -> str | None: ...

        def data(self) -> dict[str, Any]: ...

        hass: HomeAssistant
        log: list[dict[str, Any]]
        migrated: bool
        notify_of: Any
        owns: Any
        pending: str | None

        def recommendation(self) -> tuple[str, str]: ...

        rules_of: Any

        def say(self, key: str, lang: str, **ph: Any) -> str: ...

        season: str | None

        async def set_auto(self, on: bool, why: str) -> None: ...

        store: HaufloStore
        suggest_applied: dict[str, Any] | None

        def suggestion(self) -> dict[str, Any] | None: ...
