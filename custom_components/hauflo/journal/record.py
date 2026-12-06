"""What a state change was and whose: a person (by name), a Hauflo rule, an automation, the cloud, a KNX device."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.core import Event, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from ..names import label
from .common import (
    AUTOMATION,
    DEVICE,
    HAUFLO,
    KNX,
    MOVING,
    PRESSED,
    RULE,
    SCRIPT,
    SERVICE,
    SYSTEM,
    USER,
    changes,
    device_field,
    fields,
    t_cfg,
    unit_of,
)
from .host import JournalHost
from .knx import CMD

Source = tuple[str, str | None, str | None]
OURS_PREFIX = "hauflo_"


class JournalRecordMixin(JournalHost):
    """The listeners: runs and calls are remembered, a change is classified and put."""

    hass: Any
    data: dict[str, Any]

    @callback
    def _run(self, event: Event) -> None:
        eid = str(event.data.get("entity_id") or "")
        ent = er.async_get(self.hass).async_get(eid) if eid else None
        ours = bool(ent and str(ent.unique_id).startswith(OURS_PREFIX))
        kind = SCRIPT if eid.startswith("script.") else AUTOMATION
        self._runs[event.context.id] = (kind, event.data.get("name") or None, ours)
        while len(self._runs) > t_cfg()["ctx_max"]:
            self._runs.popitem(last=False)

    @callback
    def _called(self, event: Event) -> None:
        ctx = event.context
        if not ctx.user_id and (not ctx.parent_id):
            self._calls.append(ctx.id)

    def _ours(self, st: State) -> bool:
        ctx, t = (st.context, st.last_updated.timestamp())
        for engine in self.engines():
            if engine is None:
                continue
            seen = getattr(engine, "own_contexts", ())
            if ctx.id in seen or (ctx.parent_id and ctx.parent_id in seen):
                return True
            at = engine.sent_at(st.entity_id) if hasattr(engine, "sent_at") else None
            if at is not None and at - 1 <= t <= at + t_cfg()["echo_s"]:
                return True
        return False

    def source(self, st: State) -> Source | None:
        """The change's context as a source; None — it has none (a device's report: the bus decides, _resolve)."""
        ctx = st.context
        if self._ours(st):
            return (RULE, None, None)
        run = self._runs.get(ctx.id) or (self._runs.get(ctx.parent_id) if ctx.parent_id else None)
        if run is not None:
            kind, name, ours = run
            return (RULE, name, None) if ours else (kind, name, None)
        if ctx.user_id:
            if ctx.user_id == self.agent_user():
                return (HAUFLO, None, None)
            name, system = self._users.get(ctx.user_id, ("", False))
            return (SERVICE if system else USER, name or None, None)
        if ctx.parent_id:
            return (AUTOMATION, None, None)
        if ctx.id in self._calls:
            return (SYSTEM, None, None)
        return None

    @callback
    def _changed(self, event: Event) -> None:
        new, old = (event.data.get("new_state"), event.data.get("old_state"))
        if new is None or old is None or (not fields(new.domain)):
            return
        if self._since is None or dt_util.utcnow().timestamp() < self._since:
            return
        eid, domain = (new.entity_id, new.domain)
        if (ent := er.async_get(self.hass).async_get(eid)) is not None and ent.platform in t_cfg()["skip_platforms"]:
            return
        now = time.monotonic()
        if domain in ("cover", "valve") and new.state in MOVING:
            start = self._moving.get(eid)
            if start is None or now - start[2] > t_cfg()["travel_s"]:
                self._moving[eid] = (self.source(new), old, now, new.last_updated)
            return
        src: Source | None
        when = new.last_updated
        if (start := self._moving.pop(eid, None)) is not None and now - start[2] <= t_cfg()["travel_s"]:
            src, old, at, when = (start[0], start[1], start[2], start[3])
        else:
            src, at = (self.source(new), now)
        found = changes(domain, old, new)
        if not found:
            return
        if domain == "scene":
            self._scene_ctx.append(new.context.id)
        elif new.context.id in self._scene_ctx:
            return
        if src is not None:
            self._write(new, found, src, when)
            return

        @callback
        def _later(_now: Any) -> None:
            self._waiting.discard(cancel)
            self._resolve(new, found, at, when)

        cancel = async_call_later(self.hass, t_cfg()["defer_s"], _later)
        self._waiting.add(cancel)

    @callback
    def _resolve(self, st: State, found: list[tuple[str, Any, Any]], at: float, when: Any) -> None:
        got = self.knx.evidence(st.entity_id, at)
        if got is not None:
            role, ia, name = got
            keep = found if role == CMD else [c for c in found if device_field(st.domain, c[0])]
            if keep:
                self._write(st, keep, (KNX, name, ia), when)
            return
        if not self.knx.is_knx(st.entity_id):
            keep = [c for c in found if device_field(st.domain, c[0])]
            if keep:
                self._write(st, keep, (DEVICE, None, None), when)

    def _write(self, st: State, found: list[tuple[str, Any, Any]], src: Source, when: Any) -> None:
        name = label(self.hass, st.entity_id, st)
        room = self.area(st.entity_id)
        for field, was, now in found:
            row: dict[str, Any] = {
                "at": dt_util.as_utc(when).isoformat(),
                "e": st.entity_id,
                "nm": str(name)[: int(t_cfg()["text_max"])],
                "r": room,
                "f": field,
                "o": None if field == PRESSED else was,
                "n": None if field == PRESSED else now,
                "u": unit_of(self.hass, st, field),
                "s": src[0],
                "w": src[1],
                "ia": src[2],
            }
            self.put({k: v for k, v in row.items() if v is not None or k in ("o", "n")})

    def note_ack(self, what: str, who: str, entity_id: str | None = None) -> None:
        """«Принято» on an alarm (a push button, the dashboard, the cloud) — a person's action too."""
        self.put(
            {
                "at": dt_util.utcnow().isoformat(),
                "e": entity_id or "",
                "nm": what[: int(t_cfg()["text_max"])],
                "r": self.area(entity_id) if entity_id else None,
                "f": "ack",
                "o": None,
                "n": None,
                "s": USER,
                "w": who[: int(t_cfg()["text_max"])] or None,
            }
        )
