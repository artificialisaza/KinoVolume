"""Asks what kind of video is wanted and shows how it gets on."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from export import blender_scene
from ui.preview.blender_job import BLENDER, BlenderJob
from ui.preview.captions import Captions
from ui.preview.render_video import RATES, SIZES, SpinAndScan, VideoJob, VideoSettings
from ui.preview.video_recorder import (
    CLEAR_FRAMES, FRAMES, MP4, PRORES, find_ffmpeg, is_transparent,
)
from ui.widgets.allow import allow, hold
from ui.widgets.choice import Choice
from ui.widgets.number_field import NumberField
from utils.captures import captures_name
from utils.language import counted, tr
from utils.reveal import BUTTON_TEXT, reveal

_KINDS = {
    MP4: tr("H.264. Plays everywhere and is small"),
    FRAMES: tr("One picture for each moment, without any loss, for editing programs"),
    CLEAR_FRAMES: tr("Only the volume, to be put over something else"),
    PRORES: tr("Only the volume, as one large file for editing programs"),
    BLENDER: tr("The volume with its camera move, to go on working in Blender, a free 3D program"),
}
_BACKGROUNDS = {"As in the view": None, "Black": "#000000", "White": "#ffffff",
                "Grey": "#808080"}
_PICTURE = QSize(480, 270)


def _duration(seconds):
    seconds = max(0, round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return tr("{value} min {value2:02d} s", value=seconds // 60, value2=seconds % 60)
    return tr("{value} h {value2:02d} min", value=seconds // 3600, value2=seconds % 3600 // 60)


def _pixmap(picture, size):
    """A picture as RGB or RGBA array, as large as fits into *size*."""
    height, width, channels = picture.shape
    kind = QImage.Format_RGB888 if channels == 3 else QImage.Format_RGBA8888
    data = picture.tobytes()
    image = QImage(data, width, height, channels * width, kind)
    return QPixmap.fromImage(image).scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def _saved_scenes(job):
    count = len(job.saved)
    if job.by_hand:
        folders = tr("a folder") if count == 1 else tr("{count} folders", count=count)
        return (tr("Saved {folders} in {place}. {by_hand}. “Read me.txt” says how to open the "
                   "scene in Blender.", folders=folders, place=captures_name(),
                   by_hand=job.by_hand))
    scenes = tr("the scene") if count == 1 else tr("{count} scenes", count=count)
    return tr("Saved {scenes} in {place}. A double click opens it in Blender.", scenes=scenes,
              place=captures_name())


class RenderDialog(QDialog):
    def __init__(self, view, director, panel, spinning, scanning, kind=None):
        super().__init__(panel.window())
        self.setWindowTitle(tr("Render video"))
        self._view, self._director, self._panel = view, director, panel
        self._before = view.camera.goal()
        self.job = None
        self._last_each = None        # seconds for one picture, from the last test
        settings = panel.settings
        layout = QVBoxLayout(self)
        columns = QHBoxLayout()
        columns.setSpacing(18)
        layout.addLayout(columns)
        self._options = QWidget()
        columns.addWidget(self._options)
        form = QFormLayout(self._options)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.what = QComboBox()
        self._fill_what()
        form.addRow(tr("Film:"), self.what)
        moving = QHBoxLayout()
        self.spin = QCheckBox(tr("Spin"))
        self.spin.setChecked(spinning)
        self.scan = QCheckBox(tr("Scan"))
        self.scan.setChecked(scanning)
        self.scan.setToolTip(tr("Let the frame travel, from the start of its way"))
        allow(self.scan, view.scan.on, tr("Switch on “Scan” in the 3D View first"))
        moving.addWidget(self.spin)
        moving.addWidget(self.scan)
        moving.addStretch()
        self._moving = QWidget()
        moving.setContentsMargins(0, 0, 0, 0)
        self._moving.setLayout(moving)
        form.addRow(tr("Moving:"), self._moving)
        self.length = NumberField()
        self.length.setRange(0.1, 3600)
        self.length.setDecimals(1)
        self.length.setSuffix(" s")
        form.addRow(tr("Length:"), self.length)

        self.size_box = QComboBox()
        largest = director.largest_side()
        for name, size in SIZES.items():
            self.size_box.addItem(tr(name), size)
            if max(size) > largest:
                item = self.size_box.model().item(self.size_box.count() - 1)
                item.setEnabled(False)
                item.setToolTip(tr("Too large for this graphics card"))
        self._choose_size(settings.size)
        form.addRow(tr("Size:"), self.size_box)
        self.fps = QComboBox()
        for rate in RATES:
            self.fps.addItem(tr("{rate} pictures per second", rate=rate), rate)
        self.fps.setCurrentIndex(RATES.index(settings.fps))
        form.addRow(tr("Speed:"), self.fps)
        self.kind = Choice()
        for name, tip in _KINDS.items():
            if name != PRORES or find_ffmpeg():
                self.kind.addItem(name)
                self.kind.setItemData(self.kind.count() - 1, tip, Qt.ToolTipRole)
        self.kind.setCurrentText(kind or settings.kind)
        form.addRow(tr("File:"), self.kind)
        self.background = QComboBox()
        for name, color in _BACKGROUNDS.items():
            self.background.addItem(tr(name), color)
        self.background.setCurrentIndex(self.background.findData(settings.background))
        form.addRow(tr("Background:"), self.background)

        captions = settings.captions
        self.title = QLineEdit(captions.title)
        self.title.setPlaceholderText(tr("None"))
        form.addRow(tr("Title:"), self.title)
        self.credit = QLineEdit(captions.credit)
        self.credit.setPlaceholderText(tr("None"))
        form.addRow(tr("Credit:"), self.credit)
        shown = QHBoxLayout()
        shown.setContentsMargins(0, 0, 0, 0)
        self.number = QCheckBox(tr("Frame"))
        self.number.setChecked(captions.number)
        self.timecode = QCheckBox(tr("Timecode"))
        self.timecode.setChecked(captions.timecode)
        self.ruler = QCheckBox(tr("Time ruler"))
        self.ruler.setChecked(captions.ruler)
        for box in (self.number, self.timecode, self.ruler):
            shown.addWidget(box)
        shown.addStretch()
        self._place = QWidget()
        self._place.setLayout(shown)
        form.addRow(tr("Show:"), self._place)
        fades = QHBoxLayout()
        self.fade_in, self.fade_out = NumberField(), NumberField()
        for text, box, value in ((tr("in"), self.fade_in, captions.fade_in),
                                 (tr("out"), self.fade_out, captions.fade_out)):
            box.setRange(0, 10)
            box.setDecimals(1)
            box.setSingleStep(0.5)
            box.setSuffix(" s")
            box.setSpecialValueText(tr("None"))
            box.setValue(value)
            box.setAccessibleName(tr("Fade {words}", words=text))
            fades.addWidget(QLabel(text))
            fades.addWidget(box)
        fades.addStretch()
        self._fades = QWidget()
        fades.setContentsMargins(0, 0, 0, 0)
        self._fades.setLayout(fades)
        form.addRow(tr("Fade:"), self._fades)

        side = QVBoxLayout()
        columns.addLayout(side, 1)
        self.picture = QLabel(tr("Test it to see a few pictures"))
        self.picture.setObjectName("infoLabel")
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setMinimumSize(_PICTURE)
        side.addWidget(self.picture, 1)
        self.strip = QLabel()
        self.strip.setAlignment(Qt.AlignCenter)
        self.strip.setMinimumHeight(64)
        side.addWidget(self.strip)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(34)
        side.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        side.addWidget(self.progress)

        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.test_button = QPushButton(tr("Test 5 Pictures"))
        self.test_button.clicked.connect(lambda: self.start(test=True))
        buttons.addWidget(self.test_button)
        self.reveal_button = QPushButton(BUTTON_TEXT)
        self.reveal_button.clicked.connect(lambda: reveal(self.job.saved[-1]))
        self.reveal_button.setVisible(False)
        buttons.addWidget(self.reveal_button)
        buttons.addStretch()
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.render_button = QPushButton(tr("Render"))
        self.render_button.setDefault(True)
        self.render_button.clicked.connect(lambda: self.start())
        buttons.addWidget(self.render_button)

        self.what.currentIndexChanged.connect(self._on_what)
        self.spin.toggled.connect(self._usual_length)
        self.scan.toggled.connect(self._usual_length)
        for box in (self.what, self.size_box, self.fps, self.kind):
            box.currentIndexChanged.connect(self._show_estimate)
        for box in (self.spin, self.scan):
            box.toggled.connect(self._show_estimate)
        self.length.valueChanged.connect(self._show_estimate)
        self.size_box.currentIndexChanged.connect(self._on_size)
        self.kind.name_changed.connect(self._on_kind)
        if (spinning or scanning) and not director.active:
            self.what.setCurrentIndex(self.what.findData("set"))
        self._usual_length()
        self._on_what()
        self._on_kind()

    # --- what is wanted ----------------------------------------------------------------

    def _fill_what(self):
        move = self._panel.move_now
        if move.keyframes:
            self.what.addItem(tr("This move: {name}", name=move.name), "move")
        self.what.addItem(tr("Spin and scan as they are set"), "set")
        names = self._panel.shelf().names()
        for name in names:
            self.what.addItem(tr("Saved: {name}", name=name), ("saved", name))
        if len(names) > 1:
            self.what.addItem(tr("All {names} saved moves, one after the other",
                                 names=len(names)), "all")

    def _choose_size(self, size):
        """The last size if it has the shape of the frame in the view."""
        aspect = self._director.aspect
        sizes = [self.size_box.itemData(i) for i in range(self.size_box.count())]
        for i, one in sorted(enumerate(sizes), key=lambda item: item[1] != tuple(size)):
            if aspect is None or abs(one[0] / one[1] - aspect) < 0.01:
                self.size_box.setCurrentIndex(i)
                return

    def films(self):
        """The chosen moves, ready for this volume."""
        what, shelf = self.what.currentData(), self._panel.shelf()
        dims = self._view.dims()
        if what == "move":
            return [self._panel.move_now]
        if what == "all":
            return [shelf.get(name).fitted_to(dims) for name in shelf.names()]
        if what != "set":
            return [shelf.get(what[1]).fitted_to(dims)]
        return [SpinAndScan(self._view, self._director.pose_in_view(), self.length.value(),
                            self.spin.isChecked(), self.scan.isChecked())]

    def settings(self):
        return VideoSettings(
            size=tuple(self.size_box.currentData()), fps=self.fps.currentData(),
            kind=self.kind.currentText(), background=self.background.currentData(),
            captions=Captions(
                self.title.text(), self.credit.text(), self.number.isChecked(),
                self.timecode.isChecked(), self.ruler.isChecked(),
                self.fade_in.value(), self.fade_out.value()))

    def _on_what(self, *_):
        as_set = self.what.currentData() == "set"
        hold(self._moving, as_set, tr("A camera move brings its own"))
        allow(self.length, as_set, tr("A camera move has its own length"))
        films = self.films()
        if as_set:
            self._usual_length()
        else:
            self._set_length(sum(film.length for film in films))
        travels = self._view.scan.on or any(film.uses("scan") for film in films)
        self._place.setEnabled(travels and not self._for_blender())
        self._place.setToolTip(
            tr("Not part of a Blender scene") if self._for_blender()
            else "" if travels else tr("Needs a scan: these belong to the travelling frame"))
        self._show_estimate()

    def _for_blender(self):
        return self.kind.currentText() == BLENDER

    def _on_kind(self, *_):
        blender = self._for_blender()
        allow(self.background, not is_transparent(self.kind.currentText()),
              tr("This kind of file has no background: it is see-through"))
        for box in (self.title, self.credit, self._fades):
            box.setEnabled(not blender)
            box.setToolTip(tr("Not part of a Blender scene") if blender else "")
        self._on_what()
        self.render_button.setText(tr("Save scene") if blender else tr("Render"))
        self.setWindowTitle(tr("Save for Blender") if blender else tr("Render video"))

    def _usual_length(self, *_):
        if self.what.currentData() == "set":
            self._set_length(SpinAndScan.usual_length(
                self._view, self.spin.isChecked(), self.scan.isChecked()))

    def _set_length(self, seconds):
        self.length.blockSignals(True)
        self.length.setValue(seconds)
        self.length.blockSignals(False)

    def _count(self):
        return sum(len(film.times(self.fps.currentData())) for film in self.films())

    def _on_size(self, *_):
        width, height = self.size_box.currentData()
        self._panel.set_shape(width / height)
        self._last_each = None
        self._show_estimate()

    def _show_estimate(self, *_):
        if self.job is not None and self.job.running:
            return
        text = tr("{count} pictures.", count=self._count())
        if self._for_blender():
            text += (tr(" The scene is as detailed as “Quality” in the 3D view.")
                     if blender_scene.find_blender() else
                     tr(" Blender wasn't found on this computer, so you get a folder and a note "
                        "on how to open it in Blender."))
        elif self._last_each is not None:
            text += tr(" Will take about {duration}.",
                       duration=_duration(self._count() * self._last_each))
        self.status.setText(text)

    # --- rendering ------------------------------------------------------------------------

    def start(self, test=False):
        settings = self.settings()
        if not test:
            self._panel.settings = settings
        if self._for_blender() and not test:
            self.job = BlenderJob(self._view, self._director, self.films(), settings,
                                  self._view.captures_dir())
        else:
            self.job = VideoJob(self._view, self._director, self.films(), settings,
                                self._view.captures_dir(), test=test)
        self.job.progressed.connect(self._on_progress)
        self.job.finished.connect(self._on_finished)
        self.strip.clear()
        self.reveal_button.setVisible(False)
        self.progress.setRange(0, self.job.total)
        self.progress.setValue(0)
        self._show_running(True)
        self.job.start()

    def _show_running(self, running):
        wait = tr("Wait until the video is finished, or cancel it.")
        hold(self._options, not running, wait)
        self.progress.setVisible(running)
        for button in (self.test_button, self.render_button):
            allow(button, not running, wait)
        self.close_button.setText(tr("Cancel") if running else tr("Close"))

    def _on_progress(self):
        job = self.job
        self.progress.setMaximum(job.total)
        self.progress.setValue(job.done)
        blender = isinstance(job, BlenderJob)
        text = job.stage if blender else tr("Picture {done} of {total}", done=job.done,
                                            total=job.total)
        number, count = job.film_number()
        if count > 1:
            text += tr(", film {number} of {count}: {film_name}", number=number, count=count,
                       film_name=job.film_name())
        if blender:
            self.status.setText(f"{text}…")
            return
        left = job.seconds_left()
        if job.done == job.total:
            text += tr(". Saving…")
        elif left is not None:
            text += tr(". About {duration} left", duration=_duration(left))
        self.status.setText(text)
        self.picture.setPixmap(_pixmap(job.last, self.picture.size()))

    def _on_finished(self):
        job = self.job
        self._panel.show_again(self._before)
        self._show_running(False)
        if job.pictures:
            self._last_each = job.seconds_each()
            self._show_strip(job.pictures)
        if job.error:
            self.status.setText(job.error)
        elif job.cancelled:
            text = tr("Cancelled.")
            if job.saved:
                text += tr(" {saved} finished before that and were kept.", saved=len(job.saved))
            self.status.setText(text)
        elif job.pictures:
            self._show_estimate()
        elif isinstance(job, BlenderJob):
            self.status.setText(_saved_scenes(job))
        else:
            films = counted(len(job.saved), "1 video", "{n} videos")
            self.status.setText(tr("Saved {films} in {place}.", films=films,
                                   place=captures_name()))
        if job.missing:
            self.status.setText(
                tr("{words} In {missing} pictures the travelling frame couldn't be read, so they "
                   "show the nearest one.", words=self.status.text(), missing=job.missing))
        self.reveal_button.setVisible(bool(job.saved))

    def _show_strip(self, pictures):
        """The test pictures beside each other."""
        ratio = self.devicePixelRatioF()
        room = max(200, self.picture.width())
        each = QSize(round((room - 4 * (len(pictures) - 1)) / len(pictures) * ratio),
                     round(64 * ratio))
        small = [_pixmap(picture, each) for picture in pictures]
        gap = round(4 * ratio)
        result = QPixmap(sum(p.width() + gap for p in small) - gap,
                         max(p.height() for p in small))
        result.fill(Qt.transparent)
        painter, x = QPainter(result), 0
        for one in small:
            painter.drawPixmap(x, 0, one)
            x += one.width() + gap
        painter.end()
        result.setDevicePixelRatio(ratio)
        self.strip.setPixmap(result)

    def stop(self, reason):
        """End it from outside."""
        self._cancel()
        self.status.setText(reason)
        super().reject()

    def _cancel(self):
        if self.job is not None:
            self.job.cancel()

    def reject(self):
        """The close button, Escape or the window's own button."""
        if self.job is not None and self.job.running:
            self._cancel()
        else:
            super().reject()

    def closeEvent(self, event):
        self._cancel()
        super().closeEvent(event)
