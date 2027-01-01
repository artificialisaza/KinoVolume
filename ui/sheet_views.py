"""Pictures of the 3D volumes of several results, taken one after another for a sheet."""

import logging
import os
import tempfile
from dataclasses import dataclass

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal

from export import backdrop
from models.result import result_kind
from ui.preview import camera_math as cm
from ui.preview import look as looks
from utils.language import tr

logger = logging.getLogger(__name__)

_LONG_SIDE = 2400           # of a picture, in pixels
_MOST_WAITING = 60.0        # seconds for the frames of one volume
_POLL_MS = 30
_STEP_BACK = 1.3            # from the three-quarter view, which alone cuts off a corner of some
_ROOM = 0.02                # around the volumes, as a part of the picture

OWN, OPEN = "own", "open"
WHOLE = 0.0, 0.0, 1.0, 1.0


@dataclass(frozen=True)
class View:
    """A picture without a background; *box* is where something is, in parts of its size."""

    path: str
    box: tuple | None
    paper: str | None       # what the look has behind the volume, as export.backdrop


class SheetViews(QObject):
    """Borrows the 3D view of the main window until :meth:`close`.

    :meth:`want` says which volumes are needed and how they should look.  What was taken once
    is kept.  The view must not be used by anyone else meanwhile, so the dialog is modal.
    """

    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.folder = tempfile.TemporaryDirectory(prefix="kinovolume_sheet_")
        self.taken = {}             # (item, name of the look) → View, or None if it failed
        self._wanted = []
        self._now = None            # the key that is being taken
        self._waited = 0.0
        self._before = None         # what was on screen, once it isn't any more
        self._number = 0
        self._size = None           # the same for all: the view changes a little with its tools
        desk = window.look_desk
        desk.remember()
        view = window._preview_3d
        self._looks = {f"name:{name}": look for name, look in desk.named()}
        if view is not None and view.scene() is not None:
            self._looks[OPEN] = view.look()
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._go_on)

    def choices(self):
        """``(text, name)`` of every look to choose from."""
        found = [(tr("Each as it was left"), OWN)]
        if OPEN in self._looks:
            found.append((tr("All like the open one"), OPEN))
        return found + [(tr(name[5:]) if name[5:] in looks.BUILT_IN else name[5:], name)
                        for name in self._looks if name != OPEN]

    @staticmethod
    def note(items, name):
        """What the reader of the dialog should know about this look, or ""."""
        hollow = [item for item in items if result_kind(item.result) != "cuboid_fill"]
        if name[5:] in looks.NEED_FILL and hollow:
            return (tr("Only filled Cuboids have all of this look; of the others it changes the "
                       "camera and the colours."))
        return ""

    def is_free(self):
        """Whether the view may be borrowed: not while it records."""
        view = self._window._preview_3d
        return view is None or not view.recorder.running

    # --- taking ---------------------------------------------------------------------------

    def want(self, items, name):
        """Take the pictures of *items* that aren't there yet."""
        self._wanted = [(item, name) for item in items if (item, name) not in self.taken]
        if self._wanted and not self._timer.isActive():
            self._timer.start()

    def left(self):
        """How many pictures are still missing."""
        return len(self._wanted)

    def _go_on(self):
        if not self._wanted:
            self._now = None
            self._timer.stop()
            return
        if self._now != self._wanted[0]:
            self._now, self._waited = self._wanted[0], 0.0
            try:
                self._show(*self._now)
            except Exception:  # noqa: BLE001 - its files are gone or damaged
                logger.exception("A volume couldn't be drawn for the sheet")
                self._finish(None)
            return
        self._waited += _POLL_MS / 1000
        director = self._window._preview_3d.director
        if director.is_ready() or self._waited > _MOST_WAITING:
            try:
                self._finish(self._take())
            except Exception:  # noqa: BLE001 - no memory, or the disk is full
                logger.exception("No picture of a volume for the sheet")
                self._finish(None)

    def _finish(self, view):
        key, self._now = self._now, None
        self.taken[key] = view
        if self._wanted and self._wanted[0] == key:
            del self._wanted[0]
        self.changed.emit()

    def _show(self, item, name):
        window = self._window
        if self._before is None:
            shown = window._preview_3d.scene() if window._preview_3d is not None else None
            self._before = window.preview_stack.currentWidget(), shown is not None
            window.look_desk.paused = True
        window._present_result(item.result, "3d")
        view = window._preview_3d
        # The planes are a setting of the sidebar too; it isn't to notice this
        view.blockSignals(True)
        try:
            for look in self._layers(item, name):
                view.set_look(look)
        finally:
            view.blockSignals(False)
        pose, home = view.camera.goal(), cm.home(view.dims())
        if cm.is_close(cm.replace(pose, parallel=False), cm.home(view.dims(), view.aspect())):
            away = np.asarray(home.focal) + _STEP_BACK * np.subtract(home.position, home.focal)
            view.camera.jump(cm.replace(pose, position=tuple(map(float, away))))

    def _layers(self, item, name):
        """What the view gets, one on top of the other: a look may have some parts only."""
        layers = [looks.BUILT_IN["As at the start"]]
        if item.look:
            layers.append(item.look)
        if name != OWN:
            layers.append(self._looks[name])
        return layers

    def _take(self):
        view = self._window._preview_3d
        director = view.director
        if self._size is None:
            aspect, side = max(0.1, view.aspect()), min(_LONG_SIDE, director.largest_side())
            self._size = ((side, max(16, round(side / aspect))) if aspect >= 1
                          else (max(16, round(side * aspect)), side))
        director.start_pictures(clear=True)
        try:
            picture = director.take(self._size)
        finally:
            director.end_pictures()
        self._number += 1
        path = os.path.join(self.folder.name, f"{self._number}.png")
        Image.fromarray(picture).save(path, compress_level=1)
        paper = view.background()
        return View(path, _box_of(picture), None if paper == backdrop.CLEAR else paper)

    # --- afterwards -----------------------------------------------------------------------

    def close(self, keep_files=False):
        """Give the view back as it was."""
        self._timer.stop()
        self._wanted, self._now = [], None
        window = self._window
        if self._before is not None:
            page, had_scene = self._before
            self._before = None
            view = window._preview_3d
            view.empty()            # while paused: this look isn't one that the user left
            window.look_desk.paused = False
            if had_scene and window._last_result is not None:
                try:
                    window._present_result(window._last_result, "3d")
                except (OSError, ValueError):
                    logger.exception("The volume from before can't be drawn any more")
            window.preview_stack.setCurrentWidget(page)
        if not keep_files:
            self.folder.cleanup()


def _box_of(picture):
    """``(left, top, right, bottom)`` of what isn't clear, or None if nothing is there."""
    there = picture[:, :, 3] > 2
    rows, columns = np.flatnonzero(there.any(axis=1)), np.flatnonzero(there.any(axis=0))
    if not len(rows):
        return None
    height, width = there.shape
    return (float(columns[0] / width), float(rows[0] / height),
            float((columns[-1] + 1) / width), float((rows[-1] + 1) / height))


def common_box(views):
    """The same part of all pictures, so that nothing is lost and sizes stay comparable."""
    boxes = [view.box for view in views if view is not None and view.box is not None]
    if not boxes:
        return WHOLE
    left, top, right, bottom = np.array(boxes).T
    return (max(0.0, float(left.min()) - _ROOM), max(0.0, float(top.min()) - _ROOM),
            min(1.0, float(right.max()) + _ROOM), min(1.0, float(bottom.max()) + _ROOM))
