"""The agent's own changes are not heard back by the agent: one mark of «this write is Hauflo's own»."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
import functools
import inspect
import json
from pathlib import Path
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, HassJob, HomeAssistant, callback
from homeassistant.util.event_type import EventType


@functools.cache
def canon() -> dict[str, Any]:
    return json.loads(Path(__file__).with_name("own_change.json").read_text(encoding="utf-8"))


def events() -> dict[str, list[str]]:
    return canon()["events"]


@functools.cache
def writers() -> frozenset[str]:
    return frozenset(canon()["writers"])


ALL = "all"
DATA = "hauflo_own_change"
Mark = str | tuple[str, str | None]


def _marks(hass: HomeAssistant) -> list[tuple[str, str, str | None]]:
    return hass.data.setdefault(DATA, [])


def _norm(mark: Mark) -> tuple[str, str | None]:
    event, key = (mark, None) if isinstance(mark, str) else mark
    if event not in events():
        raise ValueError(f"own_change: {event!r} is not an event of own_change.json")
    return (event, key)


@contextmanager
def own_write(hass: HomeAssistant, writer: str, *marks: Mark) -> Iterator[None]:
    """The block writes HA's config as the agent's `writer`: each mark is an event (any key of it) or (event, key) — the dashboard's url_path, the entity_id, the user_id… The events it fires are not heard by the listeners that skip this writer."""
    if writer not in writers():
        raise ValueError(f"own_change: {writer!r} is not a writer of own_change.json")
    own = [(writer, *_norm(m)) for m in marks or ()]
    if not own:
        raise ValueError("own_change: own_write without an event")
    held = _marks(hass)
    held.extend(own)
    try:
        yield
    finally:

        def _drop() -> None:
            for m in own:
                if m in held:
                    held.remove(m)

        try:
            asyncio.get_running_loop().call_soon(_drop)
        except RuntimeError:
            _drop()


def writes(writer: str, *marks: Mark) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """A function whose every call writes as `writer` (own_write around its body; sync or async)."""

    def _hass(args: tuple[Any, ...]) -> HomeAssistant:
        first = args[0]
        return getattr(first, "hass", first)

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def _async(*args: Any, **kw: Any) -> Any:
                with own_write(_hass(args), writer, *marks):
                    return await fn(*args, **kw)

            return _async

        @functools.wraps(fn)
        def _sync(*args: Any, **kw: Any) -> Any:
            with own_write(_hass(args), writer, *marks):
                return fn(*args, **kw)

        return _sync

    return wrap


def is_own(hass: HomeAssistant, event_type: EventType[Any] | str, data: Any, skip: str | frozenset[str]) -> bool:
    """The event is one of the agent's own writes by a writer in `skip` (ALL — any writer)."""
    keys = events().get(str(event_type))
    if keys is None:
        return False
    values = {str(data.get(k)) for k in keys if isinstance(data, Mapping) and data.get(k) is not None}
    for writer, event, key in hass.data.get(DATA) or ():
        if event == event_type and (skip == ALL or writer in skip) and (key is None or key in values):
            return True
    return False


def listen(
    hass: HomeAssistant,
    event: EventType[Any] | str,
    cb: Callable[[Event[Any]], Any],
    *,
    skip: str | tuple[str, ...],
    event_filter: Callable[[Any], bool] | None = None,
) -> CALLBACK_TYPE:
    """`hass.bus.async_listen(event, cb)` that does not hear the agent's own writes of the writers in `skip` (ALL — none of them; () — the listener must hear every write, it says so here)."""
    if event not in events():
        raise ValueError(f"own_change: {event!r} is not an event of own_change.json")
    names: str | frozenset[str] = ALL if skip == ALL else frozenset(skip)
    if isinstance(names, frozenset) and (not names <= writers()):
        raise ValueError(f"own_change: unknown writers {sorted(set(names) - writers())}")
    job = HassJob(cb, f"hauflo own_change {event}")

    @callback
    def _heard(e: Event[Any]) -> None:
        if names and is_own(hass, e.event_type, e.data, names):
            return
        hass.async_run_hass_job(job, e)

    return hass.bus.async_listen(event, _heard, event_filter=event_filter)
