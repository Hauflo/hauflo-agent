"""A rule's life with the family: an idea the integrator offers them, their answer, and after a while the review of how often it fired."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.core import Event

from .. import derived as dv
from ..const import DOMAIN
from ..derived import Invalid
from ..guard import contained
from ..house import may_edit
from .actions import clean_rule
from .const import IDEA_ACTION, LANGS, OFFER_ANSWERS, REVIEW_ACTION, REVIEW_ANSWERS
from .host import RulesHost
from .spec import C, client_locked

_LOGGER = logging.getLogger(__name__)
CLIENT, INTEGRATOR = ("client", "integrator")


def _now_texts(raw: Any) -> dict[str, str]:
    raw = raw if isinstance(raw, dict) else {}
    n = int(C("lifecycle", "text_len"))
    return {lang: raw[lang].strip()[:n] for lang in LANGS if isinstance(raw.get(lang), str) and raw[lang].strip()}


class RulesLifecycleMixin(RulesHost):
    """Ideas offered to the family and the reviews of rules after their first weeks."""

    ideas: dict[str, Any]

    def ideas_out(self) -> dict[str, Any]:
        return {"on": bool(self.ideas.get("on"))}

    async def set_ideas(self, raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict) or not isinstance(raw.get("on"), bool):
            raise Invalid("bad", "rules_bad_object")
        self.ideas = {"on": raw["on"]}
        await self._save()
        return self.ideas_out()

    def _family(self, rid: str) -> bool:
        return self.st(rid).get("asked") == CLIENT or self.rules[rid].get("owner") == CLIENT

    def review_out(self, rid: str) -> dict[str, Any] | None:
        """The review due now (or the last one answered): after review_days[n] days since made, while it is on."""
        st, days = (self.st(rid), list(C("lifecycle", "review_days")))
        if st.get("made") is None or not days:
            return None
        rv = st.get("review") or {}
        n = int(rv.get("n") or 0)
        step = days[min(n, len(days) - 1)]
        due = n < len(days) and self.rules[rid]["enabled"] and (dv.now() - st["made"] >= step * C("suggest", "day_s"))
        if not due and (not rv):
            return None
        return {
            "due": due,
            "days": step,
            "fires": int(st.get("fires") or 0),
            "family": self._family(rid),
            **{k: rv[k] for k in ("answer", "at", "by") if k in rv},
        }

    def lifecycle_out(self, rid: str) -> dict[str, Any]:
        st = self.st(rid)
        offer = st.get("offer")
        return {
            "made": st.get("made"),
            "fires": int(st.get("fires") or 0) if st.get("made") is not None else None,
            "asked": st.get("asked"),
            "offer": {k: offer[k] for k in ("at", "now", "answer", "answered_at", "by") if k in offer}
            if offer
            else None,
            "review": self.review_out(rid),
        }

    def _lc_fired(self, rid: str) -> None:
        st = self.st(rid)
        if st.get("made") is not None:
            st["fires"] = int(st.get("fires") or 0) + 1

    def _lc_saved(self, prev: dict[str, Any]) -> dict[str, Any]:
        return {"made": dv.now(), "fires": 0, "review": None, "asked": prev.get("asked"), "offer": prev.get("offer")}

    def offer_pending(self, rid: str) -> bool:
        offer = self.st(rid).get("offer")
        return bool(offer) and (not offer.get("answer"))

    def _lc_enabled(self, rid: str, on: bool) -> None:
        if on and self.offer_pending(rid):
            self.st(rid)["offer"].update(answer="taken", answered_at=dv.now(), by=INTEGRATOR)
            self._lc_dismiss(rid, IDEA_ACTION)

    async def offer(self, raw: Any, now: Any, *, user_id: str | None, tunnel: bool = False) -> dict[str, Any]:
        """Saves the rule switched off, shown to the family with its switch, and asks them (a push, the panel card)."""
        if not self.ideas.get("on"):
            raise Invalid("not_allowed", "rules_ideas_off")
        if not isinstance(raw, dict):
            raise Invalid("bad", "rules_bad_object")
        rule = {**raw, "enabled": False, "client": {**(raw.get("client") or {}), "visible": True, "toggle": True}}
        if client_locked(clean_rule(rule, self._env(False))):
            raise Invalid("not_allowed", "rules_offer_locked")
        out = await self.save(rule, client=False, user_id=user_id, tunnel=tunnel)
        rid = out["id"]
        self.st(rid)["offer"] = {"at": dv.now(), "now": _now_texts(now), "sent": []}
        self._log(rid, "offer")
        await self._offer_send(self.rules[rid])
        await self._save()
        return self.rule_out(rid, True, tunnel)

    async def answer_offer(self, rid: str, what: Any, by: str, tunnel: bool = False) -> dict[str, Any]:
        """«Включить» switches the rule on as the family's own idea; «Не надо» keeps it off and out of their sight."""
        if what not in OFFER_ANSWERS or not self.offer_pending(rid):
            raise Invalid("bad", "rules_no_offer")
        st, rule = (self.st(rid), self.rules[rid])
        st["offer"].update(answer=what, answered_at=dv.now(), by=by)
        self._log(rid, f"offer_{what}", result=by)
        self._lc_dismiss(rid, IDEA_ACTION)
        if what == "yes":
            st.update(asked=CLIENT, made=dv.now(), fires=0, review=None)
            return await self.set_enabled(rid, True, tunnel)
        rule["client"] = {**rule["client"], "visible": False}
        await self._save()
        self._refresh(rid)
        return self.rule_out(rid, True, tunnel)

    async def _offer_send(self, rule: dict[str, Any]) -> None:
        rid, ru = (rule["id"], self.ru)
        offer = self.st(rid)["offer"]
        now = (offer.get("now") or {}).get(LANGS[0] if ru else LANGS[1]) or ""
        message = self.say("rules_offer_message", ru, name=self.display_name(rule, ru), now=now).strip()
        offer["sent"] = [*offer.get("sent", []), dv.now()]
        self._log(rid, "offer_sent")
        await self._lc_ask(
            rid,
            IDEA_ACTION,
            self.say("rules_offer_title", ru),
            message,
            [(a, f"rules_offer_{a}") for a in OFFER_ANSWERS],
        )

    async def answer_review(self, rid: str, what: Any, by: str, tunnel: bool = False) -> dict[str, Any]:
        """«Оставить» — the next review later (if the canon has one); «Выключить» — off; «Поправить» — the integrator is asked to change it (a line in his queue)."""
        rv = self.review_out(rid)
        if what not in REVIEW_ANSWERS or rv is None or (not rv["due"]):
            raise Invalid("bad", "rules_no_review")
        if by == CLIENT and (not rv["family"]):
            raise Invalid("not_allowed", "rules_review_not_allowed")
        st = self.st(rid)
        n = int((st.get("review") or {}).get("n") or 0)
        last = len(C("lifecycle", "review_days"))
        st["review"] = {"n": n + 1 if what == "keep" else last, "answer": what, "at": dv.now(), "by": by}
        self._log(rid, f"review_{what}", result=by)
        self._lc_dismiss(rid, REVIEW_ACTION)
        if what == "off":
            return await self.set_enabled(rid, False, tunnel)
        await self._save()
        self._refresh(rid)
        return self.rule_out(rid, True, tunnel)

    async def _review_send(self, rule: dict[str, Any], rv: dict[str, Any]) -> None:
        rid, ru = (rule["id"], self.ru)
        message = self.say("rules_review_message", ru, name=self.display_name(rule, ru), days=rv["days"], n=rv["fires"])
        self.st(rid)["review_sent"] = rv["days"]
        self._log(rid, "review_sent")
        await self._lc_ask(
            rid,
            REVIEW_ACTION,
            self.say("rules_review_title", ru),
            message,
            [(a, f"rules_review_{a}") for a in REVIEW_ANSWERS],
        )

    async def _lifecycle_due(self, rid: str) -> None:
        rule = self.rules.get(rid)
        if rule is None or self._quiet(rule):
            return
        st, t, day = (self.st(rid), dv.now(), C("suggest", "day_s"))
        if self.offer_pending(rid) and self.ideas.get("on"):
            sent = st["offer"].get("sent") or []
            if len(sent) <= C("lifecycle", "offer_repeats") and (
                not sent or t - sent[-1] >= C("lifecycle", "offer_repeat_days") * day
            ):
                await self._offer_send(rule)
                self._save_soon()
        rv = self.review_out(rid)
        if rv and rv["due"] and rv["family"] and (st.get("review_sent") != rv["days"]):
            await self._review_send(rule, rv)
            self._save_soon()

    def _lc_gone(self, rid: str) -> None:
        for kind in (IDEA_ACTION, REVIEW_ACTION):
            self._lc_dismiss(rid, kind)

    def _lc_tag(self, rid: str, kind: str) -> str:
        return f"{DOMAIN}_rule_{('idea' if kind == IDEA_ACTION else 'review')}_{rid}"

    def _lc_dismiss(self, rid: str, kind: str) -> None:
        persistent_notification.async_dismiss(self.hass, self._lc_tag(rid, kind))

    async def _lc_ask(self, rid: str, kind: str, title: str, message: str, buttons: list[tuple[str, str]]) -> None:
        if self.ask is None:
            return
        acts = [{"action": f"{kind}|{rid}|{a}", "title": self.say(key, self.ru)} for a, key in buttons]
        with contained(_LOGGER, "Hauflo rule %s: question not sent: %s", rid, err=True):
            await self.ask(title, message, acts, self._lc_tag(rid, kind))

    async def _lc_action(self, action: str, event: Event) -> bool:
        kind, _, rest = action.partition("|")
        if kind not in (IDEA_ACTION, REVIEW_ACTION):
            return False
        rid, _, what = rest.partition("|")
        user = await self.hass.auth.async_get_user(event.context.user_id) if event.context.user_id else None
        if rid not in self.rules or not await may_edit(self.hass, user):
            return True
        with contained(_LOGGER, "Hauflo rule %s: answer not taken: %s", rid, expect=Invalid, err=True):
            if kind == IDEA_ACTION:
                await self.answer_offer(rid, what, CLIENT)
            else:
                await self.answer_review(rid, what, CLIENT)
        return True
