"""The languages of the house, spelled once (class 17): the only module with the codes «ru» / «en» in code."""

from __future__ import annotations

SITE_LANGS = ("ru", "en")
RU, EN = SITE_LANGS


def lang_code(ru: bool) -> str:
    """The code of a language the code decided on (`ru` — the Russian one)."""
    return RU if ru else EN
