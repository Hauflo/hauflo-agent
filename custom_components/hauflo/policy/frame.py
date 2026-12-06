"""What comes from Hauflo, read: JSON nested deeper than the parser goes is unreadable like any other broken JSON."""

from __future__ import annotations

import json
from typing import Any


def loads(text: str | bytes) -> Any:
    try:
        return json.loads(text)
    except RecursionError as err:
        raise ValueError("JSON nested too deep") from err
