"""What the NotifyEngine mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State

    from ..storage import HaufloStore


class NotifyEngineHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _unsub_action: CALLBACK_TYPE | None
        _unsub_automations: CALLBACK_TYPE | None
        _unsub_events: CALLBACK_TYPE | None

        def _adopt(self, rule: dict[str, Any], key: str) -> None: ...

        def _apply(self) -> None: ...

        def _changed(self) -> None: ...

        _chatter: Any

        def _end_group(self, rule_id: str) -> None: ...

        def _end_quietly(self, key: str) -> None: ...

        def _engine_says(self, rule_id: str | None) -> bool: ...

        _flaps: dict[str, list[float]]
        _flush_unsub: CALLBACK_TYPE | None

        @staticmethod
        def _gtag(rule_id: str) -> str: ...

        def _ha_misses(self, rule: dict[str, Any], old: State, new: State) -> bool: ...

        _holding: Any

        def _in_ha(self, rule_id: str | None) -> bool: ...

        _late_kicks: Any

        def _link_unknown(self, rule: dict[str, Any], state: State) -> bool: ...

        _missed: dict[str, Any]
        _missed_src: dict[str, list[str]]
        _native_first: set[str]
        _native_who: dict[str, str]
        _nodata_timers: Any

        def _note(
            self, message: str, *, title: str, notification_id: str, rule: dict[str, Any] | None = ...
        ) -> None: ...

        _pending_back: dict[str, list[str]]
        _pending_clear: dict[str, list[tuple[str, dict[str, Any], State]]]
        _pending_nodata: dict[str, list[str]]
        _pending_start: dict[str, list[str]]
        _pushes: dict[str, list[float]]
        _rang: dict[str, float]
        _restored: dict[str, dict[str, Any]]
        _said: dict[str, tuple[str, str]]

        def _save(self) -> None: ...

        def _schedule(self, rule: dict[str, Any], key: str) -> None: ...

        def _schedule_group(self, rule: dict[str, Any]) -> None: ...

        _seen_ok: set[str]

        async def _send_alarm(self, rule: dict[str, Any], state: State, key: str) -> None: ...

        async def _send_group(
            self, rule: dict[str, Any], *, repeat: bool = ..., back: list[str] | None = ...
        ) -> None: ...

        async def _set_helper(self, rule_id: str, on: bool, which: str = ...) -> None: ...

        _sounding: dict[str, set[str]]

        async def _switch(self, rule_id: str, eids: list[str], when: str, why: str) -> None: ...

        _tested: dict[str, float]
        _tests: list[float]
        _unsub_helper: CALLBACK_TYPE | None
        _unsub_state: CALLBACK_TYPE | None
        _visits: dict[str, str]

        def _where(self, state: State) -> str: ...

        def _where_list(self, keys: list[str], rule: dict[str, Any] | None = ...) -> str: ...

        async def _who(self, event: Event) -> str: ...

        async def _words(self) -> dict[str, str]: ...

        active: dict[str, dict[str, Any]]
        config: dict[str, Any]

        def english(self, config: dict[str, Any] | None = ...) -> bool: ...

        groups: dict[str, dict[str, Any]]
        hass: HomeAssistant
        house_acks: dict[str, str]
        limited: dict[str, str]
        lock_owns: Any

        def name_of(self, entity_id: str) -> str: ...

        native: dict[str, dict[str, Any]]
        native_store: HaufloStore
        owns: Any

        def phones(self) -> list[dict[str, Any]]: ...

        quiet_now: Any

        def scope(self, phone: dict[str, Any], config: dict[str, Any] | None = ...) -> str: ...

        async def send(
            self,
            rule: dict[str, Any],
            title: str,
            message: str,
            *,
            tag: str,
            critical: bool,
            actions: list | None = ...,
            targets: list | None = ...,
            quiet: bool = ...,
            results: dict[str, str] | None = ...,
            force: bool = ...,
            silent: bool = ...,
            extra: Callable[[str | None], dict[str, Any]] | None = ...,
            lane: str = ...,
        ) -> list[str]: ...

        sent_log: list[dict[str, Any]]
        store: HaufloStore

        @staticmethod
        def tag(key: str) -> str: ...

        throttled: dict[str, str]
        unacked_rtn: dict[str, dict[str, Any]]

        def _watch_helpers(self) -> None: ...

        watches: Any
