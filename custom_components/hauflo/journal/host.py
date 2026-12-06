"""What the Journal mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections import OrderedDict, deque
    from datetime import datetime

    from .knx import KnxIndex


class JournalHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _calls: deque[str]
        _moving: dict[str, tuple[Any, Any, float, datetime]]
        _runs: OrderedDict[str, tuple[str, str | None, bool]]
        _scene_ctx: deque[str]
        _since: float | None
        _users: dict[str, tuple[str, bool]]
        _waiting: Any
        agent_user: Any
        area: Any
        engines: Any
        knx: KnxIndex

        def put(self, row: dict[str, Any]) -> None: ...
