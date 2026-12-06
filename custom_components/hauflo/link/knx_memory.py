"""«The bus answered once» kept across HA / agent restarts."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from ..storage import HaufloStore
from ..tuning import tuning

STORE_KEY = "hauflo.knx"


def _iso(v: Any) -> str | None:
    return v if isinstance(v, str) and dt_util.parse_datetime(v) is not None else None


class KnxMemory:
    def __init__(self, hass: HomeAssistant) -> None:
        self._store = HaufloStore(hass, STORE_KEY)
        self.heard_at: str | None = None
        self._marked = False

    async def async_load(self) -> None:
        data = await self._store.async_load()
        self.heard_at = _iso(data.get("heardAt")) if isinstance(data, dict) else None

    def _save(self) -> None:
        self._store.async_delay_save(lambda: {"heardAt": self.heard_at}, tuning()["link"]["knx_heard_save_delay_s"])

    def heard(self) -> None:
        """A telegram came from the bus (event loop): the first one of this run is written down."""
        if self._marked:
            return
        self._marked = True
        self.heard_at = dt_util.utcnow().isoformat()
        self._save()

    def from_cloud(self, at: Any) -> None:
        """The cloud's «heard at» (welcome `knxHeardAt`, cloud 0.44+): taken when this HA has none or an older one."""
        cloud = _iso(at)
        if cloud is None:
            return
        mine = dt_util.parse_datetime(self.heard_at) if self.heard_at else None
        theirs = dt_util.parse_datetime(cloud)
        if mine is None or (theirs is not None and theirs > mine):
            self.heard_at = cloud
            self._save()
