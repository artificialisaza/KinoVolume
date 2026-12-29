"""The words of the interface in the language of the person who reads them.

The code speaks English: ``tr("Saved {name}", name=film)`` gives the same sentence in the chosen
language, and in English the text itself. The words are in ``resources/language/<code>.json``.

What is written into files that programs read (CSV, JSON, metadata) stays English, so that a
project or a table can go from one computer to another.
"""

import json
import string
import time

from utils.paths import resource_path

LANGUAGES = {"en": "English", "es": "Español"}
SETTING = "language"        # what people chose; "": the language of the computer
MARK = "mark"       # every translated text in brackets, to find the forgotten ones
_GAP = "\u202f"      # between thousands: a comma would be read as a decimal one

_now = "en"
_computer = ()      # the languages that the computer is set to, the first one before the others
_words = {}
missing = set()     # texts that had no translation, for the tests


def language():
    return _now


def know_computer(names):
    """Say what the computer speaks; main.py asks Qt for it."""
    global _computer
    _computer = tuple(names)
    return _computer


def use(code):
    """Speak this language from now on. Texts that are already on screen stay as they are."""
    global _now, _words
    words = {} if code in ("en", MARK) else _read(code)
    _now, _words = code if words or code == MARK else "en", words
    missing.clear()


def _read(code):
    try:
        with open(resource_path("language", f"{code}.json"), encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def said_in(code, text):
    """An English text in another language than the one of the interface."""
    return _read(code).get(text, text)


def best(chosen, system=()):
    """The language to use: the chosen one, and English until somebody chooses.

    *system* are those of the computer. They count only if that was chosen, as ``""``.
    """
    for name in system if chosen == "" else (chosen,):
        code = str(name or "")[:2].lower()
        if code in LANGUAGES:
            return code
    return "en"


def waiting(chosen, system=None):
    """The code of a chosen language that only counts after a restart, or nothing."""
    code = best(chosen, _computer if system is None else system)
    return code if code != _now else ""


def tr(text, /, *, sense=None, **values):
    """This text in the language of the interface, with the values put in.

    ``sense`` tells apart the uses of an English word that need two words elsewhere.
    """
    if _now == "en":
        return text.format(**values) if values else text
    if _now == MARK:
        return f"⟦{text.format(**values) if values else text}⟧"
    found = _words.get(f"{text}|{sense}" if sense else text)
    if found is None:
        if text:
            missing.add(f"{text}|{sense}" if sense else text)
        found = text
    return _FORMATTER.vformat(found, (), values) if values else found


def counted(n, one, many, /, **values):
    """``one`` if there is one thing, else ``many``; the number is ``{n}``."""
    return tr(one if n == 1 else many, n=n, **values)


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def moment(seconds):
    """A time of the computer's clock: only the time if it's today, else with the day."""
    then, today = time.localtime(seconds), time.localtime()
    clock = time.strftime("%H:%M", then)
    if then[:3] == today[:3]:
        return clock
    return tr("{day} {month}, {clock}", day=then.tm_mday, month=tr(_MONTHS[then.tm_mon - 1]),
              clock=clock)


class _Formatter(string.Formatter):
    def format_field(self, value, spec):
        made = super().format_field(value, spec)
        return made.replace(",", _GAP) if spec.startswith((",", ".")) and "," in spec else made


_FORMATTER = _Formatter()
