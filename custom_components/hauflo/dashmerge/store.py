"""Reads, merges and saves the managed dashboards."""

from __future__ import annotations

from collections.abc import Callable
import copy
import logging
import secrets
from typing import Any

from homeassistant.util import dt as dt_util

from .. import order as block_order, own_change, site_lang, stock as stock_cards
from ..const import VERSION, site_ru
from ..guard import contained
from .access import expand_access
from .common import MergeError, is_copy
from .const import DEAD_LINK, MAX_COPIES, MAX_TAKEN_COPIES, MONTHS
from .plan import digest, plan_and_merge
from .store_pages import MergePages
from .tree import rekey
from .twins import drop_twins, twins, unpanel
from .write import write_dashboard

__all__ = ["DashboardMerge", "MergeError", "choice", "is_copy"]
_LOGGER = logging.getLogger(__name__)


class DashboardMerge(MergePages):
    """Bases per dashboard (the agent's own store), the copies it made, and the tunnel's dashboard commands."""

    async def plan(self, url_path: str, config: dict[str, Any]) -> dict[str, Any]:
        exists, current = await self._current(url_path)
        if not exists:
            return {"base": False, "exists": False}
        current = self._plain(current, await self._access())
        base = self.bases.get(url_path) if current is not None else None
        _, out = plan_and_merge(await self._expand(config), current, base, url_path=url_path)
        offers = (
            stock_cards.offers(current, stock_cards.hass_info(self.hass))
            if base is not None and current is not None
            else []
        )
        pairs = twins(current, config) if base is not None else []
        return {
            **out,
            "exists": True,
            **({"stock": offers[:200]} if offers else {}),
            **({"twins": pairs} if pairs else {}),
        }

    async def save(
        self,
        url_path: str,
        config: dict[str, Any],
        take: Any,
        restore: Any,
        replace: bool,
        title: str | None,
        local_ws: Callable[[list[dict[str, Any]]], Any],
        lang: str | None = None,
        stock: Any = (),
        drop: Any = (),
    ) -> dict[str, Any]:
        async with self.write_lock:
            return await self._save(url_path, config, take, restore, replace, title, local_ws, lang, stock, drop)

    async def _save(
        self,
        url_path: str,
        config: dict[str, Any],
        take: Any,
        restore: Any,
        replace: bool,
        title: str | None,
        local_ws: Callable[[list[dict[str, Any]]], Any],
        lang: str | None,
        stock: Any,
        drop: Any,
    ) -> dict[str, Any]:
        exists, raw = await self._current(url_path)
        if not exists:
            raise MergeError("not_found", "no such storage dashboard")
        lang = lang or self.langs.get(url_path)
        access = await self._access()
        current = self._plain(raw, access)
        base = self.bases.get(url_path) if current is not None else None
        new = await self._expand(config)
        new = rekey(new, unpanel(base, new) if base is not None else None)
        if base is None and current is not None and (not replace):
            raise MergeError("no_base", "the agent has no Hauflo version of this dashboard to merge against")
        src, made = (
            stock_cards.apply(current, list(stock), stock_cards.hass_info(self.hass))
            if base is not None and current is not None and stock
            else (current, 0)
        )
        src, dropped = drop_twins(src, new, list(drop)) if base is not None and src is not None and drop else (src, 0)
        merged, report = plan_and_merge(new, src, base, take, restore, url_path=url_path)
        if made:
            report["stock"] = made
        if dropped:
            report["twins"] = dropped
        if report.get("lost"):
            _LOGGER.warning(
                "Hauflo: dashboard %s not saved — %s of the integrator's items would be lost", url_path, report["lost"]
            )
            raise MergeError(
                "merge_lost_local", f"{report['lost']}\xa0of the integrator's own items would be lost; nothing saved"
            )
        if report.get("untouched"):
            _LOGGER.warning(
                "Hauflo: dashboard %s not saved — %s blocks outside the plan would change",
                url_path,
                report["untouched"],
            )
            raise MergeError(
                "merge_untouched_changed",
                f"{report['untouched']} blocks the plan doesn't change would change; nothing saved",
            )
        copy_url, pruned = (None, 0)
        if (
            current is not None
            and merged != current
            and (base is None or current != base)
            and (not self.unchanged(url_path, raw))
        ):
            if title is None:
                shown = getattr(self._dashboard(url_path), "config", None) or {}
                title = shown.get("title") if isinstance(shown.get("title"), str) else None
            copy_url, pruned = await self._copy(
                url_path, current, title, local_ws, lang, before_take=bool(report.get("taken"))
            )
        if (views := block_order.view_order(merged, await block_order.async_load(self.hass), url_path)) is not None:
            merged = {**merged, "views": views}
        out = expand_access(copy.deepcopy(merged), access, url_path)
        if out != raw:
            back = await write_dashboard(
                self.hass,
                url_path,
                out,
                ours=True,
                reason="deploy",
                written=self.written,
                dash=self._dashboard(url_path),
            )
            report["verify"] = "ok" if back == out else "mismatch"
            if back != out:
                _LOGGER.warning("Hauflo: dashboard %s reads back other than saved", url_path)
        else:
            self.written[url_path] = digest(raw)
        self.bases[url_path] = new
        if lang:
            self.langs[url_path] = lang
        self.merged_by = VERSION
        await self.store.async_save(self.bases)
        await self._save_meta()
        return {
            **report,
            "saved": out != raw,
            **({"copy": copy_url, "copy_reason": "upgrade" if base is None else "edited"} if copy_url else {}),
            **({"copies_removed": pruned} if pruned else {}),
        }

    def outdated(self) -> bool:
        """The dashboards were merged last by another version of the agent (or none recorded yet): `remerge` is due."""
        return self.merged_by != VERSION

    async def remerge(
        self, local_ws: Callable[[list[dict[str, Any]]], Any], locked: bool = False
    ) -> dict[str, dict[str, Any]]:
        """An updated agent merges every managed dashboard again by its own rules, with no deploy: the new version becomes the base of the next merge."""
        out: dict[str, dict[str, Any]] = {}
        failed = False
        for url_path in [u for u in self.bases if not is_copy(u)]:
            try:
                out[url_path] = await self._remerge_one(url_path, local_ws, locked)
            except Exception as err:
                failed = True
                _LOGGER.warning("Hauflo: dashboard %s not merged again after the update: %s", url_path, err)
                out[url_path] = {"outcome": "failed"}
        if not locked and (not failed):
            self.merged_by = VERSION
            await self._save_meta()
        return out

    async def _remerge_one(
        self, url_path: str, local_ws: Callable[[list[dict[str, Any]]], Any], locked: bool
    ) -> dict[str, Any]:
        async with self.write_lock:
            exists, raw = await self._current(url_path)
            base = self.bases.get(url_path)
            if not exists or not isinstance(raw, dict) or (not isinstance(base, dict)):
                return {"outcome": "skipped:no_dashboard"}
            access = await self._access()
            current = self._plain(raw, access)
            merged, report = plan_and_merge(copy.deepcopy(base), current, base, url_path=url_path)
            if report.get("lost") or report.get("untouched"):
                _LOGGER.warning(
                    "Hauflo: dashboard %s not merged again — %s of his items / %s blocks would change",
                    url_path,
                    report.get("lost"),
                    report.get("untouched"),
                )
                return {"outcome": "skipped:guard"}
            dead = [r for r in report.get("removed", []) if r.get("reason") == DEAD_LINK]
            if dead:
                plain, _ = plan_and_merge(copy.deepcopy(base), current, base)
                if plain != current:
                    _LOGGER.warning(
                        "Hauflo: dashboard %s not merged again — the merge would change more than the tiles to pages gone",
                        url_path,
                    )
                    return {"outcome": "skipped:other_changes"}
            else:
                merged = current
            if (views := block_order.view_order(merged, await block_order.async_load(self.hass), url_path)) is not None:
                merged = {**merged, "views": views}
            out = expand_access(copy.deepcopy(merged), access, url_path)
            if out == raw:
                return {"outcome": "same"}
            if locked:
                _LOGGER.info(
                    "Hauflo: dashboard %s would be merged again after the update — changes by Hauflo are switched off",
                    url_path,
                )
                return {"outcome": "skipped:locked"}
            copy_url = None
            if dead:
                shown = getattr(self._dashboard(url_path), "config", None) or {}
                title = shown.get("title") if isinstance(shown.get("title"), str) else None
                copy_url, _ = await self._copy(url_path, current, title, local_ws, self.langs.get(url_path))
            back = await write_dashboard(
                self.hass,
                url_path,
                out,
                ours=True,
                reason="update",
                written=self.written,
                dash=self._dashboard(url_path),
            )
            await self._save_meta()
            _LOGGER.info(
                "Hauflo: dashboard %s merged again after the update — %s tile(s) to pages gone removed, tabs reordered: %s",
                url_path,
                len(dead),
                views is not None,
            )
            return {
                "outcome": "saved",
                "removed": dead,
                "reordered": views is not None,
                "verify": "ok" if back == out else "mismatch",
                **({"copy": copy_url} if copy_url else {}),
            }

    async def _copy(
        self,
        url_path: str,
        config: Any,
        title: str | None,
        local_ws: Callable[[list[dict[str, Any]]], Any],
        lang: str | None = None,
        before_take: bool = False,
    ) -> tuple[str, int]:
        now = dt_util.now()
        prefix = f"{url_path[:40]}-copy-"
        ru = site_ru(str(lang)) if lang else site_lang.is_ru(self.hass)
        shown = now.strftime("%d.%m %H:%M") if ru else f"{now.day} {MONTHS[now.month - 1]} {now.strftime('%H:%M')}"
        name = f"{title or ('Панель' if ru else 'Dashboard')} ({('копия' if ru else 'copy')} {shown})"
        listed = await local_ws([{"type": "lovelace/dashboards/list"}])
        dashboards = listed[0] if listed and isinstance(listed[0], list) else []
        taken = {str(d.get("url_path")) for d in dashboards if isinstance(d, dict)}
        copy_url = f"{prefix}{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"
        while copy_url in taken:
            copy_url = f"{prefix}{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"
        await local_ws(
            [
                {
                    "type": "lovelace/dashboards/create",
                    "url_path": copy_url,
                    "title": name[:60],
                    "icon": "mdi:content-copy",
                    "show_in_sidebar": False,
                    "require_admin": True,
                    "mode": "storage",
                }
            ]
        )
        with own_change.own_write(self.hass, "dashboards", ("lovelace_updated", copy_url)):
            await local_ws([{"type": "lovelace/config/save", "url_path": copy_url, "config": config}])
        mine = [*self.copies.get(url_path, []), copy_url]
        if before_take:
            self.taken_copies.add(copy_url)
        plain = [u for u in mine if u not in self.taken_copies]
        marked = [u for u in mine if u in self.taken_copies]
        drop = set(plain[: max(0, len(plain) - MAX_COPIES)] + marked[: max(0, len(marked) - MAX_TAKEN_COPIES)])
        ids = {str(d.get("url_path")): d.get("id") for d in dashboards if isinstance(d, dict)}
        pruned = 0
        for old in [u for u in mine if u in drop]:
            mine.remove(old)
            self.taken_copies.discard(old)
            if ids.get(old):
                with contained(_LOGGER, "Hauflo: old dashboard copy %s not removed: %s", old, err=True):
                    await local_ws([{"type": "lovelace/dashboards/delete", "dashboard_id": ids[old]}])
                    pruned += 1
        self.copies[url_path] = mine
        await self._save_meta()
        return (copy_url, pruned)


def choice(v: Any) -> Any:
    """«all» (True) or a list of Hauflo ids — anything else is nothing chosen."""
    if v is True:
        return True
    if isinstance(v, list):
        return [x for x in v[:2000] if isinstance(x, str) and len(x) <= 256]
    return []
