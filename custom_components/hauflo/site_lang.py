"""The house's one language for what the agent names by itself: the project's, else Home Assistant's."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.entity import Entity
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, async_entity_names, site_name, site_ru
from .langs import RU, SITE_LANGS, lang_code

SIGNAL = f"{DOMAIN}_site_lang"
DATA_NAMES: HassKey[dict[str, dict[str, str]]] = HassKey(f"{DOMAIN}_site_names")
DATA_LANG: HassKey[str] = HassKey(f"{DOMAIN}_site_lang")
OWNERSHIP_SIGNAL = f"{DOMAIN}_ownership"


def _told(src: Any) -> str | None:
    told = src.get("lang") if isinstance(src, dict) else None
    return told if told in SITE_LANGS else None


def ha_lang(hass: HomeAssistant) -> str | None:
    """Home Assistant's own language — the one reader of it; a text for a person uses lang_of."""
    return hass.config.language


def lang_of(hass: HomeAssistant, told: Any = None, plan: Any = None) -> str:
    """The project's language as Hauflo told it — with the alarm rules (`told`: a caller's own, then the agent's), else with the last plan — else HA's."""
    sources: list[Any] = [told]
    for entry in hass.config_entries.async_entries(DOMAIN):
        agent = getattr(entry, "runtime_data", None)
        sources.append(getattr(getattr(agent, "engine", None), "config", None))
        sources.append(getattr(getattr(agent, "ownership", None), "plan", None))
    for src in (*sources, plan):
        if told := _told(src):
            return told
    return lang_code(site_ru(ha_lang(hass)))


def is_ru(hass: HomeAssistant, told: Any = None) -> bool:
    return lang_of(hass, told) == RU


@callback
def check(hass: HomeAssistant) -> None:
    """Hauflo told something that may carry the language: the agent's entities are worded again when it changed."""
    now = lang_of(hass)
    if hass.data.get(DATA_LANG) != now:
        hass.data[DATA_LANG] = now
        async_dispatcher_send(hass, SIGNAL)


async def async_setup(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Before the platforms: the entity names in both languages, read once (HA's translations of the integration)."""
    hass.data[DATA_NAMES] = await async_entity_names(hass)
    hass.data[DATA_LANG] = lang_of(hass)
    entry.async_on_unload(async_dispatcher_connect(hass, OWNERSHIP_SIGNAL, callback(lambda *_: check(hass))))


class SiteNamed(Entity):
    """An agent's own entity (has_entity_name + translation_key) worded in the house's language."""

    @property
    def name(self) -> Any:
        if (title := self._site_title()) is not None:
            return title
        return super().name

    def _site_title(self) -> str | None:
        names = self.hass.data.get(DATA_NAMES) if self.hass is not None else None
        key, platform = (self.translation_key, self.platform)
        if not names or not key or platform is None:
            return None
        return site_name(names, is_ru(self.hass), f"{platform.domain}.{key}", **dict(self.translation_placeholders))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self.async_write_ha_state))
