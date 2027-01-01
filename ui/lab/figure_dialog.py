"""Asks how to save the 3D view: as a picture or as a video, and with what in it."""

import math
import os
from dataclasses import dataclass, replace
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from lab import package
from lab.units import clock, seconds
from ui.lab import figure, style
from ui.lab.boxes import Pictures
from ui.lab.canvas import image_of
from ui.lab.marks_list import MarksList, marks_of
from ui.lab.volume_drawing import Scene
from ui.preview.render_video import RATES, SIZES
from ui.preview.video_recorder import (
    CLEAR_FRAMES, FRAMES, MP4, PRORES, find_ffmpeg, is_transparent)
from ui.widgets.allow import allow
from ui.widgets.number_field import NumberField
from utils.language import tr
from utils.settings import load_setting, save_setting

PICTURE, VIDEO = range(2)
ONE, SHEET, EACH = "one", "sheet", "each"
MOST_ON_SHEET = 60
_FOLDER = "lab_export_folder"
_PREVIEW = 460, 300
_WIDTH, _HEIGHT = 800, 500      # pixels of the screen that a figure has at least
_SHAPES = ((tr("Cut to what is on it"), None), (tr("Wide, 16:9"), 16 / 9), (tr("Slide, 4:3"),
                                                                            4 / 3),
           (tr("Square"), 1.0), (tr("Upright, 4:5"), 4 / 5))
_LETTERS = ((tr("Small"), 0.75), (tr("Normal"), 1.0), (tr("Large"), 1.35), (tr("Very large"), 1.8))


@dataclass(frozen=True)
class Volume:
    """One of the volumes that can be saved."""

    scene: Scene
    path: str
    small: object = None                # a ``SmallVolume`` for the preview
    caption: str = ""


def _roomy(size, look):
    """The same view on a larger sheet, if the panel on the screen is small.

    Letters and lines keep their size, so a small panel would give a crowded figure.
    """
    grow = max(1.0, _WIDTH / size[0], _HEIGHT / size[1])
    return (tuple(round(side * grow) for side in size),
            replace(look, shift=tuple(side * grow for side in look.shift)))


