"""The wire to Hauflo, one place for it (classes 47 and 34): a frame's text, a big message in parts and put together again, an answer kept for a request Hauflo resends after a drop."""

from __future__ import annotations

from collections import OrderedDict
import functools
import itertools
import json
import logging
import secrets
import time
from typing import Any

from homeassistant.core import HomeAssistant

from ..policy.frame import loads as frame_loads
from ..tuning import tuning

_LOGGER = logging.getLogger(__name__)
FEATURES = ("parts", "resume")
REQUESTS = ("http", "guest")
BOOT = secrets.token_hex(8)
canon = functools.cache(lambda: tuning()["link"]["wire"])


def frame_max() -> int:
    return canon()["frameMaxBytes"]


def big_frame() -> int:
    return canon()["bigFrameBytes"]


def ha_message_max() -> int:
    """One message of this HA's own websocket (a relayed channel, the dashboard merge): the cloud's direct link takes the same (backend/src/ha/link/client.ts)."""
    return canon()["haMessageMaxBytes"]


class FrameTooBig(ValueError):
    """Over the frame limit and the cloud takes no parts: this frame only fails, never the link."""


def dumps(obj: Any) -> str:
    """JSON for the wire: UTF-8 as is — ensure_ascii made a Cyrillic name three times longer."""
    return json.dumps(obj, ensure_ascii=False)


def split(text: str, size: int) -> list[str]:
    """The text in pieces of at most `size` UTF-8 bytes, never cut inside a character."""
    raw, out, at = (text.encode(), [], 0)
    while at < len(raw):
        cut = min(at + size, len(raw))
        while cut < len(raw) and cut > at and (raw[cut] & 192 == 128):
            cut -= 1
        out.append(raw[at:cut].decode())
        at = cut
    return out


class Parts:
    """Messages being put together from their parts: a few at a time, each up to messageMaxBytes, dropped after partsTtlS."""

    def __init__(self) -> None:
        self.open: dict[str, tuple[float, int, list[str], int]] = {}

    def add(self, f: dict[str, Any]) -> str | None:
        c, now = (canon(), time.monotonic())
        self.open = {k: v for k, v in self.open.items() if now - v[0] < c["partsTtlS"]}
        pid, i, n, d = (f.get("pid"), f.get("i"), f.get("n"), f.get("d"))
        if (
            not (isinstance(pid, str) and isinstance(d, str) and (type(i) is int) and (type(n) is int) and (0 <= i < n))
            or n * c["partBytes"] > c["messageMaxBytes"]
        ):
            if isinstance(pid, str):
                self.open.pop(pid, None)
            raise ValueError("a bad part")
        if i == 0:
            if len(self.open) >= c["partsOpenMax"]:
                raise ValueError("too many messages in parts")
            self.open[pid] = (now, n, [], 0)
        started, want, got, size = self.open.pop(pid, (0.0, -1, [], 0))
        size += len(d.encode())
        if want != n or len(got) != i or size > c["messageMaxBytes"]:
            raise ValueError("a part out of order")
        got.append(d)
        if i + 1 == n:
            return "".join(got)
        self.open[pid] = (started, n, got, size)
        return None


class Wire:
    """One agent's wire: what the cloud of this link takes (its «welcome»), the parts coming in, the answers kept."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.parts_in = Parts()
        self.peer_parts = self.peer_resume = False
        self._pid = itertools.count(1)
        self.running: set[Any] = set()
        self.answers: OrderedDict[Any, tuple[float, str | None]] = OrderedDict()

    def peer(self, welcome: dict[str, Any]) -> None:
        self.peer_parts = welcome.get("parts") is True
        self.peer_resume = welcome.get("resume") is True

    def reset(self) -> None:
        """The link is gone: its parts and its cloud's word go; the answers stay for the next link's resend."""
        self.parts_in = Parts()
        self.peer_parts = self.peer_resume = False

    async def send(self, ws: Any, frame: dict[str, Any]) -> None:
        text = dumps(frame)
        self._keep(frame, text)
        if not ws or ws.closed:
            return
        try:
            for piece in self.pieces(text):
                await ws.send_str(piece)
        except FrameTooBig:
            if frame.get("t") not in {f"{t}_res" for t in REQUESTS}:
                raise
            _LOGGER.warning("Hauflo: the answer to %s is over the link's limit", frame.get("id"))
            await ws.send_str(dumps({**frame, "status": 502, "body": dumps({"code": "too_big"})}))

    def pieces(self, text: str) -> list[str]:
        """The frames that carry one text: itself, or its parts when it's over partBytes and the cloud takes them."""
        c, size = (canon(), len(text.encode()))
        if size <= c["partBytes"] or not self.peer_parts:
            if size > c["frameMaxBytes"]:
                raise FrameTooBig(f"{size} bytes")
            return [text]
        pid, parts = (f"a{next(self._pid)}", split(text, c["partBytes"]))
        return [dumps({"t": "part", "pid": pid, "i": i, "n": len(parts), "d": d}) for i, d in enumerate(parts)]

    async def read(self, ws: Any, data: str) -> Any:
        """A frame from Hauflo, None when there is nothing to do yet (a part; a resent request already being answered)."""
        f = await self._loads(data)
        if isinstance(f, dict) and f.get("t") == "part":
            if (whole := self.parts_in.add(f)) is None:
                return None
            f = await self._loads(whole)
        if not (self.peer_resume and isinstance(f, dict) and (f.get("t") in REQUESTS)):
            return f
        rid = f.get("id")
        if rid in self.running:
            return None
        if rid in self.answers:
            _at, text = self.answers[rid]
            lost = {"t": f"{f['t']}_res", "id": rid, "status": 502, "body": dumps({"code": "answer_lost"})}
            if ws and (not ws.closed):
                for piece in self.pieces(text or dumps(lost)):
                    await ws.send_str(piece)
            return None
        self.running.add(rid)
        return f

    async def _loads(self, data: str) -> Any:
        if len(data) > big_frame():
            return await self.hass.async_add_executor_job(frame_loads, data)
        return frame_loads(data)

    def _keep(self, frame: dict[str, Any], text: str) -> None:
        if frame.get("t") not in {f"{t}_res" for t in REQUESTS} or (rid := frame.get("id")) not in self.running:
            return
        c, now = (canon(), time.monotonic())
        self.running.discard(rid)
        self.answers[rid] = (now, text if len(text.encode()) <= c["resumeAnswerBytesMax"] else None)
        while self.answers and (
            len(self.answers) > c["resumeIdsMax"] or now - next(iter(self.answers.values()))[0] > c["resumeTtlS"]
        ):
            self.answers.popitem(last=False)
        for n, k in enumerate(reversed(self.answers)):
            if n < c["resumeAnswersMax"]:
                continue
            at, body = self.answers[k]
            if body is None:
                break
            self.answers[k] = (at, None)
