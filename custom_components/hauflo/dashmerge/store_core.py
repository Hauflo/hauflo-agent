"""The agent's records of the managed dashboards (bases, copies, what it wrote) and its reads of HA's dashboards."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import copy
import logging
import secrets
from typing import TYPE_CHECKING, Any

from homeassistant.components.lovelace.const import LOVELACE_DATA, ConfigNotFound
from homeassistant.core import HomeAssistant

from ..guard import contained
from ..storage import HaufloStore
from .access import collapse_access, expand_admins, expand_users
from .const import META_KEY, STORE_KEY
from .plan import digest
from .tree import ensure_ids

if TYPE_CHECKING:
    from .access import Access
_LOGGER = logging.getLogger(__name__)


class MergeCore:
    """Bases per dashboard (the agent's own store), the copies it made, and how it reads HA's dashboards."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store: HaufloStore = HaufloStore(hass, STORE_KEY)
        self.meta_store: HaufloStore = HaufloStore(hass, META_KEY)
        self.bases: dict[str, dict[str, Any]] = {}
        self.copies: dict[str, list[str]] = {}
        self.taken_copies: set[str] = set()
        self.written: dict[str, str] = {}
        self.merged_by: str | None = None
        self.langs: dict[str, str] = {}
        self.key: bytes = b""
        self.access_of: Callable[[], Any] | None = None
        self.write_lock = asyncio.Lock()

    async def _access(self) -> Access | None:
        if self.access_of is None:
            return None
        with contained(_LOGGER, "Hauflo: who sees which page not known"):
            return await self.access_of()
        return None

    def _plain(self, current: Any, access: Access | None) -> Any:
        return (
            collapse_access(copy.deepcopy(current), access.guests if access else frozenset())
            if current is not None
            else None
        )

    async def async_load(self) -> None:
        data = await self.store.async_load()
        self.bases = {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
        meta = await self.meta_store.async_load()
        meta = meta if isinstance(meta, dict) else {}
        copies = meta.get("copies")
        self.copies = (
            {k: [x for x in v if isinstance(x, str)] for k, v in copies.items() if isinstance(v, list)}
            if isinstance(copies, dict)
            else {}
        )
        taken = meta.get("taken")
        self.taken_copies = {x for x in taken if isinstance(x, str)} if isinstance(taken, list) else set()
        written = meta.get("written")
        self.written = (
            {k: v for k, v in written.items() if isinstance(k, str) and isinstance(v, str)}
            if isinstance(written, dict)
            else {}
        )
        self.merged_by = meta.get("merged_by") if isinstance(meta.get("merged_by"), str) else None
        langs = meta.get("langs")
        self.langs = (
            {k: v[:5] for k, v in langs.items() if isinstance(k, str) and isinstance(v, str) and v}
            if isinstance(langs, dict)
            else {}
        )
        key = meta.get("key")
        if not (isinstance(key, str) and len(key) == 64):
            key = secrets.token_hex(32)
            await self._save_meta(key)
        self.key = bytes.fromhex(key)

    async def _save_meta(self, key: str | None = None) -> None:
        await self.meta_store.async_save(
            {
                "copies": self.copies,
                "taken": sorted(self.taken_copies),
                "written": self.written,
                "key": key or self.key.hex(),
                **({"merged_by": self.merged_by} if self.merged_by else {}),
                **({"langs": self.langs} if self.langs else {}),
            }
        )

    def unchanged(self, url_path: str, raw: Any) -> bool:
        """Whether HA's dashboard is exactly what the agent left there last, with nothing edited in HA since."""
        return raw is not None and self.written.get(url_path) == digest(raw)

    def manages(self, url_path: Any) -> bool:
        return isinstance(url_path, str) and url_path in self.bases

    def _dashboard(self, url_path: str) -> Any:
        return self.hass.data[LOVELACE_DATA].dashboards.get(url_path)

    async def _current(self, url_path: str) -> tuple[bool, Any]:
        dash = self._dashboard(url_path)
        if dash is None or getattr(dash, "mode", "storage") != "storage":
            return (False, None)
        try:
            return (True, await dash.async_load(False))
        except ConfigNotFound:
            return (True, None)

    async def _admin_ids(self) -> list[str]:
        try:
            users = await self.hass.auth.async_get_users()
        except Exception:
            _LOGGER.warning("Hauflo: not knowable: the marker stays (edit mode only)", exc_info=True)
            return []
        return sorted(u.id for u in users if u.is_admin and u.is_active and (not u.system_generated))

    async def _users(self) -> list[tuple[str, str]]:
        try:
            users = await self.hass.auth.async_get_users()
        except Exception:
            _LOGGER.warning("Hauflo: not knowable: the markers stay alone (edit mode only)", exc_info=True)
            return []
        return sorted(
            (u.id, u.name)
            for u in users
            if u.is_active and (not u.system_generated) and isinstance(u.name, str) and u.name
        )

    async def _expand(self, config: dict[str, Any]) -> Any:
        return expand_users(
            expand_admins(ensure_ids(copy.deepcopy(config)), await self._admin_ids()), await self._users()
        )
