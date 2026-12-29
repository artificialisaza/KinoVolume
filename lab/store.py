"""Projects on disk: ``*.kvlab``, JSON that can still be read years later.

A file is written completely or not at all.  Fields that this version doesn't know
are kept.  The film itself, its pictures and its place on this computer never get in.
"""

import filecmp
import json
import os
import shutil
import time
from fractions import Fraction

from lab import LabError
from lab.model import COLLECTIONS, LabProject, Member, known_fields, now
from utils import settings
from utils.language import tr

FORMAT = "kinovolume-lab"
VERSION = 2
SUFFIX = ".kvlab"
BACKUPS = 3
AUTOSAVE_SECONDS = 60

# From a version to the next: a function that takes and returns the whole document.
# A change of the format adds one here, raises VERSION and needs a new golden file.
MIGRATIONS = {
    1: lambda document: document,       # sections say who made them; until then, all people
}

# Names in the file that say more than the common one in the program
_NAMES = {
    "sources": {"label": "title", "note": "notes"},
    "categories": {"note": "description"},
}
_PROJECT_FIELDS = tuple(name for name in known_fields(LabProject) if name not in COLLECTIONS)
_MEMBER_FIELDS = known_fields(Member)


# -- to and from JSON ---------------------------------------------------------------


def to_document(project, folder=None):
    """The project as plain JSON.  Result folders become relative to *folder*."""
    document = {"format": FORMAT, "version": VERSION, **project.extra}
    document.update({name: getattr(project, name) for name in _PROJECT_FIELDS})
    for name, kind in COLLECTIONS.items():
        names = _NAMES.get(name, {})
        document[name] = [
            {**item.extra, **{names.get(entry, entry): _plain(getattr(item, entry))
                              for entry in known_fields(kind)}}
            for item in getattr(project, name).values()]
    if folder is not None:
        for volume in document["volumes"]:
            volume["result_folder"] = _relative(volume["result_folder"], folder)
    return document


def _plain(value):
    if isinstance(value, Fraction):
        return [value.numerator, value.denominator]
    if isinstance(value, Member):
        return {name: getattr(value, name) for name in _MEMBER_FIELDS}
    if isinstance(value, tuple):
        return [_plain(entry) for entry in value]
    return value


def from_document(document, folder=None):
    """The project in a document of any known version."""
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise LabError(tr("This isn't a KinoVolume Lab project"))
    document = _migrate(document)
    project = LabProject(**{name: document[name] for name in _PROJECT_FIELDS
                            if name in document})
    known = {"format", "version", *_PROJECT_FIELDS, *COLLECTIONS}
    project.extra = {name: value for name, value in document.items() if name not in known}
    for name, kind in COLLECTIONS.items():
        items = getattr(project, name)
        entries = document.get(name, [])
        if not isinstance(entries, list):
            raise LabError(tr("The project is damaged: its {name} aren't a list", name=name))
        for entry in entries:
            item = _read_item(name, kind, entry, folder)
            if item.id in items:
                raise LabError(tr("The project is damaged: two entries have the id {id}",
                                  id=item.id))
            items[item.id] = item
    project.check_all()
    return project


def _read_item(name, kind, entry, folder):
    names = _NAMES.get(name, {})
    known = {names.get(field, field): field for field in known_fields(kind)}
    try:
        values = {known[key]: value for key, value in entry.items() if key in known}
        if name == "sources":
            for field in ("fps", "pixel_aspect"):
                if field in values:
                    values[field] = Fraction(*values[field])
        elif name == "groups":
            values["members"] = tuple(
                Member(**{key: member[key] for key in _MEMBER_FIELDS if key in member})
                for member in values.get("members", ()))
        elif name == "volumes" and folder is not None and values.get("result_folder"):
            values["result_folder"] = os.path.normpath(
                os.path.join(folder, *values["result_folder"].split("/")))
        extra = {key: value for key, value in entry.items() if key not in known}
        return kind(**values, extra=extra)
    except LabError as error:
        raise LabError(tr("The project is damaged, in its {name}: {error}", name=name,
                          error=error)) from None
    except (TypeError, ValueError, AttributeError, KeyError, ZeroDivisionError) as error:
        raise LabError(tr("The project is damaged, in its {name}: an entry is incomplete "
                          "({error})", name=name, error=error)) from None


def _relative(path, folder):
    if not path:
        return ""
    try:
        return os.path.relpath(path, folder).replace(os.sep, "/")
    except ValueError:              # another drive, on Windows
        return os.path.basename(path)


