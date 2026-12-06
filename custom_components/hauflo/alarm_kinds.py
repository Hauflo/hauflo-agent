"""What to do about an alarm, by its kind: a flat battery is upkeep, not a call to service."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
import json
from pathlib import Path
from typing import Any

from .langs import lang_code
from .signals.canon import loud
from .signals.words import word_test
from .tuning import tuning

Said = Callable[[str], bool]


def _unless(said: Said, veto: Said) -> Said:
    return lambda name: said(name) and (not veto(name))


@cache
def kinds() -> tuple[dict[str, Any], dict[str, str], Said, list[tuple[str, Said]]]:
    """The file, its class → kind map, the upkeep words and the danger words (blocking read: the executor's)."""
    data: dict[str, Any] = json.loads(Path(__file__).with_name("alarm_kinds.json").read_text(encoding="utf-8"))
    kind_of_class = {dc: kind for kind, classes in data["kinds"].items() for dc in classes}
    start = tuning()["signals"]["classless"]
    words = [(dc, word_test("kindDanger", start, w, dc)) for dc, w in data["danger_words"].items()]
    veto = word_test("kindDanger", start, f"^(?:{start['loudWords'][data['danger_not']]})", "not")
    upkeep = word_test("kindUpkeep", start, data["upkeep_words"])
    default: Said = lambda name: not upkeep(name)
    danger = [(dc, _unless(said, veto)) for dc, said in [*words, (data["danger_default"], default)]]
    return (data, kind_of_class, word_test("kindUpkeep", start, data["upkeep_words"]), danger)


def class_of(device_class: str | None, name: str = "") -> str | None:
    """The class an alarm is told by: its own, or, for a problem sensor named for a danger (not a lost link), that danger's."""
    _, kind_of_class, _, danger = kinds()
    if kind_of_class.get(device_class or "", "fault") != "fault" or device_class == "connectivity":
        return device_class
    if not loud().search(name):
        return device_class
    return next((dc for dc, said in danger if said(name)), device_class)


def kind_of(device_class: str | None, name: str = "") -> str:
    """«danger» | «upkeep» | «fault» by the device class; a problem sensor named for a consumable is upkeep."""
    _, kind_of_class, upkeep_words, _ = kinds()
    kind = kind_of_class.get(class_of(device_class, name) or "", "fault")
    if kind == "fault" and device_class != "connectivity" and upkeep_words(name):
        return "upkeep"
    return kind


def todo(device_class: str | None, name: str, english: bool, phone: bool = False) -> str:
    """The one line «что делать» in the house's language."""
    data, _, upkeep_words, _ = kinds()
    kind = kind_of(device_class, name)
    if kind == "danger":
        key = str(class_of(device_class, name))
    elif kind == "upkeep":
        key = data["todo_of"].get(device_class or "") or ("supply" if upkeep_words(name) else "upkeep")
    else:
        key = "fault_call" if phone else "fault"
    return str(data["todo"][key][lang_code(not english)])
