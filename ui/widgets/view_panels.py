"""The tools of the 3D view that have settings: spinning, cutting open, sound."""

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
)

from ui.preview.camera_controller import SPIN_AXES
from ui.preview.clipping import AXES
from ui.preview.sound_picture import KINDS
from ui.preview.sound_wall import PLACES
from ui.widgets.allow import allow
from ui.widgets.choice import Choice
from ui.widgets.rows import Rows
from ui.widgets.section import Section
from utils.language import tr


def _slider(low, high, value, name, tip=""):
    slider = QSlider(Qt.Horizontal)
    slider.setRange(low, high)
    slider.setValue(value)
    slider.setMinimumWidth(70)
    slider.setAccessibleName(name)
    slider.setToolTip(tip)
    return slider


class ViewPanel(Section):
    """A part of the column beside the volume that is there while its tool is on."""

    def __init__(self, title, name):
        super().__init__(title, f"3d_{name}", name, closes=True)
        self.setVisible(False)
        self.grid = Rows()
        self.body.addLayout(self.grid)


class SpinPanel(ViewPanel):
    """Speed, direction and axis of the spinning volume."""

    PRESETS = {"Slow": 6, "Medium": 20, "Fast": 60}

    def __init__(self, camera):
        super().__init__(tr("Spin"), "spin")
        self._camera = camera
        self.play = QPushButton()
        self.play.setObjectName("rowButton")
        self.play.setCheckable(True)
        self.play.setFocusPolicy(Qt.TabFocus)
        self.play.clicked.connect(camera.set_spinning)
        presets = QHBoxLayout()
        presets.setSpacing(4)
        presets.addWidget(self.play)
        for name, speed in self.PRESETS.items():
            button = QPushButton(tr(name))
            button.setObjectName("rowButton")
            button.setToolTip(tr("{speed}° per second", speed=speed))
            button.setFocusPolicy(Qt.TabFocus)
            button.clicked.connect(lambda _=False, s=speed: self._choose(s))
            presets.addWidget(button)
        self.grid.wide(presets)

        self._speed_note = QLabel()
        self.speed = _slider(-180, 180, round(camera.spin_speed), tr("Spin speed"),
                             tr("Degrees per second. Left of the middle turns the other way."))
        self.speed.valueChanged.connect(self._change)
        self.grid.row(tr("Speed:"), self.speed, self._speed_note)
        self.axis = Choice(SPIN_AXES)
        self.axis.setCurrentText(camera.spin_axis)
        self.axis.setAccessibleName(tr("Spin axis"))
        self.axis.setToolTip(tr("The line that the volume turns around"))
        self.axis.name_changed.connect(self._change)
        self.grid.row(tr("Axis:"), self.axis)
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
        self.grid.addWidget(self.angle, at, 1, 1, 2)
        self.duration = QLabel()
        self.duration.setObjectName("infoLabel")
        self.grid.under(self.duration)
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
        allow(self.angle, self.swing.isChecked(), tr("Tick “Swing” first"))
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

    def __init__(self, clipping, facing):
        """*facing* returns the direction in which the camera looks."""
        super().__init__(tr("Cut"), "clip")
        self._clipping, self._facing = clipping, facing
        self.axis = Choice(AXES)
        self.axis.setAccessibleName(tr("Direction of the cut"))
        self.axis.setToolTip(tr("Free: the cut faces you as the volume stands now"))
        self.axis.name_changed.connect(self._on_axis)
        self.grid.row(tr("Axis:"), self.axis)
        self.face = QPushButton(tr("Face Me Again"))
        self.face.setObjectName("rowButton")
        self.face.setFocusPolicy(Qt.TabFocus)
        self.face.clicked.connect(self._on_axis)
        self.grid.under(self.face)
        self._position_note, self._thickness_note = QLabel(), QLabel()
        self.position = _slider(0, 1000, 500, tr("Position of the cut"))
        self.position.valueChanged.connect(self._change)
        self.grid.row(tr("Position:"), self.position, self._position_note)
        self.flip = QCheckBox(tr("Keep the other side"))
        self.flip.toggled.connect(self._change)
        self.grid.under(self.flip)
        self.slab = QCheckBox(tr("Slab"))
        self.slab.setToolTip(tr("Keep only a slice around the position"))
        self.slab.toggled.connect(self._change)
        self.thickness = _slider(5, 1000, 100, tr("Thickness of the slab"))
        self.thickness.valueChanged.connect(self._change)
        at = self.grid.rowCount()
        self.grid.addWidget(self.slab, at, 0)
        self.grid.addWidget(self.thickness, at, 1)
        self.grid.note(self._thickness_note, at)
        note = QLabel(tr("Exported files stay whole."))
        note.setObjectName("infoLabel")
        self.grid.wide(note)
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
        allow(self.flip, not slab, tr("A slab has no other side: untick “Slab” first"))
        allow(self.thickness, slab, tr("Tick “Slab” first"))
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

    def __init__(self, sound):
        super().__init__(tr("Sound"), "sound")
        self._sound = sound
        self.kind = Choice(KINDS)
        self.kind.setAccessibleName(tr("What is shown"))
        self.kind.setToolTip(tr(
            "Tones: low ones near the volume or at the bottom, bright where they are strong.\n"
            "Loudness: a wave, red where the sound is low, blue where it is high."))
        self.kind.name_changed.connect(lambda kind: self.changed.emit({"kind": kind}))
        self.grid.row(tr("Show:"), self.kind)
        self.place = Choice(PLACES)
        self.place.setAccessibleName(tr("Where the sound is"))
        self.place.name_changed.connect(lambda place: self.changed.emit({"place": place}))
        self.grid.row(tr("Where:"), self.place)
        self._size_note, self._fade_note = QLabel(), QLabel()
        self.size = _slider(10, 200, 100, tr("Size of the sound"),
                            tr("100 % is as high as a picture of the film"))
        self.size.valueChanged.connect(lambda percent: self._change("size", percent))
        self.grid.row(tr("Size:"), self.size, self._size_note)
        self.fade = _slider(0, 100, 0, tr("Fade quiet moments"),
                            tr("Frames disappear where the film is quiet and stay solid where "
                               "it is loud"))
        self.fade.valueChanged.connect(lambda percent: self._change("fade", percent))
        self._fade_row = self.grid.row(tr("Fade quiet:"), self.fade, self._fade_note)
        self.note = QLabel()
        self.note.setObjectName("infoLabel")
        self.note.setWordWrap(True)
        self.grid.wide(self.note)
        self.locate_button = QPushButton(tr("Locate Video…"))
        self.locate_button.setObjectName("rowButton")
        self.locate_button.setFocusPolicy(Qt.TabFocus)
        self.locate_button.clicked.connect(self.locate_clicked)
        self.grid.wide(self.locate_button)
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
        for widget in self._fade_row:
            widget.setVisible(filled)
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
