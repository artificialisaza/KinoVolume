"""Asks how to save the 3D view: as a picture or as a video, and with what in it."""

import os
from dataclasses import replace
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QSlider, QTabWidget, QVBoxLayout, QWidget)

from lab import package
from lab.units import seconds
from ui.lab import figure, style
from ui.lab.boxes import Pictures
from ui.lab.canvas import image_of
from ui.preview.render_video import RATES, SIZES
from ui.preview.video_recorder import (
    CLEAR_FRAMES, FRAMES, MP4, PRORES, find_ffmpeg, is_transparent)
from utils.settings import load_setting, save_setting

PICTURE, VIDEO = range(2)
_FOLDER = "lab_export_folder"
_PREVIEW = 460, 300
_WIDTH, _HEIGHT = 800, 500      # pixels of the screen that a figure has at least
_SHOWS = (("sections", "Sections", "The sections of all tracks that are shown"),
          ("groups", "Groups", "The stretches that belong to a group"),
          ("measurements", "Measurements", "Points, regions, paths and time spans"),
          ("cuts", "Cuts", "A short line at each cut"),
          ("names", "Names", "The names of all these"))


def _roomy(size, look):
    """The same view on a larger sheet, if the panel on the screen is small.

    Letters and lines keep their size, so a small panel would give a crowded figure.
    """
    grow = max(1.0, _WIDTH / size[0], _HEIGHT / size[1])
    return (tuple(round(side * grow) for side in size),
            replace(look, shift=tuple(side * grow for side in look.shift)))


