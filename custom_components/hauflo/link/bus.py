"""Is there data from the KNX bus at all (walk П4 r2: 0 of 147 answered, yet the panel said «Всё хорошо»)?"""

from __future__ import annotations

import functools
from typing import Any

from ..tuning import tuning

UNANSWERED_MIN = functools.cache(lambda: tuning()["link"]["knx_nodata_unanswered_min"])
QUIET_MAX_MIN = functools.cache(lambda: tuning()["link"]["knx_nodata_quiet_min"])
UNHEARD_GRACE_MIN = functools.cache(lambda: tuning()["link"]["knx_unheard_grace_min"])
PENDING = ("starting", "waiting")
NO_DATA = ("nodata", "silent", *PENDING)


def bus_state(knx: dict[str, Any] | None) -> str | None:
    """«silent» — a bus that worked is mute now (the cloud's alarm); «nodata» — set up, but nothing usable comes from the bus; «ok» — a telegram came and the bus isn't silent; «starting» / «waiting» — set up, nothing heard since the start yet (never heard / heard before the restart: its reads unanswered 5 min — «silent»); None — KNX not set up: nothing to say, the cards judge by the states."""
    if not knx or knx.get("state") in ("missing", "setup_in_progress"):
        return None
    if not knx.get("loaded") or knx.get("connected") is False:
        return "nodata"
    unanswered = knx.get("unansweredMin")
    deaf = unanswered is not None and unanswered >= UNANSWERED_MIN()
    silent_min = knx.get("silentMin") or 0
    if silent_min >= QUIET_MAX_MIN() or (deaf and (knx.get("heard") or knx.get("heardAt"))):
        return "silent"
    if deaf:
        return "nodata"
    if knx.get("heard"):
        return "ok"
    if silent_min >= UNHEARD_GRACE_MIN():
        return "nodata"
    return "waiting" if knx.get("heardAt") else "starting"
