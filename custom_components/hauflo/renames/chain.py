"""Renames composed into one map: a → b then b → c is a → c (and b → c); a swap a ⇄ b stays a swap."""

from __future__ import annotations

from typing import Any


def add(mapping: dict[str, str], old: str, new: str) -> None:
    """One more rename on top of a map not yet applied."""
    for k, v in list(mapping.items()):
        if v == old:
            mapping[k] = new
    mapping[old] = new
    for k in [k for k, v in mapping.items() if k == v]:
        del mapping[k]


def compose(pairs: list[tuple[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for old, new in pairs:
        add(out, old, new)
    return out


def rename(value: Any, mapping: dict[str, str]) -> Any:
    """An entity_id (anything else as it was) through the map: one pass, so a swap doesn't run in a circle."""
    return mapping.get(value, value) if isinstance(value, str) else value


def rename_list(values: Any, mapping: dict[str, str]) -> Any:
    """A list of ids through the map; an id met twice after it (two sensors renamed into one) kept once."""
    if not isinstance(values, list):
        return values
    out: list[Any] = []
    for v in values:
        v = rename(v, mapping)
        if v not in out:
            out.append(v)
    return out


def rename_keys(table: Any, mapping: dict[str, str]) -> Any:
    """A table keyed by entity_id, its keys through the map (the renamed key wins over a stale one of that id)."""
    if not isinstance(table, dict):
        return table
    out = {k: v for k, v in table.items() if k not in mapping}
    for k, v in table.items():
        if k in mapping:
            out[mapping[k]] = v
    return out
