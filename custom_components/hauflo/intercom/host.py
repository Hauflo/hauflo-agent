"""What the Door mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from asyncio import Task, TimerHandle

    from .door_config import Call, DoorConfig
    from .manager import Intercom


class DoorHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        last_call: dict[str, Any] | None
        last_open: dict[str, Any] | None
        last_rejected: dict[str, Any] | None
        _ring_timer: TimerHandle | None
        _elsewhere_timer: TimerHandle | None
        _talk_task: Task[None] | None

        def _from_panel(self, payload: bytes) -> None: ...

        _tasks: set[Task[Any]]
        call: Call | None
        cfg: DoorConfig

        def changed(self) -> None: ...

        hub: Any
        mgr: Intercom
        rings: Any

        def sources(self) -> set[str]: ...

        talker: str | None
