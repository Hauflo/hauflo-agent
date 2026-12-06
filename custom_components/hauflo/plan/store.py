"""What the agent keeps of the floor plan: the revision and each floor's planCard, nothing else (no names, no entity ids — the card's own config binds the loops)."""

from __future__ import annotations

import gzip
import json
import math
import re
from typing import Any

from homeassistant.core import HomeAssistant

from ..storage import HaufloStore, store_lock
from ..tuning import tuning

STORE_KEY = "hauflo.plan"


def limit(name: str) -> int:
    """A number of tuning.json «plan», read when asked (an import reads no file)."""
    return tuning()["plan"][name]


_REV = re.compile("^[0-9a-f]{12}$")
_FLOOR = re.compile("^[A-Za-z0-9_-]{1,40}$")
BG_CLASSES = ("wall", "column", "partition", "door", "window")
_KEY = re.compile("^\\d{1,2}\\.\\d{1,2}$")
_NUM = "-?\\d+(?:\\.\\d+)?"
_PATH = re.compile(f"^(?:[MLC]{_NUM}(?: {_NUM})*|Z)+$")


class PlanError(ValueError):
    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and (not isinstance(v, bool))


def _nums(v: Any, n: int) -> bool:
    return isinstance(v, list) and len(v) == n and all(_is_num(x) and math.isfinite(x) for x in v)


def check_card(card: Any) -> None:
    """The shape of one planCard v1 (testenv/contracts/plan-card.v1.json): the version, the revision, the size, the layers and the zones' keys and paths."""
    if not isinstance(card, dict) or card.get("v") != 1:
        raise PlanError("bad_card")
    if not isinstance(card.get("rev"), str) or not _REV.match(card["rev"]):
        raise PlanError("bad_card")
    if not _nums(card.get("size"), 2) or min(card["size"]) <= 0:
        raise PlanError("bad_card")
    bg = card.get("bg")
    if not isinstance(bg, dict) or not set(bg) <= set(BG_CLASSES):
        raise PlanError("bad_card")
    if not all(isinstance(d, str) and (d == "" or _PATH.match(d)) for d in bg.values()):
        raise PlanError("bad_card")
    zones = card.get("zones")
    if not isinstance(zones, list) or len(zones) > limit("max_zones"):
        raise PlanError("bad_card")
    for z in zones:
        if not isinstance(z, dict) or not isinstance(z.get("key"), str) or (not _KEY.match(z["key"])):
            raise PlanError("bad_card")
        if not isinstance(z.get("d"), str) or not _PATH.match(z["d"]):
            raise PlanError("bad_card")
        if not _nums(z.get("anchor"), 2) or not _nums(z.get("bbox"), 4):
            raise PlanError("bad_card")


def check_body(body: Any) -> tuple[str | None, dict[str, Any]]:
    """A plan {rev, floors}, or the clear of a plan deleted in Hauflo: rev null with no floors (the backend's PLAN_CLEAR, tests/fixtures/plan-push.json); a rev null beside floors, or any other rev, is refused."""
    if not isinstance(body, dict):
        raise PlanError("bad_rev")
    rev = body.get("rev")
    if rev is None and body.get("floors") == {}:
        return (None, {})
    if not isinstance(rev, str) or not _REV.match(rev):
        raise PlanError("bad_rev")
    floors = body.get("floors")
    if not isinstance(floors, dict) or len(floors) > limit("max_floors"):
        raise PlanError("bad_floors")
    for key, card in floors.items():
        if not isinstance(key, str) or not _FLOOR.match(key):
            raise PlanError("bad_floors")
        check_card(card)
    return (body["rev"], floors)


def check_size(floors: dict[str, Any]) -> None:
    """Compressing a plan takes a while: the view runs this in the executor, not in the event loop."""
    packed = gzip.compress(json.dumps(floors, separators=(",", ":")).encode())
    if len(packed) > limit("max_gzip_bytes"):
        raise PlanError("too_large", 413)


async def async_save(hass: HomeAssistant, rev: str | None, floors: dict[str, Any]) -> None:
    async with store_lock(hass, STORE_KEY):
        await HaufloStore(hass, STORE_KEY).async_save({"rev": rev, "floors": floors})


async def async_load(hass: HomeAssistant) -> dict[str, Any]:
    data = await HaufloStore(hass, STORE_KEY).async_load()
    if not isinstance(data, dict) or not isinstance(data.get("floors"), dict):
        return {"rev": None, "floors": {}}
    return {"rev": data.get("rev"), "floors": data["floors"]}
