"""The managed dashboards' pages outside a deploy: who sees them, their order, the cloud's read."""

from __future__ import annotations

from typing import Any

from .. import order as block_order
from .access import collapse_admins, collapse_users, expand_access, redact, views_of
from .common import MergeError, is_copy
from .plan import digest
from .store_core import MergeCore
from .write import write_dashboard


class MergePages(MergeCore):
    """The pages of the merged dashboards: a guest's access, the client's order of the tabs, the cloud's read."""

    def pages(self) -> list[str]:
        """Hauflo's dashboards whose pages may be given to a guest: the merged ones, never a copy."""
        return [u for u in self.bases if not is_copy(u)]

    async def apply_access(self) -> int:
        """Every merged dashboard's pages → the lists of who sees them now (a guest given / revoked / expired, a person added to HA)."""
        access = await self._access()
        saved = 0
        async with self.write_lock:
            for url_path in self.pages():
                exists, current = await self._current(url_path)
                if not exists or not isinstance(current, dict):
                    continue
                out = expand_access(self._plain(current, access), access, url_path)
                if out != current:
                    await write_dashboard(
                        self.hass,
                        url_path,
                        out,
                        ours=True,
                        reason="access",
                        written=self.written,
                        dash=self._dashboard(url_path),
                    )
                    saved += 1
            if saved:
                await self._save_meta()
        return saved

    async def page_list(self) -> list[dict[str, Any]]:
        """The pages a guest with a login may be given (guest.py): every page with a path of the merged dashboards, as the family sees them (collapse_access) — a page only for the administrators marked, a hidden one (`visible: false`) and a dashboard only for administrators (`require_admin`: HA refuses it to a guest) left out."""
        access = await self._access()
        admins = set(await self._admin_ids())
        out: list[dict[str, Any]] = []
        for url_path in self.pages():
            exists, current = await self._current(url_path)
            item = getattr(self._dashboard(url_path), "config", None) or {}
            if not exists or not isinstance(current, dict) or (not isinstance(item, dict)) or item.get("require_admin"):
                continue
            views = []
            for v in views_of(self._plain(current, access)):
                if (
                    not isinstance(v, dict)
                    or not isinstance(v.get("path"), str)
                    or (not v["path"])
                    or (v.get("visible") is False)
                ):
                    continue
                vis = v.get("visible")
                users = (
                    [
                        u
                        for u in (x.get("user") for x in vis if isinstance(x, dict))
                        if not (isinstance(u, str) and u.startswith("hauflo:"))
                    ]
                    if isinstance(vis, list)
                    else []
                )
                title = v.get("title") if isinstance(v.get("title"), str) and v.get("title") else v["path"]
                views.append(
                    {
                        "path": v["path"],
                        "title": title,
                        "admin": bool(users) and all(u in admins for u in users),
                        "sub": bool(v.get("subview")),
                    }
                )
            if views:
                title = item.get("title") if isinstance(item.get("title"), str) and item.get("title") else url_path
                out.append({"url_path": url_path, "title": title, "views": views})
        return out

    async def reorder_views(self, url_path: str, order: dict[str, list[str]]) -> bool:
        """The dashboard's views in the order of the client's tiles, written so the record of what the agent wrote stays true."""
        if not self.manages(url_path) or is_copy(url_path):
            return False
        async with self.write_lock:
            exists, raw = await self._current(url_path)
            if not exists or not isinstance(raw, dict):
                return False
            views = block_order.view_order(raw, order, url_path, self.bases.get(url_path))
            if views is None:
                return False
            out = {**raw, "views": views}
            await write_dashboard(
                self.hass,
                url_path,
                out,
                ours=True,
                reason="reorder",
                written=self.written,
                dash=self._dashboard(url_path),
            )
            await self._save_meta()
            return True

    async def record_written(self, url_path: str) -> bool:
        """The dashboard as it is in HA now is what the agent left there: the record of what it wrote follows a write made outside a deploy (stock.py «Заменить на Hauflo»), so the next deploy takes it for the agent's own and makes no hidden copy."""
        if not self.manages(url_path) or is_copy(url_path):
            return False
        exists, raw = await self._current(url_path)
        if not exists or raw is None:
            return False
        self.written[url_path] = digest(raw)
        await self._save_meta()
        return True

    async def read(self, url_path: str) -> Any:
        """`lovelace/config` of a dashboard the agent merges, as the cloud may see it (redact)."""
        exists, current = await self._current(url_path)
        if not exists:
            raise MergeError("not_found", "no such storage dashboard")
        if current is None:
            raise MergeError("config_not_found", "no config yet")
        plain = self._plain(current, await self._access())
        return collapse_users(
            collapse_admins(redact(plain, self.bases[url_path], self.key), await self._admin_ids()), await self._users()
        )
