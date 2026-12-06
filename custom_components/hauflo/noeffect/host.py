"""What the PairEffect mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..insight.engine import Insights


class PairEffectHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        _involved: set[str]

        @staticmethod
        def _new() -> dict[str, Any]: ...

        ctx: Insights
        kinds: dict[str, str]
        manual: dict[str, dict[str, str]]
        pairs: dict[str, dict[str, Any]]

        def refresh(self, now: float) -> None: ...

        runs: dict[str, dict[str, Any]]
        saved: dict[str, dict[str, Any]]