def _migrate(document):
    version = document.get("version")
    if not isinstance(version, int) or version < 1:
        raise LabError(tr("The project doesn't say which version of the format it has"))
    if version > VERSION:
        raise LabError(
            tr("This project was saved by a newer KinoVolume (format {version}; this one reads "
               "up to {version2}). Update the app to open it. The file wasn't changed.",
               version=version, version2=VERSION))
    while version < VERSION:
        document = MIGRATIONS[version](document)
        version += 1
    return {**document, "version": VERSION}


# -- files --------------------------------------------------------------------------


def save(project, path):
    """Write the project; until that has worked, the old file stays as it is."""
    path = os.path.abspath(path)
    project.modified = now()
    _write(to_document(project, os.path.dirname(path)), path, backups=True)


def load(path):
    """Read a project.  Raises :class:`LabError` with a reason that can be shown."""
    path = os.path.abspath(path)
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except OSError as error:
        raise LabError(tr("The project can't be opened: {value}",
                          value=error.strerror or error)) from None
    except ValueError:
        raise LabError(tr("The project is damaged and can't be read. An earlier version may be "
                          "beside it, with “backup” in its name.")) from None
    return from_document(document, os.path.dirname(path))


def backup_path(path, number):
    """Where an earlier version is kept; 1 is the newest."""
    stem, suffix = os.path.splitext(path)
    return f"{stem}.backup-{number}{suffix}"


def _write(document, path, backups):
    partial = path + ".partial"
    try:
        with open(partial, "w", encoding="utf-8") as file:
            json.dump(document, file, ensure_ascii=False, indent=1, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        if backups and os.path.exists(path):
            _keep_backup(path)
        os.replace(partial, path)
    except OSError as error:
        raise LabError(tr("The project can't be saved: {value}",
                          value=error.strerror or error)) from None
    except (TypeError, ValueError) as error:
        raise LabError(tr("The project holds something that can't be saved: {error}",
                          error=error)) from None
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def _keep_backup(path):
    if os.path.exists(backup_path(path, 1)) and filecmp.cmp(path, backup_path(path, 1), False):
        return
    for number in range(BACKUPS - 1, 0, -1):
        if os.path.exists(backup_path(path, number)):
            os.replace(backup_path(path, number), backup_path(path, number + 1))
    shutil.copy2(path, backup_path(path, 1))  # a copy: the project itself is always there


# -- autosave -----------------------------------------------------------------------


def autosave_path(project, path=None):
    """The separate file that is written while working."""
    if path:
        folder, name = os.path.split(os.path.abspath(path))
        return os.path.join(folder, f".{name}.autosave")
    return os.path.join(autosave_folder(), f"{project.id}{SUFFIX}.autosave")


def autosave_folder():
    """For projects that have no file yet."""
    return os.path.join(os.path.dirname(settings.SETTINGS_FILE), ".kinovolume_autosave")


def recoverable(path=None):
    """Autosaves that are newer than what was saved, the latest first.

    For a project at *path* that is at most one; without a path, those of projects
    that were never saved.
    """
    if path:
        name = autosave_path(None, path)
        saved = os.path.getmtime(path) if os.path.exists(path) else 0
        return [name] if os.path.exists(name) and os.path.getmtime(name) > saved else []
    try:
        names = [entry.path for entry in os.scandir(autosave_folder())
                 if entry.name.endswith(".autosave")]
    except OSError:
        return []
    return sorted(names, key=os.path.getmtime, reverse=True)


class Autosave:
    """Writes a changed project to its separate file now and then.

    The interface calls :meth:`tick` with a timer; it does something only when
    *seconds* have passed since the first change.
    """

    def __init__(self, seconds=AUTOSAVE_SECONDS, clock=time.monotonic):
        self._seconds, self._clock = seconds, clock
        self._since = None
        self._written = None            # of the last autosave
        self.error = ""

    def changed(self):
        """Tell it that the project differs from what is on disk."""
        if self._since is None:
            self._since = self._clock()

    def tick(self, project, path=None):
        """Whether it was time and an autosave was written."""
        if self._since is None or self._clock() - self._since < self._seconds:
            return False
        return self.write(project, path)

    def write(self, project, path=None):
        name = autosave_path(project, path)
        self._since = None
        try:
            os.makedirs(os.path.dirname(name), exist_ok=True)
            _write(to_document(project, os.path.dirname(name)), name, backups=False)
        except (OSError, LabError) as error:
            self.error = str(error)
            self._since = self._clock()  # try again after a while
            return False
        self._written, self.error = name, ""
        return True

    def clear(self, project, path=None):
        """After saving, or when the user doesn't want the changes."""
        for name in {self._written, autosave_path(project), autosave_path(project, path)}:
            if name and os.path.exists(name):
                os.remove(name)
        self._since = self._written = None
