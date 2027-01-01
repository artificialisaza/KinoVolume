"""Things the user has given a name, in one small file beside the settings."""

import json
import logging
import os

from utils import settings

logger = logging.getLogger(__name__)

_FORMAT = 1


class NamedStore:
    """Dictionaries by group and name.  A damaged file is set aside, not written over."""

    def __init__(self, filename, key):
        self._path = os.path.join(os.path.dirname(settings.SETTINGS_FILE), filename)
        self._key = key

    def names(self, group):
        return sorted(self._load().get(group, {}), key=str.casefold)

    def get(self, group, name):
        """What is kept under this name, or None."""
        return self._load().get(group, {}).get(name)

    def save(self, group, name, thing):
        """Keep *thing* under *name*, instead of what was there.  Raises OSError."""
        everything = self._load()
        everything.setdefault(group, {})[name] = thing
        self._write(everything)

    def delete(self, group, name):
        everything = self._load()
        if everything.get(group, {}).pop(name, None) is not None:
            self._write(everything)

    def rename(self, group, old, new):
        everything = self._load()
        own = everything.get(group, {})
        if old in own and new != old:
            own[new] = own.pop(old)
            self._write(everything)

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as file:
                document = json.load(file)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logger.warning("%s can't be read", self._path)
            self._set_aside()
            return {}
        found = document.get(self._key) if isinstance(document, dict) else None
        if not isinstance(found, dict):
            return {}
        return {group: {name: thing for name, thing in own.items() if isinstance(thing, dict)}
                for group, own in found.items() if isinstance(own, dict)}

    def _set_aside(self):
        """A damaged file is kept: the next save would write over it."""
        try:
            os.replace(self._path, self._path + ".damaged")
        except OSError:
            pass

    def _write(self, everything):
        partial = self._path + ".partial"
        with open(partial, "w", encoding="utf-8") as file:
            json.dump({"version": _FORMAT, self._key: everything}, file, ensure_ascii=False)
        os.replace(partial, self._path)
