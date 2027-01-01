"""Panels at the left of the 3D view: views and zoom, spinning, clipping, sound."""

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider,
    QSpinBox, QVBoxLayout,
)

from ui.preview.camera_controller import SPIN_AXES
from ui.preview.clipping import AXES
from ui.preview.sound_picture import KINDS
from ui.preview.sound_wall import PLACES
from ui.sidebar.quiet import quiet
from ui.widgets.choice import Choice
from ui.widgets.floating_panel import FloatingPanel
from utils.language import tr

#: name -> (text, key)
VIEW_BUTTONS = {
    "front": (tr("Front"), "1"), "back": (tr("Back"), "2"),
    "left": (tr("Left"), "3"), "right": (tr("Right"), "4"),
    "top": (tr("Top"), "5"), "bottom": (tr("Bottom"), "6"),
    "home": (tr("Three-quarter"), "0"), "fit": (tr("Fit"), "F"),
}


def panel_style(name):
    """The look of a panel over the 3D view, whose object name is *name*."""
    return "\n".join(f"#{name} {rule}" for rule in (
        "QLabel { background: transparent; color: #ccc; font-size: 11px; }",
        "QCheckBox { background: transparent; color: #ccc; font-size: 11px; }",
        "QSlider { background: transparent; }",
        "QSlider::groove:horizontal { height: 4px; background: #444; border-radius: 2px; }",
        "QSlider::handle:horizontal { background: #703030; width: 10px; margin: -4px 0; border-radius: 5px; }",
        "QSlider::sub-page:horizontal { background: #703030; border-radius: 2px; }",
        "QComboBox { background: #323232; font-size: 11px; border: 1px solid #555; padding: 2px 4px; }",
        "QSpinBox { background: #323232; font-size: 11px; border: 1px solid #555; padding: 2px 4px; }",
        "QPushButton { background: #323232; font-size: 11px; border: 1px solid #555; padding: 2px 6px; }",
        "QPushButton:checked { background: #703030; }",
        "QPushButton#closePanel { min-height: 0; padding: 0; }",
    ))


def _slider(low, high, value, name, tip=""):
    slider = QSlider(Qt.Horizontal)
    slider.setRange(low, high)
    slider.setValue(value)
    slider.setMinimumWidth(130)
    slider.setAccessibleName(name)
    slider.setToolTip(tip)
    return slider


