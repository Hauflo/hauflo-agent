"""What the Agent mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    import asyncio

    import aiohttp
    from aiohttp.client import ClientSession
    from aiohttp.client_ws import ClientWebSocketResponse
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from ..dashmerge.store import DashboardMerge
    from ..guest.access import GuestAccess
    from ..health.runner import Health
    from ..insight.engine import Insights
    from ..intercom.manager import Intercom
    from ..notify.engine import NotifyEngine
    from ..panel import Panel
    from ..rules.engine import Rules
    from ..storage import HaufloStore
    from ..watchdog import Watchdog
    from .knx_memory import KnxMemory
    from .loop import LinkTrouble
    from .wire import Wire


class AgentHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _admins: list[str]
        wire: Wire

        async def _close_channel(self, ch: int, tell: bool) -> None: ...

        async def _ensure_label(self) -> None: ...

        _flow_memo: dict[str, list[str]]

        def _ha_url(self) -> str | None: ...

        async def _instance(self) -> str | None: ...

        def _knx(self) -> dict[str, Any]: ...

        _knx_asked: float | None
        _knx_asked_n: int

        def _knx_conn(self) -> dict[str, Any] | None: ...

        _knx_heard: float | None
        _knx_since: float

        def _knx_uid(self, entity_id: Any) -> str | None: ...

        def _monitored_ids(self) -> list[str]: ...

        _note_subs: set[tuple[int, Any]]
        _opening: dict[int, object]

        async def _on_frame(self, f: dict[str, Any]) -> None: ...

        def _owned_data(self) -> dict[str, Any]: ...

        _owned_store: HaufloStore

        async def _parse(self, data: str) -> Any: ...

        _pending: dict[tuple[int, Any], tuple[str, Any]]

        async def _refresh_admins(self) -> None: ...

        _rewatch: Any

        def _set_linked(self, on: bool) -> None: ...

        def _spawn(self, coro, *also: set[asyncio.Task]) -> None: ...

        async def _status_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None: ...

        _status_soon: Any

        def _track(self, ch: int, data: str) -> str: ...

        def _track_entry(self, text: str) -> None: ...

        _unshelve_at: Any
        _unshelve_timer: Any
        _unsub_signals: Any

        def _watch_link(self, on: bool) -> None: ...

        def alarms_now(self, faults: list[dict[str, Any]], cap: int | None = ...) -> dict[str, Any]: ...

        channels: dict[int, ClientWebSocketResponse[Literal[True]]]
        dashboards: DashboardMerge
        engine: NotifyEngine | None
        entry: ConfigEntry[Any]
        guest: GuestAccess | None
        hass: HomeAssistant
        health: Health | None

        def house_now(self, mon: list[dict[str, Any]] | None = ...) -> dict[str, Any]: ...

        house_state: dict[str, Any] | None
        insights: Insights | None
        intercom: Intercom | None
        journal: Any
        knx_memory: KnxMemory
        linked: bool
        renames: Any

        @property
        def local_base(self) -> str: ...

        local_session: ClientSession

        @property
        def locked(self) -> bool: ...

        def monitored(self) -> list[dict[str, Any]]: ...

        owned: set[str]
        owned_entries: set[str]
        panel: Panel
        refresh: Any
        rules: Rules | None
        secret: Any

        async def send(self, frame: dict[str, Any]) -> None: ...

        server: Any
        session: ClientSession

        def status_now(self) -> None: ...

        stopped: bool

        @property
        def token(self) -> str: ...

        trouble: LinkTrouble
        watchdog: Watchdog | None
        ws: ClientWebSocketResponse[Literal[True]] | None