class FigureDialog(QDialog):
    """Works with the view as it was when it opened."""

    def __init__(self, session, canvas, service, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Save the 3D view")
        self.session = session
        self.saved = lambda title, paths: None
        self.failed = lambda title, error: None
        self._size, self._look = _roomy((canvas.width(), canvas.height()),
                                        canvas.camera.look())
        self._project = package.snapshot(session.project)
        self._scene = replace(canvas.scene(), project=self._project, selection=())
        self._path = session.file_of(session.source_id)
        self._pictures = Pictures(service.volume, image_of) if service.volume else None

        self.preview = QLabel()
        self.preview.setFixedSize(*_PREVIEW)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setAccessibleName("Preview")
        self.moment = QSlider(Qt.Horizontal)
        self.moment.setRange(0, 1000)
        self.moment.setAccessibleName("Moment of the video")
        self.moment.setToolTip("Look at another moment of the video")
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setStyleSheet("color: #999999")

        self.shows, contents = self._contents()
        self.kinds = QTabWidget()
        self.kinds.addTab(self._picture_page(), "Picture")
        self.kinds.addTab(self._video_page(), "Video")
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText("Save…")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        left = QVBoxLayout()
        left.addWidget(self.preview)
        left.addWidget(self.moment)
        left.addWidget(self.about)
        left.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self.kinds)
        right.addWidget(QLabel("What to show"))
        right.addLayout(contents)
        right.addStretch(1)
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
        column, boxes, row = QVBoxLayout(), {}, None
        column.setSpacing(5)
        names = [*_SHOWS, ("bar", "Scale bar in seconds", "Its length holds everywhere "
                                                          "along the time axis"),
                 ("legend", "Legend", "What the colours mean, below the picture")]
        for number, (name, title, about) in enumerate(names):
            if number % 2 == 0:
                row = QHBoxLayout()
                column.addLayout(row)
            boxes[name] = self._tick(title, about, name in self._scene.shows
                                     or name in ("bar", "legend"))
            row.addWidget(boxes[name], 1)
        self.only = self._tick("", "Leave out all other sections and measurements", False)
        count = len([item for item in self.session.selected() if hasattr(item, "source")])
        self.only.setText(f"Only what is chosen ({count})")
        self.only.setEnabled(bool(count))
        row.addWidget(self.only, 1)
        return boxes, column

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
        self.times = self._box([(f"{times} ×", times) for times in (1, 2, 3, 4)], "Size")
        self.times.setCurrentIndex(3)
        self.ground = self._box([(name, name) for name in figure.GROUNDS], "Background")
        form.addRow("Size:", self.times)
        form.addRow("Background:", self.ground)
        return page

    def _video_page(self):
        page, form = self._page()
        self.scan = self._tick("The shown frame travels through the stretch",
                               "The video goes through the film while one looks at it", True)
        self.move = self._box([(name, name) for name in figure.CAMERA_MOVES], "Camera")
        self.length = QDoubleSpinBox()
        self.length.setRange(0.5, 600)
        self.length.setDecimals(1)
        self.length.setSuffix(" s")
        long = seconds(self._scene.span[1] - self._scene.span[0], self._scene.source.fps)
        self.length.setValue(min(max(long, 2), 20))
        self.length.setToolTip(f"The stretch is {float(long):.1f} s long")
        self.length.valueChanged.connect(lambda _: self._changed())
        self.video_size = self._box(SIZES.items(), "Size of the video")
        self.rate = self._box([(f"{rate} pictures a second", rate) for rate in RATES], "Speed")
        self.rate.setCurrentIndex(1)
        kinds = [MP4, FRAMES, CLEAR_FRAMES, *([PRORES] if find_ffmpeg() else [])]
        self.kind = self._box([(kind, kind) for kind in kinds], "Kind of file")
        self.video_ground = self._box([(name, name) for name in figure.GROUNDS], "Background")
        self.video_ground.setCurrentIndex(1)
        self.kind.currentIndexChanged.connect(lambda _: self._match_ground())
        form.addRow("Film:", self.scan)
        form.addRow("Camera:", self.move)
        form.addRow("Length:", self.length)
        form.addRow("Size:", self.video_size)
        form.addRow("Speed:", self.rate)
        form.addRow("Save as:", self.kind)
        form.addRow("Background:", self.video_ground)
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

    def view(self):
        ticked = {name for name, box in self.shows.items() if box.isChecked()}
        chosen = frozenset(self.session.selection) if self.only.isChecked() else None
        scene = replace(self._scene, shows=frozenset(ticked - {"bar", "legend"}), only=chosen,
                        bar="bar" in ticked, roomy=True)
        ground = self.video_ground if self.is_video() else self.ground
        return figure.View(scene, self._look, self._size,
                           figure.GROUNDS[ground.currentData()], "legend" in ticked)

    def video_move(self):
        return figure.Move(self.move.currentData(), self.scan.isChecked(), self.length.value(),
                           self.rate.currentData())

    # -- the preview ------------------------------------------------------------------------

    def _changed(self):
        if hasattr(self, "_later"):
            self._later.start(30)

    def _draw(self):
        """The figure in small, with the small pictures that are there already."""
        view, ratio = self.view(), self.devicePixelRatioF()
        room = [round(side * ratio) for side in _PREVIEW]
        self.moment.setVisible(self.is_video())
        if self.is_video():
            pixels = self.video_size.currentData()
            shrink = min(side / whole for side, whole in zip(room, pixels))
            pixels = [max(1, round(side * shrink)) for side in pixels]
            move = self.video_move()
            view, times, entries = figure.fitted(view, move, pixels)
            view = move.at(view, round((move.count - 1) * self.moment.value() / 1000))
            image, drawing = figure.draw(view, pixels, times, self._pictures, entries)
        else:
            view, (width, height), entries = figure.still(view, 1)
            times = min(room[0] / width, room[1] / height)
            pixels = max(1, int(width * times)), max(1, int(height * times))
            image, drawing = figure.draw(view, pixels, times, self._pictures, entries)
            for index in range(self.times.count()):
                size = figure.still(self.view(), self.times.itemData(index))[1]
                self.times.setItemText(index, "{} ×  ({} × {} pixels)".format(
                    self.times.itemData(index), *size))
        self.preview.setPixmap(self._on_ground(image, view.ground, ratio))
        self.about.setText(self._say(view, drawing))
        self.buttons.button(QDialogButtonBox.Save).setEnabled(
            not self.is_video() or self.scan.isChecked()
            or self.move.currentData() != figure.STILL)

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
            return "Nothing moves yet. Let the frame travel, or choose a move for the camera."
        if view.scene.bar and drawing.bar is None:
            return "There is no scale bar, because time runs towards you in this view."
        return ("The preview uses small pictures. The file is made from the film itself, in full "
                "sharpness.")

    # -- saving -----------------------------------------------------------------------------

    def ask_for_folder(self):
        before = load_setting(_FOLDER, "") or os.path.dirname(self.session.path or "")
        return QFileDialog.getExistingDirectory(
            self, f"Where to save the {'video' if self.is_video() else 'picture'}", before)

    def accept(self):
        folder = self.ask_for_folder()
        if not folder:
            return
        save_setting(_FOLDER, folder)
        self.save(folder)
        super().accept()

    def save(self, folder):
        title = self._scene.source.title
        if title == os.path.basename(self._path):
            title = os.path.splitext(title)[0]
        view, name = self.view(), package.file_name(f"{title} 3D")
        if self.is_video():
            title = "Video"
            work = partial(figure.save_video, self._path, folder, name, view, self.video_move(),
                           self.video_size.currentData(), self.kind.currentData())
        else:
            title = "Picture"
            work = partial(figure.save_still, self._path, folder, name, view,
                           self.times.currentData())
        self.session.exports.add(f"Saving the {title.lower()}", work,
                                 saved=lambda path: self.saved(title, [path]),
                                 failed=lambda error: self.failed(title, error))