class ViewPanel(FloatingPanel):
    """Title, close button and a grid for the controls."""

    closed = Signal()

    def __init__(self, title, name, parent):
        super().__init__(parent, over_3d=True)
        self.setObjectName(name)
        self.setStyleSheet(panel_style(name))
        self.setVisible(False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(4)
        head = QHBoxLayout()
        head.addWidget(QLabel(f"<b>{title}</b>"))
        head.addStretch()
        close = QPushButton("×")
        close.setObjectName("closePanel")
        close.setFixedSize(20, 18)
        close.setAccessibleName(tr("Close {title}", title=title))
        close.setFocusPolicy(Qt.NoFocus)
        close.clicked.connect(self.closed)
        head.addWidget(close)
        outer.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(4)
        self.grid.setVerticalSpacing(4)
        self.grid.setColumnStretch(1, 1)
        outer.addLayout(self.grid)

    def row(self, text, widget, note=None):
        """Add a labelled control, with a changing *note* after it."""
        at = self.grid.rowCount()
        self.grid.addWidget(QLabel(text), at, 0)
        self.grid.addWidget(widget, at, 1)
        if note is not None:
            note.setFixedWidth(48)
            self.grid.addWidget(note, at, 2)

    def wide(self, item):
        """Add a control or layout across the whole panel."""
        add = self.grid.addLayout if isinstance(item, QHBoxLayout) else self.grid.addWidget
        add(item, self.grid.rowCount(), 0, 1, 3)


class ViewsPanel(ViewPanel):
    """Named views, projection and how zooming feels."""

    view_chosen = Signal(str)
    parallel_changed = Signal(bool)

    def __init__(self, settings, parent):
        super().__init__(tr("Views and navigation"), "viewsPanel", parent)
        self._settings = settings
        names = list(VIEW_BUTTONS)
        for pair in zip(names[::2], names[1::2]):
            buttons = QHBoxLayout()
            buttons.setSpacing(4)
            for name in pair:
                text, key = VIEW_BUTTONS[name]
                button = QPushButton(f"{text}  ({key})")
                button.setFocusPolicy(Qt.NoFocus)
                button.clicked.connect(lambda _=False, n=name: self.view_chosen.emit(n))
                buttons.addWidget(button, 1)
            self.wide(buttons)
        self.parallel = QCheckBox(tr("Parallel view  (P)"))
        self.parallel.setToolTip(
            tr("Without perspective: equal lengths look equal wherever they are"))
        self.parallel.toggled.connect(self.parallel_changed)
        self.wide(self.parallel)

        self._speed_note = QLabel()
        self.speed = _slider(25, 300, round(settings.zoom_speed * 100), tr("Zoom speed"),
                             tr("How fast the wheel, pinching and dragging zoom"))
        self.speed.valueChanged.connect(self._on_speed)
        self.speed.sliderReleased.connect(settings.save)
        self.row(tr("Zoom speed:"), self.speed, self._speed_note)
        self.invert = QCheckBox(tr("Reverse zoom direction"))
        self.invert.setChecked(settings.invert_zoom)
        self.invert.toggled.connect(lambda on: self._set("invert_zoom", on))
        self.wide(self.invert)
        self.scroll = QCheckBox(tr("Two-finger scroll zooms"))
        self.scroll.setToolTip(tr("Off: scrolling with two fingers turns the volume"))
        self.scroll.setChecked(settings.scroll_zooms)
        self.scroll.toggled.connect(lambda on: self._set("scroll_zooms", on))
        self.wide(self.scroll)
        self.show_settings()

    def _on_speed(self, percent):
        self._speed_note.setText(f"{percent} %")
        self._settings.zoom_speed = percent / 100
        if not self.speed.isSliderDown():
            self._settings.save()

    def _set(self, name, on):
        setattr(self._settings, name, on)
        self._settings.save()

    def showEvent(self, event):
        self.show_settings()
        super().showEvent(event)

    def show_settings(self):
        """They can be changed in the settings of the app and at another volume too."""
        with quiet(self.speed, self.invert, self.scroll):
            self.speed.setValue(round(self._settings.zoom_speed * 100))
            self.invert.setChecked(self._settings.invert_zoom)
            self.scroll.setChecked(self._settings.scroll_zooms)
        self._speed_note.setText(f"{self.speed.value()} %")

    def show_parallel(self, parallel):
        self.parallel.blockSignals(True)
        self.parallel.setChecked(parallel)
        self.parallel.blockSignals(False)


class SpinPanel(ViewPanel):
    """Speed, direction and axis of the spinning volume."""

    PRESETS = {"Slow": 6, "Medium": 20, "Fast": 60}

    def __init__(self, camera, parent):
        super().__init__(tr("Spin"), "spinPanel", parent)
        self._camera = camera
        self.play = QPushButton()
        self.play.setCheckable(True)
        self.play.setFocusPolicy(Qt.NoFocus)
        self.play.clicked.connect(camera.set_spinning)
        presets = QHBoxLayout()
        presets.setSpacing(4)
        presets.addWidget(self.play)
        for name, speed in self.PRESETS.items():
            button = QPushButton(tr(name))
            button.setToolTip(tr("{speed}° per second", speed=speed))
            button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(lambda _=False, s=speed: self._choose(s))
            presets.addWidget(button)
        self.wide(presets)

        self._speed_note = QLabel()
        self.speed = _slider(-180, 180, round(camera.spin_speed), tr("Spin speed"),
                             tr("Degrees per second. Left of the middle turns the other way."))
        self.speed.valueChanged.connect(self._change)
        self.row(tr("Speed:"), self.speed, self._speed_note)
        self.axis = Choice(SPIN_AXES)
        self.axis.setCurrentText(camera.spin_axis)
        self.axis.setAccessibleName(tr("Spin axis"))
        self.axis.setToolTip(tr("The line that the volume turns around"))
        self.axis.name_changed.connect(self._change)
        self.row(tr("Axis:"), self.axis)
        self.swing = QCheckBox(tr("Swing"))
        self.swing.setToolTip(tr("Go back and forth instead of round and round"))
        self.angle = QSpinBox()
        self.angle.setRange(5, 180)
        self.angle.setValue(30)
        self.angle.setPrefix("±")
        self.angle.setSuffix("°")
        self.angle.setAccessibleName(tr("Swing angle"))
        self.swing.toggled.connect(self._change)
        self.angle.valueChanged.connect(self._change)
        at = self.grid.rowCount()
        self.grid.addWidget(self.swing, at, 0)
        self.grid.addWidget(self.angle, at, 1)
        self.duration = QLabel()
        self.wide(self.duration)
        camera.spinning_changed.connect(self._show_playing)
        self._show_playing(camera.is_spinning())
        self._change()

    def _choose(self, speed):
        self.speed.setValue(-speed if self.speed.value() < 0 else speed)
        self._camera.set_spinning(True)

    def _show_playing(self, playing):
        self.play.setChecked(playing)
        self.play.setText(tr("Pause") if playing else tr("Play"))

    def _change(self, *_):
        camera = self._camera
        self.angle.setEnabled(self.swing.isChecked())
        camera.set_spin(self.speed.value(), self.axis.currentText(),
                        self.angle.value() if self.swing.isChecked() else 0)
        self._speed_note.setText(f"{self.speed.value()}°/s")
        seconds = camera.turn_seconds()
        if math.isinf(seconds):
            text = tr("Standing still")
        else:
            what = tr("There and back") if camera.swing else tr("One turn")
            text = tr("{what} in {seconds:.3g} s", what=what, seconds=seconds)
        self.duration.setText(text)


class ClipPanel(ViewPanel):
    """Where the volume is cut open."""

    changed = Signal()

    def __init__(self, clipping, facing, parent):
        """*facing* returns the direction in which the camera looks."""
        super().__init__(tr("Cut open"), "clipPanel", parent)
        self._clipping, self._facing = clipping, facing
        self.axis = Choice(AXES)
        self.axis.setAccessibleName(tr("Direction of the cut"))
        self.axis.setToolTip(tr("Free: the cut faces you as the volume stands now"))
        self.axis.name_changed.connect(self._on_axis)
        self.row(tr("Along:"), self.axis)
        self.face = QPushButton(tr("Face me again"))
        self.face.setFocusPolicy(Qt.NoFocus)
        self.face.clicked.connect(self._on_axis)
        self.wide(self.face)
        self._position_note, self._thickness_note = QLabel(), QLabel()
        self.position = _slider(0, 1000, 500, tr("Position of the cut"))
        self.position.valueChanged.connect(self._change)
        self.row(tr("Position:"), self.position, self._position_note)
        self.flip = QCheckBox(tr("Keep the other side"))
        self.flip.toggled.connect(self._change)
        self.wide(self.flip)
        self.slab = QCheckBox(tr("Slab"))
        self.slab.setToolTip(tr("Keep only a slice around the position"))
        self.slab.toggled.connect(self._change)
        self.thickness = _slider(5, 1000, 100, tr("Thickness of the slab"))
        self.thickness.valueChanged.connect(self._change)
        at = self.grid.rowCount()
        self.grid.addWidget(self.slab, at, 0)
        self.grid.addWidget(self.thickness, at, 1)
        self._thickness_note.setFixedWidth(48)
        self.grid.addWidget(self._thickness_note, at, 2)
        note = QLabel(tr("Exported files stay whole."))
        self.wide(note)
        self.refresh()

    def refresh(self):
        """Show what *clipping* says."""
        clipping = self._clipping
        controls = (self.axis, self.position, self.flip, self.slab, self.thickness)
        for control in controls:
            control.blockSignals(True)
        self.axis.setCurrentText(clipping.axis)
        self.position.setValue(round(clipping.position * 1000))
        self.flip.setChecked(clipping.flip)
        self.slab.setChecked(clipping.slab)
        self.thickness.setValue(round(clipping.thickness * 1000))
        for control in controls:
            control.blockSignals(False)
        self._show()

    def _show(self):
        slab = self.slab.isChecked()
        self.flip.setEnabled(not slab)
        self.thickness.setEnabled(slab)
        self.face.setVisible(self.axis.currentText() == "Free")
        self._position_note.setText(f"{self.position.value() / 10:.1f} %")
        self._thickness_note.setText(f"{self.thickness.value() / 10:.1f} %")

    def _on_axis(self, *_):
        if self.axis.currentText() == "Free":
            self._clipping.direction = tuple(self._facing())
        self._change()

    def _change(self, *_):
        clipping = self._clipping
        clipping.axis = self.axis.currentText()
        clipping.position = self.position.value() / 1000
        clipping.flip = self.flip.isChecked()
        clipping.slab = self.slab.isChecked()
        clipping.thickness = self.thickness.value() / 1000
        self._show()
        self.changed.emit()


class SoundPanel(ViewPanel):
    """What of the film's sound is shown beside the volume, and where."""

    changed = Signal(dict)       # values of a ``SoundLook``
    locate_clicked = Signal()

    def __init__(self, sound, parent):
        super().__init__(tr("Sound of the film"), "soundPanel", parent)
        self._sound = sound
        self.kind = Choice(KINDS)
        self.kind.setAccessibleName(tr("What is shown"))
        self.kind.setToolTip(tr(
            "Tones: low ones near the volume or at the bottom, bright where they are strong.\n"
            "Loudness: a wave, red where the sound is low, blue where it is high."))
        self.kind.name_changed.connect(lambda kind: self.changed.emit({"kind": kind}))
        self.row(tr("Show:"), self.kind)
        self.place = Choice(PLACES)
        self.place.setAccessibleName(tr("Where the sound is"))
        self.place.name_changed.connect(lambda place: self.changed.emit({"place": place}))
        self.row(tr("Where:"), self.place)
        self._size_note, self._fade_note = QLabel(), QLabel()
        self.size = _slider(10, 200, 100, tr("Size of the sound"),
                            tr("100 % is as high as a picture of the film"))
        self.size.valueChanged.connect(lambda percent: self._change("size", percent))
        self.row(tr("Size:"), self.size, self._size_note)
        self.fade = _slider(0, 100, 0, tr("Fade quiet moments"),
                            tr("Frames disappear where the film is quiet and stay solid where "
                               "it is loud"))
        self.fade.valueChanged.connect(lambda percent: self._change("fade", percent))
        self.row(tr("Fade quiet:"), self.fade, self._fade_note)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumWidth(220)
        self.wide(self.note)
        self.locate_button = QPushButton(tr("Locate video…"))
        self.locate_button.setFocusPolicy(Qt.NoFocus)
        self.locate_button.clicked.connect(self.locate_clicked)
        self.wide(self.locate_button)
        sound.note_changed.connect(self._show_note)
        self.refresh(True)

    def refresh(self, filled):
        """Show what the sound's look says; only a *filled* volume has frames to fade."""
        look = self._sound.look
        controls = (self.kind, self.place, self.size, self.fade)
        for control in controls:
            control.blockSignals(True)
        self.kind.setCurrentText(look.kind)
        self.place.setCurrentText(look.place)
        self.size.setValue(round(100 * look.size))
        self.fade.setValue(round(100 * look.fade))
        for control in controls:
            control.blockSignals(False)
        at = self.grid.getItemPosition(self.grid.indexOf(self.fade))[0]
        for column in range(3):
            self.grid.itemAtPosition(at, column).widget().setVisible(filled)
        self._show_percents()
        self._show_note(self._sound.note, self._sound.offers_film)

    def _show_percents(self):
        self._size_note.setText(f"{self.size.value()} %")
        self._fade_note.setText(f"{self.fade.value()} %")

    def _change(self, name, percent):
        self._show_percents()
        self.changed.emit({name: percent / 100})

    def _show_note(self, note, offers_film):
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.locate_button.setVisible(offers_film)
