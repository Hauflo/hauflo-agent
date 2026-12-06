"""What the Merge mixins use from each other, declared for the type checker only (nothing exists at run time)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections import Counter

    from .tree import Index


class MergeHost:
    """Declarations shared by the mixins of one engine."""

    if TYPE_CHECKING:
        B: Index
        C: Index
        N: Index

        def _build(self, h: str) -> dict[str, Any]: ...

        def _edited(self, h: str) -> bool: ...

        def _fit(
            self, items: list[tuple[int, dict[str, Any]]], level: int, holder: dict[str, Any]
        ) -> list[dict[str, Any]]: ...

        def _float(self, out: list[Any], level: int, c_node: dict[str, Any]) -> None: ...

        def _hauflo(self, node: dict[str, Any]) -> str | None: ...

        def _in_current(self, h: str) -> bool: ...

        def _keeps(self, h: str) -> bool: ...

        def _label(self, idx: Index, h: str, **extra: Any) -> dict[str, Any]: ...

        _labels: dict[int, dict[str, Any]]

        def _merge_own(self, h: str) -> tuple[dict[str, Any], bool]: ...

        def _moved(self, h: str) -> bool: ...

        def _orphans(self, c: dict[str, Any], level: int) -> list[tuple[int, dict[str, Any]]]: ...

        def _twin(self, h: str) -> str | None: ...

        adopt: dict[str, list[Any]]
        base: dict[str, Any]
        conflicts: list[dict[str, Any]]
        current: dict[Any, Any]
        dissolved: set[str]
        held: dict[int, list[tuple[int, dict[str, Any]]]]
        local: list[dict[str, Any]]
        moved: list[dict[str, Any]]
        new: dict[str, Any]
        on_view: dict[int, str | None]

        def prints_of(self, cfg: dict[str, Any], local_only: bool) -> Counter[str]: ...

        rehomed: set[int]
        removed: list[dict[str, Any]]
        restore: set[Any]
        restore_all: bool
        restored: list[str]
        result: dict[str, Any]
        take: set[Any]
        take_all: bool
        taken: list[str]
