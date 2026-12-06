"""How a pairing attempt ends and where the code form says it."""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from homeassistant.data_entry_flow import section
import voluptuous as vol

from .const import CONF_CODE, CONF_SERVER
from .flow_errors import BASE

ADVANCED = "advanced"
REASONS: dict[str, tuple[str, bool]] = {
    "bad_code_format": (CONF_CODE, False),
    "https_required": (BASE, True),
    "cannot_connect": (BASE, False),
    "own_server_unreachable": (BASE, True),
    "bad_certificate": (BASE, True),
    "invalid_code": (CONF_CODE, False),
    "code_expired": (CONF_CODE, False),
    "transfer_mismatch": (CONF_CODE, False),
    "too_many_attempts": (BASE, False),
    "server_unavailable": (BASE, False),
    "server_refused": (BASE, True),
    "not_hauflo": (BASE, True),
    "takeover_confirm": (BASE, False),
    "relink_confirm": (BASE, False),
    "transfer_ask": (BASE, False),
    "already_transferred": (BASE, False),
}
ENDS = ("transfer_recorded", "transfer_via_request")
_CONFLICT = {
    "pair_transfer": "transfer_ask",
    "pair_transfer_recorded": "transfer_recorded",
    "pair_transfer_request": "transfer_via_request",
    "pair_relink": "relink_confirm",
    "pair_already_transferred": "already_transferred",
}
TRY_ELSEWHERE = (
    "invalid_code",
    "cannot_connect",
    "server_unavailable",
    "server_refused",
    "not_hauflo",
    "bad_certificate",
)
_NOT_FOUND = {"pair_expired": "code_expired", "pair_transfer_mismatch": "transfer_mismatch"}
_CODE = re.compile("^(?:[A-Z]{2}-)?[A-Z0-9]{3}-[A-Z0-9]{3}-[A-Z0-9]{3}$")


def secure(server: str) -> bool:
    u = urlparse(server)
    if u.scheme == "https":
        return True
    if u.scheme != "http" or not u.hostname:
        return False
    host = u.hostname
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or "." not in host


def pair_code(typed: str) -> str:
    """«73s xey w4d», «73S XEY-W4D», «ru 73s xey w4d» → «73S-XEY-W4D» / «RU-73S-XEY-W4D» (integrator run 25: spaces inside were refused as a wrong code)."""
    chars = "".join(ch for ch in typed.upper() if ch.isascii() and ch.isalnum())
    if len(chars) == 9:
        return f"{chars[:3]}-{chars[3:6]}-{chars[6:]}"
    if len(chars) == 11 and chars[:2].isalpha():
        return f"{chars[:2]}-{chars[2:5]}-{chars[5:8]}-{chars[8:]}"
    return typed.strip().upper()


def well_formed(code: str) -> bool:
    """Nine characters, the region's two letters in front if any — anything else is refused before the network."""
    return bool(_CODE.match(code))


def answer(status: int, body: Any) -> tuple[str | None, dict[str, Any]]:
    """Hauflo's answer to a code → (reason or None for a paired agent, what the body said)."""
    said = body if isinstance(body, dict) else {}
    code = said.get("code")
    if status == 404:
        if not (isinstance(code, str) and code.startswith("pair_")):
            return ("not_hauflo", said)
        return (_NOT_FOUND.get(code, "invalid_code"), said)
    if status == 409:
        if code == "pair_takeover":
            return ("takeover_confirm", said)
        return (_CONFLICT.get(code, "not_hauflo") if isinstance(code, str) else "not_hauflo", said)
    if status == 429:
        return ("too_many_attempts", said)
    if status >= 500:
        return ("server_unavailable", said)
    if status >= 400:
        return ("server_refused", said)
    if not said.get("secret"):
        return ("not_hauflo", said)
    return (None, said)


def errors_of(reason: str | None) -> dict[str, str]:
    """The form's errors for a reason: on its own place, never on a field the form folds away."""
    if reason is None:
        return {}
    where, _about_server = REASONS.get(reason, (BASE, False))
    return {where: reason}


def code_schema(code: str, extra: dict[Any, Any], shown: str, reason: str | None) -> vol.Schema:
    """The code form: the code, the takeover box when asked, the server folded under «Дополнительно» — unfolded when the reason is about the address."""
    about_server = REASONS.get(reason or "", (BASE, False))[1]
    return vol.Schema(
        {
            vol.Required(CONF_CODE, **{"default": code} if code else {}): str,
            **extra,
            vol.Optional(ADVANCED): section(
                vol.Schema({vol.Optional(CONF_SERVER, default=shown): str}), {"collapsed": not about_server}
            ),
        }
    )
