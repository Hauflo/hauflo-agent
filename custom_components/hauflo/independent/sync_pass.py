"""One pass of the alarm sync (sync.py): what it read of HA and what it has decided so far."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import HomeAssistant

from ..automations import engine as automations_engine
from ..const import ACK_PREFIX, CHATTER_PREFIX, OPEN_PREFIX
from ..notify.engine import NotifyEngine
from ..storage import HaufloStore
from .common import of


@dataclass
class SyncPass:
    """The state of one `async_sync` under the file lock: HA's automations and scripts as read, what is written, what goes, which rules stay with the agent."""

    hass: HomeAssistant
    engine: NotifyEngine
    t: dict[str, str]
    lang: str
    dry_run: bool
    out: dict[str, Any]
    rules: list[dict[str, Any]]
    stored: dict[str, dict[str, Any]]
    to_engine: Callable[[dict[str, Any], str], None]
    coll: Any
    colls: dict[str, Any]
    names: dict[str, str]
    flat: bool
    scripts: dict[str, Any]
    sbefore: str | None
    file: automations_engine.Automations
    data: Any
    before: Any
    current: dict[Any, Any]
    shared_store: HaufloStore
    shared_rec: dict[str, str]
    ensure: Callable[..., Any]
    validate: Callable[..., Any]
    script_valid: Callable[..., Any]
    native: dict[str, dict[str, Any]] = field(default_factory=dict)
    writes: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    script_writes: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    drop: list[str] = field(default_factory=list)
    made: dict[str, list[str]] = field(default_factory=dict)
    made_groups: dict[str, str] = field(default_factory=dict)
    rule_of: dict[str, dict[str, Any]] = field(default_factory=dict)
    flat_now: list[str] = field(default_factory=list)
    gone_groups: list[str] = field(default_factory=list)
    by_aid: dict[Any, dict[str, Any]] = field(default_factory=dict)
    not_rules: set[Any] = field(default_factory=set)
    shared_new: dict[str, str] = field(default_factory=dict)
    need: bool = False
    script_failed: bool = False
    present: set[str] | None = None

    def missing(self, objects: list[str]) -> list[str]:
        """The rule's helpers not in HA — made by this pass, so counted «restored» in the plan's dry run and the sync alike (К22-г (127): a helper deleted by hand read «unchanged» and the plan said nothing)."""
        return [] if self.present is None else [o for o in objects if o not in self.present]

    def flat_objects(self, rec: dict[str, Any] | None) -> tuple[Any, Any, Any]:
        rec = rec or {}
        return (
            self.current.get(rec.get("automation")),
            self.current.get(rec.get("back")) if rec.get("back") else None,
            self.scripts.get(rec["run_script"]) if rec.get("run_script") else None,
        )

    def helpers_of(self, aid: str) -> list[str]:
        return [
            str((self.by_aid.get(aid) or {}).get("helper") or "").partition(".")[2] or of(aid, ACK_PREFIX),
            of(aid, OPEN_PREFIX),
            of(aid, CHATTER_PREFIX),
        ]
