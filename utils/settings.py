"""Small choices that are remembered between sessions."""

import json
import os

SETTINGS_FILE = os.path.expanduser("~/.kinovolume_settings.json")


def load_setting(key, default=None):
    """One remembered value, or *default*."""
    return _load().get(key, default)


def save_setting(key, value):
    """Remember one value and leave the others alone.  Never fails loudly."""
    settings = {**_load(), key: value}
    partial = SETTINGS_FILE + ".partial"
    try:
        with open(partial, "w", encoding="utf-8") as f:
            json.dump(settings, f)
        os.replace(partial, SETTINGS_FILE)
    except OSError:
        pass


def save_last_output_dir(path):
    save_setting("output_dir", path)


def load_last_output_dir():
    return load_setting("output_dir", "")


def _load():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}
