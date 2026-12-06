"""The dashboard merge's error and the agent's own copies told by their url."""

from __future__ import annotations

from typing import Any

from .const import COPY_RE


class MergeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def is_copy(url: Any) -> bool:
    return isinstance(url, str) and bool(COPY_RE.search(url))
