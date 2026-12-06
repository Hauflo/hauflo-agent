"""HTTP view of the floor plan: Hauflo pushes it at Apply (POST, admin only, through the tunnel), the plan card reads it (GET, everyone but a guest)."""

from __future__ import annotations

from homeassistant.components.http import KEY_HASS, HomeAssistantView

from ..house import is_guest
from . import store

NO_STORE = "no-store"


def immutable() -> str:
    return f"private, max-age={store.limit('immutable_s')}, immutable"


class PlanView(HomeAssistantView):
    url = "/api/hauflo/plan"
    name = "api:hauflo:plan"
    requires_auth = True

    async def get(self, request):
        hass = request.app[KEY_HASS]
        user = request["hass_user"]
        if user is None or is_guest(hass, user):
            return self.json_message("not for a guest", 403)
        saved = await store.async_load(hass)
        floor = request.query.get("floor")
        card = saved["floors"].get(floor) if floor else None
        rev = saved["rev"]
        if card is not None and rev is not None and (request.query.get("rev") == rev):
            kept = {"Cache-Control": immutable(), "Vary": "Authorization"}
            return self.json({"rev": rev, "card": card}, headers=kept)
        return self.json({"rev": rev, "card": card}, headers={"Cache-Control": NO_STORE})

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        try:
            body = await request.json()
        except ValueError:
            return self.json_message("invalid JSON", 400)
        try:
            rev, floors = store.check_body(body)
            await request.app[KEY_HASS].async_add_executor_job(store.check_size, floors)
        except store.PlanError as err:
            return self.json_message(err.code, err.status)
        await store.async_save(request.app[KEY_HASS], rev, floors)
        return self.json({"rev": rev, "floors": sorted(floors)})
