"""«Анализ»: the house's diagnosis, what each detector learns about each device, its norm and what is off it, as its own item of HA's sidebar."""

from __future__ import annotations

import functools
import logging

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant

from . import site_lang
from .const import DATA_CARDS_FILE
from .guard import contained
from .langs import lang_code
from .tuning import tuning

_LOGGER = logging.getLogger(__name__)
_a = functools.cache(lambda: tuning()["analysis"])
url_path = functools.cache(lambda: _a()["url_path"])
icon = functools.cache(lambda: _a()["icon"])
element = functools.cache(lambda: _a()["element"])
titles = functools.cache(lambda: _a()["title"])
DATA_ADMIN = "hauflo_analysis_admin"
DATA_TITLE = "hauflo_analysis_title"


def title_of(hass: HomeAssistant, config: object = None) -> str:
    """The sidebar's title in the house's one language (site_lang): `config` — the alarm engine's, when it is being saved."""
    return titles()[lang_code(site_lang.is_ru(hass, config))]


def panel_config(module_url: str) -> dict:
    """HA's `custom` panel config: our element from the cards' file, in HA's own page (no iframe)."""
    return {
        "_panel_custom": {"name": element(), "module_url": module_url, "embed_iframe": False, "trust_external": False}
    }


def async_register(hass: HomeAssistant, admin_only: bool, module_url: str | None = None, config: object = None) -> bool:
    """The panel in the sidebar; again only when who may see it or its title (the house's language) changed."""
    url = module_url or hass.data.get(DATA_CARDS_FILE)
    if not url:
        return False
    was = hass.data.get(DATA_ADMIN)
    title = title_of(hass, config)
    if was is admin_only and hass.data.get(DATA_TITLE) == title:
        return False
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title=title,
        sidebar_icon=icon(),
        frontend_url_path=url_path(),
        config=panel_config(url),
        require_admin=admin_only,
        update=was is not None,
    )
    hass.data[DATA_ADMIN] = admin_only
    hass.data[DATA_TITLE] = title
    return True


def async_unregister(hass: HomeAssistant) -> None:
    hass.data.pop(DATA_TITLE, None)
    if hass.data.pop(DATA_ADMIN, None) is None:
        return
    with contained(_LOGGER, "Hauflo: analysis panel not removed"):
        frontend.async_remove_panel(hass, url_path())