class FigureDialog(QDialog):
    """Works with the view as it was when it opened.

    With *volumes* it offers to save one of them, the one with the number *at*, or all.
    """

    def __init__(self, session, canvas, service=None, parent=None, volumes=(), at=0,
                 together=False):
        super().__init__(parent)
        self.setWindowTitle(tr("Save the 3D view"))
        self.session = session
        self.saved = lambda title, paths: None
        self.failed = lambda title, error: None
        self._size, self._look = _roomy((canvas.width(), canvas.height()),
                                        canvas.camera.look())
        self._project = package.snapshot(session.project)
        found = volumes or [Volume(canvas.scene(), session.file_of(session.source_id),
                                   service.volume)]
        self._volumes = [replace(volume, scene=replace(
            volume.scene, project=self._project, selection=(), marks=None, ghost=None,
            cursor=None)) for volume in found]
        self._planes = [Pictures(volume.small, image_of) if volume.small is not None else None
                        for volume in self._volumes]
        self._at, self._together = min(at, len(self._volumes) - 1), together

        self.preview = QLabel()
        self.preview.setFixedSize(*_PREVIEW)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setAccessibleName(tr("Preview"))
        self.moment = QSlider(Qt.Horizontal)
        self.moment.setRange(0, 1000)
        self.moment.setAccessibleName(tr("Moment of the video"))
        self.moment.setToolTip(tr("Look at another moment of the video"))
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setFixedWidth(_PREVIEW[0])
        self.about.setMinimumHeight(40)
        self.about.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.about.setStyleSheet("color: #999999")

        contents = self._contents()
        self.kinds = QTabWidget()
        self.kinds.addTab(self._picture_page(), tr("Picture"))
        self.kinds.addTab(self._video_page(), tr("Video"))
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText(tr("Save…"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        left = QVBoxLayout()
        left.addWidget(self.preview)
        left.addWidget(self.moment)
        left.addWidget(self.about)
        left.addWidget(self._arrangement())
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self.kinds)
        right.addWidget(QLabel(tr("What to show")))
        right.addLayout(contents, 1)
        both = QHBoxLayout()
        both.setSpacing(16)
        both.addLayout(left)
        both.addLayout(right, 1)
        column = QVBoxLayout(self)
        column.setSpacing(12)
        column.addLayout(both)
        column.addWidget(self.buttons)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.timeout.connect(self._draw)
        self.moment.valueChanged.connect(lambda _: self._changed())
        self.kinds.currentChanged.connect(lambda _: self._changed())
        self._changed()

    # -- the choices ----------------------------------------------------------------------

    def _box(self, entries, name, on_change=True):
        box = QComboBox()
        box.setAccessibleName(name)
        for title, value in entries:
            box.addItem(title, value)
        if on_change:
            box.currentIndexChanged.connect(lambda _: self._changed())
        return box

    def _tick(self, title, about, on):
        box = QCheckBox(title)
        box.setToolTip(about)
        box.setChecked(on)
        box.toggled.connect(lambda _: self._changed())
        return box

    def _contents(self):
        """The marks to draw.  They begin as in the view, and the view stays as it is."""
        self.marks = MarksList()
        self.marks.setMinimumHeight(250)
        self.marks.layout().setContentsMargins(0, 0, 0, 0)
        scene = self._scene
        sources = list(dict.fromkeys(volume.scene.source_id for volume in self._volumes))
        chosen = [item for item in self.session.selected() if hasattr(item, "source")]
        self.marks.fill(marks_of(self._project, sources), scene.shows, scene.hidden,
                        scene.only is not None, bool(chosen))
        self.marks.only.setText(tr("Only what is chosen ({chosen})", chosen=len(chosen)))
        self.marks.changed.connect(self._changed)
        self.bar = self._tick(tr("Scale bar in seconds"),
                              tr("Its length holds everywhere along the time axis"), True)
        self.legend = self._tick(tr("Legend"), tr("What the colours mean, below the picture"), True)
        column, row = QVBoxLayout(), QHBoxLayout()
        column.setSpacing(5)
        row.addWidget(self.bar)
        row.addWidget(self.legend)
        row.addStretch(1)
        column.addLayout(row)
        column.addWidget(self.marks, 1)
        return column

    @property
    def _scene(self):
        return self._volumes[self._at].scene

    def _arrangement(self):
        """What a picture and a video both have: how much is in it, and its letters."""
        page, form = self._page()
        form.setContentsMargins(0, 6, 0, 0)
        count, most = len(self._volumes), min(len(self._volumes), MOST_ON_SHEET)
        caption = self._volumes[self._at].caption
        self.which = self._box((
            (tr("One: {caption}",
                caption=caption) if len(caption) < 45 else tr("One: {caption}…",
                                                            caption=caption[:42]), ONE),
            (tr("All {count} on one sheet, in one scale", count=count) if most == count
             else tr("The first {most} of {count} on one sheet", most=most, count=count), SHEET),
            (tr("Each of the {count} in a file of its own", count=count),
             EACH)), tr("Which volumes"))
        self.which.setCurrentIndex(1 if self._together and count > 1 else 0)
        self.columns = QSpinBox()
        self.columns.setRange(0, most)
        self.columns.setSpecialValueText(tr("As fits best"))
        self.columns.setAccessibleName(tr("Columns"))
        self.columns.valueChanged.connect(lambda _: self._changed())
        if count > 1:
            form.addRow(tr("Volumes:"), self.which)
            form.addRow(tr("Columns:"), self.columns)
        self.whole = self._box(((tr("The whole volume"), True), (tr("As on the screen"), False)),
                               tr("How much of the volume"))
        self.whole.setToolTip(tr("The whole volume: nothing is cut off, also if you look from very "
                                 "near.\nAs on the screen: what goes beyond the panel is cut"))
        self.letters = self._box(_LETTERS, tr("Letters"))
        self.letters.setCurrentIndex(1)
        self.heading = QLineEdit()
        self.heading.setPlaceholderText(tr("None"))
        self.heading.setAccessibleName(tr("Title in the picture"))
        self.heading.textChanged.connect(lambda _: self._changed())
        form.addRow(tr("Shows:"), self.whole)
        form.addRow(tr("Letters:"), self.letters)
        form.addRow(tr("Title:"), self.heading)
        return page

    @staticmethod
    def _page():
        page = QWidget()
        form = QFormLayout(page)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        return page, form

    def _picture_page(self):
        page, form = self._page()
        self.times = self._box([(f"{times} ×", times) for times in (1, 2, 3, 4)], tr("Size"))
        self.times.setCurrentIndex(3)
        self.ground = self._box([(tr(name), name) for name in figure.GROUNDS], tr("Background"))
        self.shape = self._box(_SHAPES, tr("Shape"))
        form.addRow(tr("Size:"), self.times)
        form.addRow(tr("Shape:"), self.shape)
        form.addRow(tr("Background:"), self.ground)
        return page

    def _video_page(self):
        page, form = self._page()
        self.scan = self._tick(tr("The shown frame travels through the stretch"),
                               tr("The video goes through the film while one looks at it"), True)
        self.move = self._box([(title, name) for name, title in figure.CAMERA_MOVES.items()],
                              tr("Camera"))
        self.length = NumberField()
        self.length.setRange(0.5, 600)
        self.length.setDecimals(1)
        self.length.setSuffix(" s")
        long = max(seconds(scene.span[1] - scene.span[0], scene.source.fps)
                   for scene in (volume.scene for volume in self._volumes))
        self.length.setValue(min(max(long, 2), 20))
        self.length.setToolTip(tr("The stretch is {float:.1f} s long", float=float(long)))
        self.length.valueChanged.connect(lambda _: self._changed())
        self.video_size = self._box(SIZES.items(), tr("Size of the video"))
        self.rate = self._box([(tr("{rate} pictures a second",
                                   rate=rate), rate) for rate in RATES], tr("Speed"))
        self.rate.setCurrentIndex(1)
        kinds = [MP4, FRAMES, CLEAR_FRAMES, *([PRORES] if find_ffmpeg() else [])]
        self.kind = self._box([(tr(kind), kind) for kind in kinds], tr("Kind of file"))
        self.video_ground = self._box([(tr(name), name) for name in figure.GROUNDS],
                                      tr("Background"))
        self.video_ground.setCurrentIndex(1)
        self.kind.currentIndexChanged.connect(lambda _: self._match_ground())
        form.addRow(tr("Film:"), self.scan)
        form.addRow(tr("Camera:"), self.move)
        form.addRow(tr("Length:"), self.length)
        form.addRow(tr("Size:"), self.video_size)
        form.addRow(tr("Speed:"), self.rate)
        form.addRow(tr("Save as:"), self.kind)
        form.addRow(tr("Background:"), self.video_ground)
        self._match_ground()
        return page

    def _match_ground(self):
        """Offer only the backgrounds that this kind of file can have."""
        clear, box = is_transparent(self.kind.currentData()), self.video_ground
        for index, ground in enumerate(figure.GROUNDS.values()):
            box.model().item(index).setEnabled((ground.color is None) == clear)
        if not box.model().item(box.currentIndex()).isEnabled():
            box.setCurrentIndex(3 if clear else 1)

    # -- what is chosen -------------------------------------------------------------------

    def is_video(self):
        return self.kinds.currentIndex() == VIDEO

    def view(self, index=None):
        """One volume as a ``figure.View``: the one in hand, or the one with this number."""
        chosen = frozenset(self.session.selection) if self.marks.only.isChecked() else None
        one = self.which.currentData() == ONE
        scene = self._volumes[self._at if index is None else index].scene
        scene = replace(scene, shows=self.marks.shows(), hidden=self.marks.hidden(),
                        only=chosen, bar=self.bar.isChecked(), roomy=True,
                        reach=None if one else scene.reach)
        ground = self.video_ground if self.is_video() else self.ground
        # Large letters are a small sheet that is drawn larger
        letters = self._lettering()
        size = tuple(round(side / letters) for side in self._size)
        look = replace(self._look, shift=tuple(side / letters for side in self._look.shift))
        return figure.View(
            scene, look, size, figure.GROUNDS[ground.currentData()], self.legend.isChecked(),
            whole=self.whole.currentData() or not one, title=self.heading.text(),
            shape=None if self.is_video() else self.shape.currentData())

    def sheet(self):
        """All volumes together as a ``figure.Sheet``."""
        volumes = self._volumes[:MOST_ON_SHEET]
        return figure.Sheet(
            tuple(replace(self.view(index), title="", shape=None)
                  for index in range(len(volumes))),
            tuple(volume.caption for volume in volumes), self.columns.value(),
            self.heading.text(), self.legend.isChecked(),
            None if self.is_video() else self.shape.currentData())

    def is_sheet(self):
        return self.which.currentData() == SHEET

    def scale(self, times=None):
        """How large a pixel of the sheet becomes in the picture."""
        return (times or self.times.currentData()) * self._lettering()

    def _lettering(self):
        """How much larger than on the screen letters are; more if many volumes share a page."""
        columns = 1
        if self.is_sheet():
            count = len(self._volumes[:MOST_ON_SHEET])
            columns = min(count, self.columns.value() or math.ceil(math.sqrt(count)))
        return self.letters.currentData() * math.sqrt(columns)

    def video_move(self):
        return figure.Move(self.move.currentData(), self.scan.isChecked(), self.length.value(),
                           self.rate.currentData())

    # -- the preview ------------------------------------------------------------------------

    def _changed(self):
        if hasattr(self, "_later"):
            self._later.start(30)

    def _draw(self):
        """The figure in small, with the small pictures that are there already."""
        allow(self.columns, self.is_sheet(), tr("Only for a sheet of several pictures"))
        allow(self.whole, self.which.currentData() == ONE, tr("Only for one picture"))
        view, ratio = self.view(), self.devicePixelRatioF()
        room = [round(side * ratio) for side in _PREVIEW]
        self.moment.setVisible(self.is_video())
        if self.is_sheet():
            image, drawing = self._draw_sheet(room)
        elif self.is_video():
            pixels = self.video_size.currentData()
            shrink = min(side / whole for side, whole in zip(room, pixels))
            pixels = [max(1, round(side * shrink)) for side in pixels]
            move = self.video_move()
            view, times, entries = figure.fitted(view, move, pixels)
            view = move.at(view, round((move.count - 1) * self.moment.value() / 1000))
            image, drawing = figure.draw(view, pixels, times, self._planes[self._at],
                                         entries)
        else:
            view, (width, height), entries = figure.still(view, 1)
            times = min(room[0] / width, room[1] / height)
            pixels = max(1, int(width * times)), max(1, int(height * times))
            image, drawing = figure.draw(view, pixels, times, self._planes[self._at],
                                         entries)
            for index in range(self.times.count()):
                size = figure.still(self.view(), self.scale(self.times.itemData(index)))[1]
                self.times.setItemText(index, tr("{} ×  ({} × {} pixels)").format(
                    self.times.itemData(index), *size))
        self.preview.setPixmap(self._on_ground(image, view.ground, ratio))
        self.about.setText(self._say(view, drawing))
        allow(self.buttons.button(QDialogButtonBox.Save),
              not self.is_video() or self.scan.isChecked()
              or self.move.currentData() != figure.STILL,
              tr("Nothing moves yet: choose a movement, or let the frame travel"))

    def _draw_sheet(self, room):
        sheet, planes = self.sheet().settled(), self._planes[:MOST_ON_SHEET]
        if self.is_video():
            wanted, move = self.video_size.currentData(), self.video_move()
            sheet, plan, _ = figure.fitted_sheet(sheet, move, wanted)
            sheet = sheet.at(move, round((move.count - 1) * self.moment.value() / 1000))
        else:
            plan = figure.plan_sheet(sheet)
            for index in range(self.times.count()):
                size = figure.sheet_pixels(plan, self.scale(self.times.itemData(index)))
                self.times.setItemText(index, tr("{} ×  ({} × {} pixels)").format(
                    self.times.itemData(index), *size))
        times = min(side / whole for side, whole in zip(room, plan.size))
        return figure.draw_sheet(sheet, plan, figure.sheet_pixels(plan, times), times, planes)

    @staticmethod
    def _on_ground(image, ground, ratio):
        """A transparent picture on squares, light or dark like what it is made for."""
        pixmap = QPixmap(image.size())
        if ground.color is None:
            dark = ground.inks is figure.SCREEN
            pixmap.fill(style.PANEL if dark else Qt.white)
            side = round(8 * ratio)
            with QPainter(pixmap) as painter:
                for y in range(0, image.height(), side):
                    for x in range(y // side % 2 * side, image.width(), 2 * side):
                        painter.fillRect(x, y, side, side, style.LINE if dark else "#e4e4e4")
                painter.drawImage(0, 0, image)
        else:
            pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        return pixmap

    def _say(self, view, drawing):
        if self.is_video() and not self.scan.isChecked() \
                and self.move.currentData() == figure.STILL:
            return tr("Nothing moves yet. Let the frame travel, or choose a move for the camera.")
        if view.scene.bar and drawing.bar is None:
            return tr("There is no scale bar, because time runs towards you in this view.")
        return (tr("The preview uses small pictures. The file is made from the film itself, in "
                   "full sharpness."))

    # -- saving -----------------------------------------------------------------------------

    def ask_for_folder(self):
        before = load_setting(_FOLDER, "") or os.path.dirname(self.session.path or "")
        return QFileDialog.getExistingDirectory(
            self, tr("Where to save the {value}",
                     value='video' if self.is_video() else 'picture'), before)

    def accept(self):
        folder = self.ask_for_folder()
        if not folder:
            return
        save_setting(_FOLDER, folder)
        self.save(folder)
        super().accept()

    def save(self, folder):
        kind = self.which.currentData()
        if kind == SHEET:
            volumes = self._volumes[:MOST_ON_SHEET]
            paths, name = [volume.path for volume in volumes], self.heading.text().strip()
            self._save(partial(figure.save_sheet_video if self.is_video() else figure.save_sheet,
                               paths, folder, package.file_name(name or tr("Sections 3D")),
                               self.sheet()))
            return
        for index in [self._at] if kind == ONE else range(len(self._volumes)):
            volume = self._volumes[index]
            title = volume.scene.source.title
            if title == os.path.basename(volume.path):
                title = os.path.splitext(title)[0]
            if len(self._volumes) > 1:
                start = clock(volume.scene.span[0], volume.scene.source.fps)
                title = f"{title} {start.replace(':', '.')}"
            self._save(partial(figure.save_video if self.is_video() else figure.save_still,
                               volume.path, folder, package.file_name(f"{title} 3D"),
                               self.view(index)))

    def _save(self, work):
        title = tr("Video") if self.is_video() else tr("Picture")
        if self.is_video():
            work = partial(work, self.video_move(), self.video_size.currentData(),
                           self.kind.currentData())
        else:
            work = partial(work, self.scale())
        saved, failed = self.saved, self.failed
        self.session.exports.add(tr("Saving the {lower}", lower=title.lower()), work,
                                 saved=lambda path: saved(title, [path]),
                                 failed=lambda error: failed(title, error))
