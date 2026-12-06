"""The «Hauflo» label and its kind labels on exactly Hauflo's entities, in the house's language."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, label_registry as lr, translation
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import slugify

from . import own_change, site_lang
from .const import DOMAIN, MONITOR_LABEL, MONITOR_LABEL_EN, MONITOR_LABELS
from .langs import EN, RU, SITE_LANGS as LANGS, lang_code
from .ownership_kinds import kind_of, kinds_cfg, label_kinds

_LOGGER = logging.getLogger(__name__)
LABEL = "Hauflo"
LABEL_ICON = "mdi:home-import-outline"
LABEL_COLOR = "indigo"
LABEL_TEXT = {
    RU: "Создано Hauflo. Метку ставит и снимает агент Hauflo — вручную её не ставьте.",
    EN: "Made by Hauflo. The Hauflo agent puts this label on and takes it off — don't set it by hand.",
}
MONITOR_TEXT = {
    RU: "Hauflo следит за этим устройством и присылает аварии. Ставьте на устройства не из Hauflo (котёл, вентиляция, Zigbee) — своё Hauflo видит и без метки.",
    EN: "Hauflo watches this device and sends alarms. Put it on devices Hauflo didn't make (a boiler, ventilation, Zigbee) — Hauflo's own are watched without it.",
}
_OLD_MONITOR_TEXT = {"Hauflo: следить и присылать аварии в Telegram", "Hauflo: watch it and send alarms to Telegram"}
SIGNAL = f"{DOMAIN}_ownership"


def _ru(hass: HomeAssistant) -> bool:
    return site_lang.is_ru(hass)


class LabelSync:
    hass: HomeAssistant
    plan: dict[str, Any] | None
    label_id: str | None
    kind_ids: dict[str, str]
    kind_names: dict[str, dict[str, str]]
    kind_texts: dict[str, dict[str, str]]
    loaded: bool
    _owned: Callable[[], set[str]]
    _owned_entries: Callable[[], set[str]]
    _locked: Callable[[], bool]
    _protected: Callable[[], set[str]]
    _save: Callable[[], None]

    async def _load_kind_names(self) -> None:
        for lang in LANGS:
            try:
                tr = await translation.async_get_translations(self.hass, lang, "selector", [DOMAIN])
            except Exception as err:
                _LOGGER.warning("Hauflo: label names (%s) not read: %s", lang, err, exc_info=True)
                continue
            names = {k: tr.get(f"component.{DOMAIN}.selector.hauflo_label.options.{k}") for k in kinds_cfg()}
            self.kind_names[lang] = {k: v for k, v in names.items() if v}
            texts = {k: tr.get(f"component.{DOMAIN}.selector.hauflo_label_text.options.{k}") for k in kinds_cfg()}
            self.kind_texts[lang] = {k: v for k, v in texts.items() if v}

    def lang(self) -> str:
        """The house's one language (site_lang) — the project's, as Hauflo told it (P4 r2 #19: a Russian project's HA in English got «Hauflo · protected»), else Home Assistant's."""
        return site_lang.lang_of(self.hass, plan=self.plan)

    @callback
    @own_change.writes("ownership", "label_registry_updated")
    def _ensure_label(self) -> str:
        reg = lr.async_get(self.hass)
        if self.label_id and reg.async_get_label(self.label_id) is not None:
            return self.label_id
        found = next((label for label in reg.async_list_labels() if label.name.casefold() == LABEL.casefold()), None)
        if found is None:
            found = reg.async_create(LABEL, icon=LABEL_ICON, color=LABEL_COLOR, description=LABEL_TEXT[self.lang()])
        elif found.description in LABEL_TEXT.values() and found.description != LABEL_TEXT[self.lang()]:
            reg.async_update(found.label_id, description=LABEL_TEXT[self.lang()])
        self.label_id = found.label_id
        return found.label_id

    @callback
    @own_change.writes("ownership", "label_registry_updated")
    def _ensure_kind_labels(self) -> dict[str, str]:
        reg = lr.async_get(self.hass)
        lang = self.lang()
        out: dict[str, str] = {}
        for kind, style in kinds_cfg().items():
            known = self.kind_ids.get(kind)
            label = reg.async_get_label(known) if known else None
            if label is not None:
                self._relabel(reg, label, kind, lang)
                out[kind] = label.label_id
                continue
            names = {n.casefold() for n in (self.kind_names.get(lang2, {}).get(kind) for lang2 in LANGS) if n}
            name = self.kind_names.get(lang, {}).get(kind)
            if not names or not name:
                continue
            found = next((label for label in reg.async_list_labels() if label.name.casefold() in names), None)
            if found is None:
                found = self._make_kind_label(reg, kind, name, style, lang, known)
            else:
                self._relabel(reg, found, kind, lang)
            out[kind] = found.label_id
        if out != self.kind_ids:
            self.kind_ids = out
            self._save()
        return out

    @callback
    @own_change.writes("ownership", "label_registry_updated")
    def _make_kind_label(
        self, reg: Any, kind: str, name: str, style: dict[str, Any], lang: str, known: str | None = None
    ) -> Any:
        names = [n for n in (self.kind_names.get(lg, {}).get(kind) for lg in (EN, *LANGS)) if n]
        first = next((n for n in names if known and slugify(n) == known), None) or (names[0] if names else name)
        if first != name and reg.async_get_label_by_name(first) is not None:
            first = name
        made = reg.async_create(
            first, icon=style["icon"], color=style["color"], description=self.kind_texts.get(lang, {}).get(kind)
        )
        if made.name != name:
            made = reg.async_update(made.label_id, name=name)
        return made

    def _kind_ids_now(self, reg: Any) -> dict[str, str]:
        lang = self.lang()
        out: dict[str, str] = {}
        for kind in kinds_cfg():
            known = self.kind_ids.get(kind)
            if known and reg.async_get_label(known) is not None:
                out[kind] = known
                continue
            names = {n.casefold() for n in (self.kind_names.get(lang2, {}).get(kind) for lang2 in LANGS) if n}
            if not names or not self.kind_names.get(lang, {}).get(kind):
                continue
            found = next((lb.label_id for lb in reg.async_list_labels() if lb.name.casefold() in names), None)
            out[kind] = found or f"\x00{kind}"
        return out

    @callback
    @own_change.writes("ownership", "label_registry_updated")
    def _relabel(self, reg: Any, label: Any, kind: str, lang: str) -> None:
        name = self.kind_names.get(lang, {}).get(kind)
        other = {self.kind_names.get(lg, {}).get(kind) for lg in LANGS if lg != lang}
        if not name or label.name == name or label.name not in other:
            return
        texts = {self.kind_texts.get(lg, {}).get(kind) for lg in LANGS}
        desc = self.kind_texts.get(lang, {}).get(kind)
        ours = desc and (label.description or None) in texts
        reg.async_update(label.label_id, name=name, **{"description": desc} if ours else {})

    @callback
    @own_change.writes("ownership", "label_registry_updated")
    def _clarify_monitor_label(self) -> None:
        reg = lr.async_get(self.hass)
        for label in reg.async_list_labels():
            if label.name.casefold() not in MONITOR_LABELS:
                continue
            ours = (label.description or "") in _OLD_MONITOR_TEXT | set(MONITOR_TEXT.values())
            if ours and label.name in (MONITOR_LABEL, MONITOR_LABEL_EN):
                lang = self.lang()
                name = MONITOR_LABEL if lang == RU else MONITOR_LABEL_EN
                if label.name != name or label.description != MONITOR_TEXT[lang]:
                    reg.async_update(label.label_id, name=name, description=MONITOR_TEXT[lang])
            elif (label.description or "") in _OLD_MONITOR_TEXT:
                ru = label.name == MONITOR_LABEL or (label.name != MONITOR_LABEL_EN and _ru(self.hass))
                reg.async_update(label.label_id, description=MONITOR_TEXT[lang_code(ru)])

    @callback
    def _label_diff(
        self, label_id: str, kinds: dict[str, str], protected: set[str] | None
    ) -> list[tuple[er.RegistryEntry, set[str]]]:
        ours = {label_id, *kinds.values()}
        owned, entries = (self._owned(), self._owned_entries())
        out: list[tuple[er.RegistryEntry, set[str]]] = []
        for entry in list(er.async_get(self.hass).entities.values()):
            kind = kind_of(entry, owned, entries)
            want = {kinds[k] for k in label_kinds(kind, entry, entry.entity_id in (protected or ())) if k in kinds}
            if kind is not None:
                want.add(label_id)
            if (
                protected is None
                and "protected" in kinds
                and (kinds["protected"] in entry.labels)
                and (kind is not None)
            ):
                want.add(kinds["protected"])
            if want != set(entry.labels) & ours:
                out.append((entry, want))
        return out

    @callback
    def labels_pending(self) -> int:
        """How many entities the next label sync would change, counted without making a label — for the plan's «Метки Home Assistant» line."""
        if not self.loaded or self._locked():
            return 0
        reg = lr.async_get(self.hass)
        label_id = self.label_id if self.label_id and reg.async_get_label(self.label_id) is not None else None
        if label_id is None:
            found = (lb.label_id for lb in reg.async_list_labels() if lb.name.casefold() == LABEL.casefold())
            label_id = next(found, "")
        kinds = self._kind_ids_now(reg)
        try:
            protected = self._protected()
        except Exception:
            protected = None
        diff = self._label_diff(label_id, kinds, protected)
        wanted = set().union(*(want for _entry, want in diff)) if diff else set()
        return len(diff) + len(self._lost_ids(reg, label_id, kinds) - wanted)

    @callback
    def _lost_ids(self, reg: Any, label_id: str, kinds: dict[str, str]) -> set[str]:
        ours = {label_id, *kinds.values()}
        return {i for i in ours if reg.async_get_label(i) is None}

    @callback
    def labels_lost(self) -> int:
        """How many of Hauflo's own labels («Hauflo» and the kind ones) HA does not hold now — the plan's «метки Hauflo: восстановить» (one unit per label, not per entity)."""
        if not self.loaded or self._locked():
            return 0
        reg = lr.async_get(self.hass)
        label_id = self.label_id if self.label_id and reg.async_get_label(self.label_id) is not None else None
        if label_id is None:
            found = (lb.label_id for lb in reg.async_list_labels() if lb.name.casefold() == LABEL.casefold())
            label_id = next(found, "")
        return len(self._lost_ids(reg, label_id, self._kind_ids_now(reg)))

    @callback
    def async_sync(self) -> tuple[int, int]:
        """The «Hauflo» label on exactly Hauflo's entities, its kind labels on exactly the ones of their kind."""
        if not self.loaded or self._locked():
            return (0, 0)
        try:
            label_id = self._ensure_label()
            self._clarify_monitor_label()
        except Exception as err:
            _LOGGER.warning("Hauflo: label not set up: %s", err)
            return (0, 0)
        try:
            kinds = self._ensure_kind_labels()
        except Exception as err:
            _LOGGER.warning("Hauflo: kind labels not set up: %s", err)
            kinds = {}
        try:
            protected = self._protected()
        except Exception as err:
            _LOGGER.warning("Hauflo: protected not known: %s", err, exc_info=True)
            protected = None
        ours = {label_id, *kinds.values()}
        reg = er.async_get(self.hass)
        added = removed = 0
        for entry, want in self._label_diff(label_id, kinds, protected):
            has = set(entry.labels) & ours
            try:
                with own_change.own_write(self.hass, "ownership", ("entity_registry_updated", entry.entity_id)):
                    reg.async_update_entity(entry.entity_id, labels=set(entry.labels) - ours | want)
            except Exception as err:
                _LOGGER.warning("Hauflo: label on %s not changed: %s", entry.entity_id, err)
                continue
            added += len(want - has)
            removed += len(has - want)
        if added or removed:
            _LOGGER.debug("Hauflo: label «%s» put on %d, taken off %d", LABEL, added, removed)
        async_dispatcher_send(self.hass, SIGNAL)
        return (added, removed)
