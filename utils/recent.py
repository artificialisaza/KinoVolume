"""The films and sessions that were open lately."""

import os

from utils.settings import load_setting, save_setting

_MOST = 10
FILM, SESSION = "film", "session"


def add(kind, path):
    """Put this file first."""
    path = os.path.abspath(path)
    kept = [entry for entry in _stored() if entry["path"] != path]
    save_setting("recent", [{"kind": kind, "path": path}, *kept][:_MOST])


def entries():
    """``(kind, path)`` of those that are still in their place, the last one first."""
    return [(entry["kind"], entry["path"]) for entry in _stored() if os.path.isfile(entry["path"])]


def clear():
    save_setting("recent", [])


def _stored():
    stored = load_setting("recent", [])
    return [entry for entry in (stored if isinstance(stored, list) else [])
            if isinstance(entry, dict) and entry.get("kind") in (FILM, SESSION)
            and isinstance(entry.get("path"), str)]
