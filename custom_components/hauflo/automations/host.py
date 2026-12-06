"""What the Automations mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from asyncio.locks import Lock

    from homeassistant.core import HomeAssistant

    from ..rules import text as rules_text
    from ..rules.checks import Env
    from ..rules.text import Texts
    from ..storage import HaufloStore


class AutomationsHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:

        def _alarm_sensor(self, eid: Any) -> bool: ...

        def _all_target(self, domain: str, do: Any = ..., value: Any = ...) -> tuple[list[str], list[str]]: ...

        def _climate_spec(self, eid: str) -> dict[str, Any]: ...

        def _dims(self, eid: str) -> bool: ...

        @staticmethod
        def _domain(t: dict[str, Any]) -> str: ...

        _env: Env

        async def _helper(self, data: dict[str, Any], spec: dict[str, Any]) -> str: ...

        def _legacy(self, a: dict[str, Any]) -> dict[str, Any]: ...

        def _members(self, domain: str, area_id: Any, do: str | None = ..., value: Any = ...) -> list[str]: ...

        def _modes(self, eid: str) -> list[str]: ...

        @staticmethod
        def _never(when: dict[str, Any], only_if: list[dict[str, Any]]) -> None: ...

        def _only_if(self, raw: Any) -> list[dict[str, Any]]: ...

        @staticmethod
        def _readings(rule: dict[str, Any]) -> list[dict[str, Any]]: ...

        async def _resolve(self, rule: dict[str, Any], data: dict[str, Any]) -> None: ...

        def _ru(self, rule: dict[str, Any]) -> bool: ...

        def _state_kind(self, eid: Any) -> str | None: ...

        def _state_spec(self, raw: dict[str, Any]) -> dict[str, Any]: ...

        def _target(self, a: dict[str, Any]) -> dict[str, Any] | None: ...

        async def _unique_alias(self, rule_id: str | None, rule: dict[str, Any], data: dict[str, Any]) -> str: ...

        def _value_kind(self, eid: Any) -> str | None: ...

        def _value_spec(self, raw: Any, what: str) -> dict[str, Any]: ...

        def automation(self, rule_id: str, rule: dict[str, Any]) -> dict[str, Any]: ...

        def describe(self, rule: dict[str, Any], ru: bool) -> str: ...

        hass: HomeAssistant

        def location(self) -> dict[str, Any]: ...

        lock: Lock
        owns: Any

        def pickable(self, eid: Any, depth: int = ...) -> bool: ...

        protected: Any

        async def read_file(self) -> tuple[list[dict[str, Any]], str | None]: ...

        store: HaufloStore

        async def texts(self) -> rules_text.Texts: ...

        tx: Texts

        def validate(self, raw: Any, previous: dict[str, Any] | None = ...) -> dict[str, Any]: ...
