"""Errors on a Home Assistant form go where the form shows them."""

from __future__ import annotations

import voluptuous as vol

BASE = "base"


def on_screen(errors: dict[str, str], schema: vol.Schema) -> dict[str, str]:
    """``errors`` as the form can show them: a key that isn't one of the form's own fields goes on top."""
    shown = {str(k) for k in schema.schema}
    out: dict[str, str] = {}
    for key, value in errors.items():
        out.setdefault(key if key in shown else BASE, value)
    return out
