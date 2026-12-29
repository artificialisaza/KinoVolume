"""The results of this session: which are open, which is shown, which are saved."""

import os
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from models.result import result_kind, result_mode
from utils import unsaved
from utils.captures import clean_name
from utils.language import tr

_KINDS = {"cuboid_fill": tr("Cuboid, filled"), "orthogonal": tr("Slices, crossed")}


@dataclass(eq=False)
class ShelvedResult:
    """One result.  ``result`` is None for a folder that has no description of itself."""

    folder: str
    result: dict | None
    saved: bool
    made: float = field(default_factory=time.time)
    size: int = 0
    thumbnail: object = None  # a small picture as an array
    look: dict | None = None  # how its volume was left in 3D, as in ui.preview.look

    @property
    def title(self):
        """What it is: the film and the kind of volume."""
        if self.result is None:
            return tr("{basename} (unfinished)", basename=os.path.basename(self.folder))
        kind = _KINDS.get(result_kind(self.result)) or tr(result_mode(self.result) or "Picture")
        film = self.result.get("video_name")
        return f"{film} · {kind}" if film else kind

    @property
    def name(self):
        return os.path.basename(self.folder)


class ResultShelf(QObject):
    """Every folder is in it once.  Only files that are marked as unsaved can go."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self.current = None

    def add(self, result, folder, saved, made=None):
        """Put a result on the shelf, or bring the one in *folder* up to date."""
        folder = os.path.abspath(folder)
        item = self.find(folder)
        if item is None:
            item = ShelvedResult(folder, result, saved)
            self.items.append(item)
        item.result, item.saved = result, saved
        if made is not None:
            item.made = made
        item.size = unsaved.size_of(folder)
        self.changed.emit()
        return item

    def find(self, folder):
        folder = os.path.abspath(folder) if folder else None
        return next((item for item in self.items if item.folder == folder), None)

    def show(self, item):
        """Note which one is on screen; None if none is."""
        if item is not self.current:
            self.current = item
            self.changed.emit()

    def unsaved(self):
        return [item for item in self.items if not item.saved]

    def measure(self):
        """Look again how large they are: exports add files."""
        for item in self.items:
            item.size = unsaved.size_of(item.folder)
        self.changed.emit()

    def unsaved_size(self):
        self.measure()
        return sum(item.size for item in self.unsaved())

    def save(self, items):
        """Keep these for good.  Raises OSError if a folder can't be written to."""
        try:
            for item in items:
                if not item.saved:
                    unsaved.keep(item.folder)
                    item.saved = True
        finally:
            self.changed.emit()

    def discard(self, items):
        """Move unsaved results to the Trash; returns those that couldn't be moved."""
        stuck = []
        for item in items:
            if item.saved or not unsaved.throw_away(item.folder):
                stuck.append(item)
                continue
            self.items.remove(item)
            if item is self.current:
                self.current = None
        self.changed.emit()
        return stuck

    def forget(self, item):
        """Take a saved result off the list; its files stay."""
        if item.saved:
            self.items.remove(item)
            if item is self.current:
                self.current = None
            self.changed.emit()

    def rename(self, item, name):
        """Give the folder another name and correct every path in the result.

        Raises ValueError with a sentence for the user if that isn't possible.
        """
        name = clean_name(name)[:120].strip()
        if not name:
            raise ValueError(tr("Type a name with at least one letter."))
        target = os.path.join(os.path.dirname(item.folder), name)
        if target == item.folder:
            return
        # The same folder under another case isn't in the way on most Macs.
        if os.path.exists(target) and not os.path.samefile(target, item.folder):
            raise ValueError(tr("There is already something called “{name}” in that place.",
                                name=name))
        try:
            os.rename(item.folder, target)
        except OSError as error:
            raise ValueError(tr("The folder couldn't be renamed: {strerror}.",
                                strerror=error.strerror)) from error
        if item.result is not None:  # the same object: the views know it by that
            item.result.update(moved(item.result, item.folder, target))
        item.folder = target
        self.changed.emit()

    def adopt(self, base):
        """Find what an earlier session left unsaved in *base*; returns the new items."""
        found = []
        for folder in unsaved.left_behind(base):
            if self.find(folder) is None:
                unsaved.mark(folder)  # it is ours now
                found.append(self.add(None, folder, saved=False, made=os.path.getmtime(folder)))
        return found


def moved(value, old, new):
    """*value* with every path inside the folder *old* pointing into *new*."""
    if isinstance(value, dict):
        return {key: moved(part, old, new) for key, part in value.items()}
    if isinstance(value, list):
        return [moved(part, old, new) for part in value]
    if isinstance(value, str) and (value == old or value.startswith(old + os.sep)):
        return new + value[len(old):]
    return value
