"""The agent's parts stopped: on unload, on a setup that failed half-way, on HA's stop."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant

from .. import analysis, issues, sidebar, theme, voice
from ..foreign import flags as foreign_flags
from ..guard import contained
from ..tuning import tuning

if TYPE_CHECKING:
    from ..link.agent import Agent
_LOGGER = logging.getLogger(__name__)
type Step = tuple[str, Callable[[], Awaitable[Any] | None]]


def _take(agent: Agent, name: str) -> Any:
    part = getattr(agent, name, None)
    setattr(agent, name, None)
    return part


async def _run(steps: list[Step]) -> None:
    for name, step in steps:
        with contained(_LOGGER, "Hauflo: %s not stopped cleanly", name, level=logging.ERROR):
            if (res := step()) is not None:
                await res


async def stop_all(hass: HomeAssistant, agent: Agent, *, save: bool = True) -> None:
    """Every part stopped, the link first."""

    async def intercom() -> None:
        if (ic := _take(agent, "intercom")) is not None:
            await ic.stop()

    async def locks() -> None:
        if (lk := _take(agent, "locks")) is not None:
            lk.stop()
            if save:
                await lk.async_save()

    def plans() -> None:
        if (ff := foreign_flags.flags(hass)) is not None:
            ff.plans.clear()

    async def season() -> None:
        if (sn := agent.season) is not None:
            sn.async_stop()
            if save:
                await sn.store.async_save(sn.data())

    async def rules() -> None:
        if (vr := agent.rules) is not None:
            vr.async_stop()
            if save:
                await vr.store.async_save(vr.data())

    async def presence() -> None:
        if (sim := _take(agent, "presence")) is None:
            return
        sim.async_stop()
        if not hass.is_stopping:
            with contained(_LOGGER, "Hauflo presence: lights not switched off on unload"):
                async with asyncio.timeout(tuning()["presence"]["lights_out_timeout_s"]):
                    await sim.async_lights_out()

    async def stopped(name: str, flush: str | None = None) -> None:
        if (part := _take(agent, name)) is None:
            return
        res = part.async_stop()
        if asyncio.iscoroutine(res):
            await res
        if save and flush:
            await (part.async_flush() if flush == "flush" else part.store.async_save(part.data()))

    await _run(
        [
            ("link", agent.stop),
            ("intercom", intercom),
            ("locks", locks),
            ("deploy plans", plans),
            ("daylight", lambda: agent.daylight.async_stop() if agent.daylight is not None else None),
            ("season", season),
            ("combos", lambda: agent.combos.stop() if agent.combos is not None else None),
            ("value rules", rules),
            ("presence simulation", presence),
            ("habit suggestions", lambda: stopped("habits")),
            ("actions journal", lambda: stopped("journal")),
            ("guest access", lambda: stopped("guest")),
            ("hauflo label", lambda: _ownership(agent, save)),
            ("voice sentences", lambda: voice.async_unload(hass)),
            ("menu for new people", lambda: sidebar.async_unload(hass)),
            ("analysis panel", lambda: analysis.async_unregister(hass)),
            ("theme", lambda: theme.async_unload(hass)),
            ("integration watchdog", lambda: stopped("watchdog", "flush")),
            ("health checks", lambda: stopped("health", "flush")),
            ("insights", lambda: stopped("insights", "store")),
            ("notifications engine", lambda: stopped("engine")),
            ("degraded list", lambda: issues.clear_degraded(hass)),
        ]
    )


async def _ownership(agent: Agent, save: bool) -> None:
    if (own := agent.ownership) is not None:
        own.async_stop()
        if save:
            await own.async_flush()


async def stop_on_ha_stop(agent: Agent) -> None:
    """HA stops: what must not outlive it — the journal's last rows, the presence timers, the doors' registrations, the locks, the link."""
    await _run(
        [
            ("actions journal", lambda: agent.journal.async_stop() if agent.journal is not None else None),
            ("presence simulation", lambda: agent.presence.async_stop() if agent.presence is not None else None),
            ("intercom", lambda: agent.intercom.stop() if agent.intercom is not None else None),
            ("locks", lambda: agent.locks.stop() if agent.locks is not None else None),
            ("link", agent.stop),
        ]
    )
