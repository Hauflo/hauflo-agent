"""The `automation:` / `script:` / `scene:` lines of configuration.yaml that HA's own editors need."""

from __future__ import annotations

import contextlib
import logging
import os
import re
from typing import Any

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.check_config import async_check_ha_config_file

_LOGGER = logging.getLogger(__name__)
FEATURE = "ha_includes"
CONFIG = "configuration.yaml"
FILES = {
    "automation": ("automations.yaml", "[]\n"),
    "script": ("scripts.yaml", "{}\n"),
    "scene": ("scenes.yaml", "[]\n"),
}
LINES = {d: f"{d}: !include {f}" for d, (f, _) in FILES.items()}
NOTE = "# Added by Hauflo: the files Home Assistant's own editors write"
OK, MISSING, OTHER = ("ok", "missing", "other")


def _key(domain: str) -> re.Pattern[str]:
    return re.compile(f"^{domain}(\\s+[^:#\\s][^:#]*)?\\s*:(.*)$")


def status(text: str | None) -> dict[str, str]:
    """Per domain: «ok» — the editors' include is there; «missing» — no top-level key at all (a line can be appended); «other» — configured some other way (or no configuration.yaml): only by hand."""
    out: dict[str, str] = {}
    lines = (text or "").splitlines()
    for domain, (file, _) in FILES.items():
        keys = [m for m in (_key(domain).match(x) for x in lines) if m]
        if text is None:
            out[domain] = OTHER
        elif not keys:
            out[domain] = MISSING
        elif any(not m.group(1) and m.group(2).split("#")[0].strip() == f"!include {file}" for m in keys):
            out[domain] = OK
        else:
            out[domain] = OTHER
    return out


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _write(path: str, text: str) -> None:
    tmp = f"{path}.hauflo-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def append(config_dir: str, domains: list[str]) -> tuple[str, list[str], list[str]]:
    """Appends the lines, creates the absent files; returns (the file as it was, the lines added, the files created)."""
    path = os.path.join(config_dir, CONFIG)
    was = _read(path) or ""
    lines = [LINES[d] for d in domains]
    created: list[str] = []
    for d in domains:
        file, empty = FILES[d]
        target = os.path.join(config_dir, file)
        if not os.path.exists(target):
            _write(target, empty)
            created.append(file)
    tail = "" if not was or was.endswith("\n") else "\n"
    _write(path, f"{was}{tail}\n{NOTE}\n" + "\n".join(lines) + "\n")
    return (was, lines, created)


def undo(config_dir: str, was: str, created: list[str]) -> None:
    _write(os.path.join(config_dir, CONFIG), was)
    for file in created:
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(config_dir, file))


async def fix(hass: HomeAssistant, domains: list[str], restart_present: bool = False) -> dict[str, Any]:
    """The whole change; `restart` in the answer — HA is being restarted (after a green check only)."""
    config_dir = hass.config.config_dir
    text = await hass.async_add_executor_job(_read, os.path.join(config_dir, CONFIG))
    st = status(text)
    other = [d for d in domains if st[d] == OTHER]
    if other:
        return {"code": "manual", "lines": [LINES[d] for d in other], "status": st}
    todo = [d for d in domains if st[d] == MISSING]
    if not todo and (not restart_present):
        return {"added": [], "created": [], "restart": False, "status": st}
    was, lines, created = await hass.async_add_executor_job(append, config_dir, todo) if todo else ("", [], [])
    try:
        res = await async_check_ha_config_file(hass)
        errors = [str(e.message) for e in res.errors]
    except Exception as err:
        errors = [str(err)]
    if errors:
        if todo:
            await hass.async_add_executor_job(undo, config_dir, was, created)
        _LOGGER.warning("Hauflo: configuration check failed after adding %s, put back: %s", lines, errors[0])
        return {"code": "check_failed", "error": errors[0][:300], "lines": lines or [LINES[d] for d in domains]}
    _LOGGER.info("Hauflo: configuration.yaml lines %s; restarting Home Assistant", ", ".join(lines) or "present")
    hass.async_create_background_task(
        hass.services.async_call("homeassistant", "restart"), "hauflo ha_includes restart"
    )
    return {"added": lines, "created": created, "restart": True}


class IncludesView(HomeAssistantView):
    url = "/api/hauflo/ha_includes"
    name = "api:hauflo:ha_includes"
    requires_auth = True

    async def get(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        hass: HomeAssistant = request.app[KEY_HASS]
        text = await hass.async_add_executor_job(_read, hass.config.path(CONFIG))
        return self.json({"feature": FEATURE, "domains": status(text), "lines": LINES})

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json_message("admin only", 403)
        try:
            body = await request.json()
        except ValueError:
            return self.json_message("invalid JSON", 400)
        domains = body.get("domains") if isinstance(body, dict) else None
        if not isinstance(domains, list) or not domains or any(d not in FILES for d in domains):
            return self.json({"code": "bad_domains"}, 400)
        if body.get("confirm") is not True:
            return self.json({"code": "confirm_required"}, 400)
        out = await fix(request.app[KEY_HASS], list(dict.fromkeys(domains)), body.get("restart_present") is True)
        return self.json(out)
