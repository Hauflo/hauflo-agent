"""One way to listen to the HA bus (class 68): every subscription of the agent comes back as an unsubscribe that is safe to call at any time."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, HassJob, HomeAssistant, callback
from homeassistant.util.event_type import EventType

from . import own_change


def listen_once(hass: HomeAssistant, event: EventType[Any] | str, cb: Callable[[Event[Any]], Any]) -> CALLBACK_TYPE:
    """`cb(event)` the first time `event` fires (a coroutine function is run as a task)."""
    job = HassJob(cb, f"hauflo once {event}")
    done = False

    @callback
    def _fired(e: Event[Any]) -> None:
        nonlocal done
        done = True
        hass.async_run_hass_job(job, e)

    remove = hass.bus.async_listen_once(event, _fired)

    @callback
    def _unsub() -> None:
        nonlocal done
        if not done:
            done = True
            remove()

    return _unsub


def listen_bus(
    hass: HomeAssistant,
    event: EventType[Any] | str,
    cb: Callable[[Event[Any]], Any],
    *,
    event_filter: Callable[[Any], bool] | None = None,
) -> CALLBACK_TYPE:
    """`hass.bus.async_listen(event, cb)` for an event that is no change of HA's config (a state, an automation run, a service call, a push button)."""
    if event in own_change.events():
        raise ValueError(f"listen: {event!r} is a config event — use own_change.listen")
    return hass.bus.async_listen(event, cb, event_filter=event_filter)
