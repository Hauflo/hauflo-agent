"""One entity_id check for the agent: HA valid_entity_id (never a regex of ours)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import valid_entity_id


class _EntityId:
    @staticmethod
    def match(value: Any) -> bool:
        return isinstance(value, str) and valid_entity_id(value)

    fullmatch = match


ENTITY_ID = _EntityId()
ENTITY_FRAG = "[a-z_]+\\.[a-z0-9_]+"
