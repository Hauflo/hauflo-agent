"""The journal through the tunnel (tunnel.json): the cloud reads the rows and hands over the object's device names."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.http import HomeAssistantView
from homeassistant.util import dt as dt_util

from .engine import Journal


class ActionsView(HomeAssistantView):
    url = "/api/hauflo/actions"
    name = "api:hauflo:actions"
    requires_auth = True

    def __init__(self, journal: Callable[[], Journal | None]) -> None:
        self.journal = journal

    async def get(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        if (j := self.journal()) is None:
            return self.json_message("not loaded", 503)
        q = request.query
        after = q.get("after", "")
        since = q.get("since", "")
        at = dt_util.parse_datetime(since) if since else None
        if (after and (not after.isdigit())) or (since and at is None):
            return self.json_message("after: a number, since: ISO", 400)
        since = dt_util.as_utc(at).isoformat() if at is not None else ""
        limit = int(q["limit"]) if q.get("limit", "").isdigit() else None
        return self.json(
            {"epoch": j.data["epoch"], "rows": j.rows(int(after) if after else None, since or None, limit)}
        )

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        if (j := self.journal()) is None:
            return self.json_message("not loaded", 503)
        try:
            body: Any = await request.json()
        except ValueError:
            return self.json_message("JSON", 400)
        if not isinstance(body, dict) or not j.set_devices(body.get("devices")):
            return self.json_message("devices: {ia: {name, place}}", 400)
        return self.json({"ok": True, **j.summary()})
