"""Hauflo agent setup: the integrator types the pairing code from Hauflo (project → «Агент Hauflo»)."""

from __future__ import annotations

import functools
from typing import Any

import aiohttp
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig
import voluptuous as vol

from . import pairing, ranges, servers
from .const import CONF_CODE, CONF_CONFIRM_TAKEOVER, CONF_RANGES, CONF_SECRET, CONF_SERVER, DATA_UNLINKED, DOMAIN
from .entry import hooks as entry_hooks
from .flow_errors import on_screen
from .link.common import good_hosts
from .listtext import list_text
from .options_flow import HaufloOptionsFlow
from .preload import async_preload
from .tuning import tuning

connect_timeout = functools.cache(lambda: tuning()["link"]["connect_timeout_s"])
pair_timeout = functools.cache(lambda: tuning()["link"]["pair_timeout_s"])
PRIVACY_PATH = "/legal/privacy"
ASKS_CONFIRM = ("takeover_confirm", "relink_confirm")


class HaufloConfigFlow(ConfigFlow, domain=DOMAIN):
    """One Hauflo agent per Home Assistant."""

    VERSION = 1
    _takeover = False
    _relink_project = ""
    _typed_code = ""
    _transfer_company = ""
    _transfer: tuple[str, str, str | None] | None = None
    _tried = ""

    @staticmethod
    def _server_for(code: str, typed: str) -> str:
        region = code.split("-", 1)[0]
        typed = typed.strip().rstrip("/")
        if (typed == "" or servers.ours(typed)) and region in servers.region_servers():
            return servers.region_servers()[region]
        return typed

    @staticmethod
    def _plan_b(code: str, server: str, reason: str | None) -> bool:
        return (
            server == servers.default_server()
            and code.split("-", 1)[0] not in servers.region_servers()
            and (reason in pairing.TRY_ELSEWHERE)
        )

    async def _pair(
        self, server: str, code: str, previous: str | None = None, confirm: bool = False, transfer: bool = False
    ) -> tuple[dict[str, Any] | None, str | None]:
        self._tried = server
        if not pairing.well_formed(code):
            return (None, "bad_code_format")
        if not pairing.secure(server):
            return (None, "https_required")
        session = async_get_clientsession(self.hass)
        payload = {
            "code": code,
            **({"previous": previous} if previous else {}),
            **({"confirmTakeover": True} if confirm else {}),
            **({"confirmTransfer": True} if transfer else {}),
        }

        async def at(host: str) -> tuple[dict[str, Any] | None, str | None]:
            timeout = aiohttp.ClientTimeout(total=pair_timeout(), sock_connect=connect_timeout())
            async with session.post(f"{host}/api/agent/pair", json=payload, timeout=timeout) as res:
                try:
                    body = await res.json(content_type=None)
                except ValueError:
                    body = None
                return self._pair_answer(res.status, body)

        try:
            _host, answer = await servers.first_answer(
                servers.same_region(server, (good := good_hosts(self.hass))), at, good
            )
        except aiohttp.ClientSSLError:
            return (None, "bad_certificate")
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError):
            return (None, "cannot_connect" if servers.ours(server) else "own_server_unreachable")
        return answer

    def _pair_answer(self, status: int, body: Any) -> tuple[dict[str, Any] | None, str | None]:
        reason, said = pairing.answer(status, body)
        if reason in ("transfer_ask", "transfer_recorded"):
            self._transfer_company = str(said.get("company") or "")[:120]
        if reason == "relink_confirm":
            self._relink_project = str(said.get("project") or "")[:120]
        return (said if reason is None else None, reason)

    def _asked(self) -> dict[str, str]:
        hosts = servers.region_servers()
        return {
            "project": self._relink_project or "—",
            "server": self._tried or "—",
            "privacy_eu": f"{hosts['EU']}{PRIVACY_PATH}",
            "privacy_ru": f"{hosts['RU']}{PRIVACY_PATH}",
        }

    def _form(self, step_id: str, server: str, reason: str | None) -> ConfigFlowResult:
        extra: dict[Any, Any] = {}
        if self._takeover:
            extra[vol.Optional(CONF_CONFIRM_TAKEOVER, default=False)] = bool
        shown = "" if servers.ours(server) else server
        schema = pairing.code_schema(self._typed_code, extra, shown, reason)
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            description_placeholders=self._asked(),
            errors=on_screen(pairing.errors_of(reason), schema),
        )

    async def _code_step(
        self, user_input: dict[str, Any] | None, server: str | None, entry: Any = None
    ) -> tuple[dict[str, Any] | None, str, str | None]:
        await async_preload(self.hass)
        server = server or servers.default_server()
        reason: str | None = None
        if user_input is not None:
            code = pairing.pair_code(user_input[CONF_CODE])
            confirm = user_input.get(CONF_CONFIRM_TAKEOVER) is True
            self._typed_code = user_input[CONF_CODE]
            typed = (user_input.get("advanced") or {}).get(CONF_SERVER, server)
            typed = str(typed or "").strip().rstrip("/")
            server = self._server_for(code, typed) or server
            previous = (
                entry.data.get(CONF_SECRET) if entry is not None and entry.data.get(CONF_SERVER) == server else None
            )
            body, reason = await self._pair(server, code, previous, confirm)
            self._takeover = reason in ASKS_CONFIRM
            if reason == "transfer_ask":
                self._transfer = (server, code, previous)
            if body is None and self._plan_b(code, server, reason):
                prev_b = (
                    entry.data.get(CONF_SECRET)
                    if entry is not None and entry.data.get(CONF_SERVER) == servers.pair_fallback_server()
                    else None
                )
                first_tried = self._tried
                body_b, reason_b = await self._pair(servers.pair_fallback_server(), code, prev_b, confirm)
                if body_b is not None:
                    return (body_b, servers.pair_fallback_server(), None)
                if (
                    reason_b in (*ASKS_CONFIRM, "transfer_ask", *pairing.ENDS)
                    or pairing.REASONS.get(reason_b or "", ("", False))[0] == CONF_CODE
                ):
                    reason = reason_b
                    self._takeover = reason in ASKS_CONFIRM
                    if reason == "transfer_ask":
                        self._transfer = (servers.pair_fallback_server(), code, prev_b)
                else:
                    self._tried = first_tried
            if body is not None:
                return (body, server, None)
        return (None, server, reason)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        body, server, reason = await self._code_step(user_input, None)
        if body is not None:
            self._paired = (body, server)
            return await self.async_step_ranges()
        if (done := self._transfer_end(reason)) is not None:
            return done
        return self._form("user", server, reason)

    async def async_step_ranges(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Which group addresses Hauflo may send to, confirmed here in the house and not by the cloud."""
        body, server = self._paired
        proposed = list_text(ranges.parse_ranges(body.get("addresses") or body.get("ranges")))
        if user_input is not None:
            typed = ranges.parse_ranges(user_input.get(CONF_RANGES, ""))
            return self.async_create_entry(
                title=f"Hauflo — {body.get('project', '')}",
                data={CONF_SERVER: server, CONF_SECRET: body["secret"]},
                options={CONF_RANGES: typed},
            )
        return self.async_show_form(
            step_id="ranges",
            data_schema=vol.Schema(
                {vol.Optional(CONF_RANGES, default=proposed): TextSelector(TextSelectorConfig(multiline=True))}
            ),
            description_placeholders={
                "project": str(body.get("project", "")),
                "ranges": ranges.describe(proposed) or "—",
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HaufloOptionsFlow()

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Linked to another project, or again after an unlink: a new code updates this entry (its HA user stays)."""
        entry = self._get_reconfigure_entry()
        body, server, reason = await self._code_step(user_input, entry.data.get(CONF_SERVER), entry)
        if body is not None:
            return await self._relinked(entry, body, server)
        if reason == "transfer_ask":
            return await self.async_step_transfer()
        if (done := self._transfer_end(reason)) is not None:
            return done
        return self._form("reconfigure", server, reason)

    async def _relinked(self, entry: ConfigEntry, body: dict[str, Any], server: str) -> ConfigFlowResult:
        self._paired = (body, server)
        self._entry = entry
        if not ranges.parse_ranges(body.get("addresses") or body.get("ranges")):
            return self._finish_relink(None)
        return await self.async_step_relink_ranges()

    def _finish_relink(self, allowed: list[str] | None) -> ConfigFlowResult:
        body, server = self._paired
        self.hass.data.pop(DATA_UNLINKED, None)
        if allowed is not None:
            ranges.reset(self.hass)
        entry = self._entry
        result = self.async_update_and_abort(
            entry,
            title=f"Hauflo — {body.get('project', '')}",
            data_updates={CONF_SERVER: server, CONF_SECRET: body["secret"]},
            **{"options": {**entry.options, CONF_RANGES: allowed}} if allowed is not None else {},
        )
        agent = getattr(entry, "runtime_data", None) if entry.state is ConfigEntryState.LOADED else None
        if agent is None or not entry.update_listeners or (not entry_hooks.relinked(agent, entry.data)):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return result

    async def async_step_relink_ranges(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The new project's addresses, prefilled, and what goes of the old allowed list — said, never kept silently."""
        body, _server = self._paired
        proposed = ranges.parse_ranges(body.get("addresses") or body.get("ranges"))
        if user_input is not None:
            return self._finish_relink(ranges.parse_ranges(user_input.get(CONF_RANGES, "")))
        old = [str(r) for r in self._entry.options.get(CONF_RANGES) or []]
        want = ranges.expand(proposed)
        removed = [r for r in ranges.parse_ranges(old) if not ranges.expand([r]) & want]
        text = list_text(proposed)
        return self.async_show_form(
            step_id="relink_ranges",
            data_schema=vol.Schema(
                {vol.Optional(CONF_RANGES, default=text): TextSelector(TextSelectorConfig(multiline=True))}
            ),
            description_placeholders={
                "project": str(body.get("project", "")),
                "ranges": ranges.describe(proposed) or "—",
                "removed": ranges.describe(removed) or "—",
            },
        )

    def _transfer_end(self, reason: str | None) -> ConfigFlowResult | None:
        if reason == "transfer_recorded":
            return self.async_abort(
                reason="transfer_recorded", description_placeholders={"company": self._transfer_company or "—"}
            )
        if reason == "transfer_via_request":
            return self.async_abort(reason="transfer_via_request")
        return None

    async def async_step_transfer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The plain question to the householder: does it confirm this company's request to take the home's service over?"""
        return self.async_show_menu(
            step_id="transfer",
            menu_options=["transfer_yes", "transfer_no"],
            description_placeholders={"company": self._transfer_company or "—"},
        )

    async def async_step_transfer_yes(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        reauth = self.source == SOURCE_REAUTH
        entry = self._get_reauth_entry() if reauth else self._get_reconfigure_entry()
        if self._transfer is None:
            return self.async_abort(reason="transfer_declined")
        server, code, previous = self._transfer
        body, reason = await self._pair(server, code, previous, confirm=True, transfer=True)
        if body is not None:
            return await self._relinked(entry, body, server)
        if (done := self._transfer_end(reason)) is not None:
            return done
        self._takeover = False
        return self._form("reauth_confirm" if reauth else "reconfigure", server, reason or "cannot_connect")

    async def async_step_transfer_no(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_abort(reason="transfer_declined")

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Hauflo no longer knows this agent (unlinked, project deleted): HA's own «re-configure» with a new code."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        body, server, reason = await self._code_step(user_input, entry.data.get(CONF_SERVER), entry)
        if body is not None:
            return await self._relinked(entry, body, server)
        if reason == "transfer_ask":
            return await self.async_step_transfer()
        if (done := self._transfer_end(reason)) is not None:
            return done
        return self._form("reauth_confirm", server, reason)
