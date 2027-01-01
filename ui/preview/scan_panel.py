"""The controls of a scan, below the 3D view."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QLabel, QPushButton, QSlider, QVBoxLayout,
    QWidget,
)

from ui.preview.scan_model import DEFAULT_POLICY, MODES, POLICIES, REPEATS
from ui.widgets.allow import hold
from ui.widgets.choice import Choice
from ui.widgets.info_button import InfoButton
from ui.widgets.number_field import NumberField
from ui.widgets.transport_bar import TransportBar
from ui.widgets.wrap_row import WrapRow, named
from utils.language import tr

_STEPS = 10  # of the position slider, between two planes
_FADING = ("Falloff", "Trail")          # looks that reach a number of frames far
_BUTTONS = [
    ("go_in", tr("Go to the first frame"), "Home"),
    ("previous", tr("One frame back"), "Left"),
    ("reverse", tr("Play backwards"), ""),
    ("play", tr("Play or pause"), "Space"),
    ("next", tr("One frame on"), "Right"),
    ("go_out", tr("Go to the last frame"), "End"),
]


class ScanPanel(QWidget):
    """Shows and changes one :class:`~ui.preview.volume_scan.VolumeScan`."""

    locate_clicked = Signal()

    def __init__(self, scan, parent=None):
        super().__init__(parent)
        self._scan, self._player = scan, scan.player
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 6)
        layout.setSpacing(4)

        self.position = self._slider(0, 1, tr("Position of the travelling frame"),
                                     tr("Where the frame is; it can also be dragged in the volume"))
        self.duration = QLabel()
        self.duration.setObjectName("infoLabel")
        row = self._row(layout)
        row.addWidget(self.position, 1)
        row.addWidget(self.duration)

        row = self._row(layout)
        self.transport = TransportBar(buttons=_BUTTONS, speeds=False)
        row.addWidget(self.transport, 1)
        self.repeat = self._combo(Choice(REPEATS), tr("Repeat"), tr("What happens at the end"))
        self.repeat.setCurrentText(self._player.repeat)
        row.addWidget(self.repeat)
        self.speed = NumberField()
        self.speed.setRange(0.1, 9999.0)
        self.speed.setDecimals(1)
        self.speed.setSuffix(tr(" frames/s"))
        self.speed.setStepType(NumberField.AdaptiveDecimalStepType)
        self.speed.setKeyboardTracking(False)
        self.speed.setAccessibleName(tr("Speed of the scan"))
        row.addWidget(self.speed)

        self.loading = QLabel()
        self.loading.setObjectName("infoLabel")
        self.loading.setToolTip(tr("Until all are read, playing shows fewer of them"))
        self.loading.setVisible(False)
        row.addWidget(self.loading)

        row = self._row(layout)
        self.mode = self._combo(Choice(MODES), tr("Look of the scan"))
        for index, text in enumerate(MODES.values()):
            self.mode.setItemData(index, text, Qt.ToolTipRole)
        self.mode_box = self._labelled(row, tr("Look:"), self.mode)
        self.front = self._combo(QComboBox(), tr("Frames in front"),
                                 tr("Frames between you and the moving one"))
        for name, text in POLICIES.items():
            self.front.addItem(text, name)
        self.front_box = self._labelled(row, tr("In front:"), self.front)
        self.ghost = self._slider(0, 100, tr("Strength of the faint frames"),
                                  tr("How much all faint frames on one side cover together"))
        self.ghost_box = self._labelled(row, tr("Faint:"), self.ghost)
        self.surfaces = self._slider(0, 100, tr("Opacity of the volume around the frame"))
        self.surfaces_box = self._labelled(row, tr("Volume:"), self.surfaces)
        self.radius = self._slider(1, 2, tr("Reach in frames"),
                                   tr("How many frames the fading takes"))
        self.radius_box = self._labelled(row, tr("Reach:"), self.radius)
        self.radius_note = QLabel()
        self.radius_note.setFixedWidth(34)
        self.radius_box.layout().addWidget(self.radius_note)

        row = self._row(layout)
        self.fan = self._slider(0, 100, tr("Fan"),
                                tr("Spread the frames apart around the moving one"))
        self.fan_box = self._labelled(row, tr("Fan:"), self.fan)
        self.lift = self._slider(0, 100, tr("Lift"), tr("Pull the moving frame out sideways"))
        self._labelled(row, tr("Lift:"), self.lift)
        self.pulse = self._slider(0, 100, tr("Pulse"), tr("A soft wave of opacity that goes along"))
        self.pulse_box = self._labelled(row, tr("Pulse:"), self.pulse)
        self.outline = QCheckBox(tr("Outline"))
        self.number = QCheckBox(tr("Number"))
        self.whole = QCheckBox(tr("Whole frame"))
        self.whole.setToolTip(tr("The moving frame shows everything, also what is see-through "
                                 "in the others"))
        for box in (self.outline, self.number, self.whole):
            box.setFocusPolicy(Qt.TabFocus)
            row.addWidget(box)
        row.addStretch()
        row.addWidget(InfoButton("scan"))
        self.note = QLabel()
        self.note.setObjectName("infoLabel")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.locate_button = QPushButton(tr("Locate Video…"))
        self.locate_button.setObjectName("rowButton")
        self.locate_button.clicked.connect(self.locate_clicked)
        layout.addWidget(self.locate_button, alignment=Qt.AlignLeft)
        self._show_note("", False)

        self.position.valueChanged.connect(self._on_position)
        self.transport.pressed.connect(self._on_button)
        self.repeat.name_changed.connect(self._set(self._player.set_repeat))
        self.speed.valueChanged.connect(self._set(self._on_speed))
        self.mode.name_changed.connect(
            self._set(lambda mode: self._change(mode=mode, front=None)))
        self.front.currentIndexChanged.connect(
            self._set(lambda _: self._change(front=self.front.currentData())))
        for name in ("ghost", "surfaces", "fan", "lift", "pulse"):
            getattr(self, name).valueChanged.connect(
                self._set(lambda value, n=name: self._change(**{n: value / 100})))
        self.radius.valueChanged.connect(self._set(lambda value: self._change(radius=value)))
        for name in ("outline", "number", "whole"):
            getattr(self, name).toggled.connect(
                self._set(lambda on, n=name: self._change(**{n: on})))
        scan.shown.connect(self.refresh)
        scan.note_changed.connect(self._show_note)

    # --- building ---

    @staticmethod
    def _row(layout):
        row = WrapRow()
        layout.addLayout(row)
        return row

    @staticmethod
    def _slider(low, high, name, tip=""):
        slider = QSlider(Qt.Horizontal)
        slider.setRange(low, high)
        slider.setMinimumWidth(50)
        slider.setAccessibleName(name)
        slider.setToolTip(tip or name)
        slider.setFocusPolicy(Qt.TabFocus)  # arrow keys move the frame
        return slider

    @staticmethod
    def _combo(combo, name, tip=""):
        combo.setAccessibleName(name)
        combo.setToolTip(tip or name)
        combo.setFocusPolicy(Qt.TabFocus)  # after a click Space still plays
        return combo

    @staticmethod
    def _labelled(row, text, widget):
        """Both in one box, which can be hidden."""
        box = named(text, widget)
        row.addWidget(box, 1 if isinstance(widget, QSlider) else 0)
        return box

    def _set(self, action):
        """Do *action* only when the user changed something."""
        def act(value):
            if not self._updating:
                action(value)
        return act

    # --- the scan changed ---

    def refresh(self):
        """Show everything as it is now."""
        scan, player, look = self._scan, self._player, self._scan.look
        film = scan.is_film()
        self._updating = True
        steps = _STEPS if not film else 1  # only whole film frames can be shown
        self.position.setRange(0, (player.n - 1) * steps)
        self.position.setPageStep(10 * steps)
        self.position.setValue(round(player.position * steps))
        self.transport.readout.setText(scan.label())
        self.transport.set_playing(
            (-1 if player.backwards else 1) if player.is_playing() else 0)
        self.repeat.setCurrentText(player.repeat)
        if not self.speed.hasFocus():
            self.speed.setValue(player.speed())
        self.duration.setText(tr("crosses in {seconds:.1f} s", seconds=player.seconds))
        loading = scan.loading()
        self.loading.setVisible(loading is not None)
        if loading is not None:
            self.loading.setText(tr("Loading {}/{}").format(*loading))
        self.mode.setCurrentText(look.mode)
        self.front.setCurrentIndex(self.front.findData(look.policy()))
        why = tr("Another look of the scan has this: {names}")
        faint = why.format(names=", ".join(tr(mode) for mode in DEFAULT_POLICY))
        hold(self.front_box, look.mode in DEFAULT_POLICY, faint)
        hold(self.ghost_box, look.mode in DEFAULT_POLICY, faint)
        hold(self.radius_box, look.mode in _FADING,
             why.format(names=", ".join(tr(mode) for mode in _FADING)))
        self.radius.setRange(1, max(1, player.n - 1))
        self.radius.setValue(round(look.radius))
        self.radius_note.setText(str(round(look.radius)))
        for name in ("ghost", "surfaces", "fan", "lift", "pulse"):
            getattr(self, name).setValue(round(getattr(look, name) * 100))
        self.outline.setChecked(look.outline)
        self.number.setChecked(look.number)
        self.whole.setChecked(look.whole)
        self.whole.setVisible(scan.shows_parts())
        for box in (self.mode_box, self.front_box, self.ghost_box, self.radius_box,
                    self.fan_box, self.pulse_box):
            if box.isHidden() != film:
                box.setHidden(film)
        if self.surfaces_box.isHidden() == film:
            self.surfaces_box.setHidden(not film)
        self._updating = False

    def _show_note(self, text, can_locate):
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.locate_button.setVisible(can_locate)

    # --- the user changed something ---

    def _on_position(self, value):
        if not self._updating:
            self._player.go_to(value / (1 if self._scan.is_film() else _STEPS))

    def _on_button(self, name):
        player = self._player
        if name == "play":
            player.toggle()
        elif name == "reverse":
            if player.is_playing() and player.backwards:
                player.pause()
            else:
                player.play(backwards=True)
        elif name in ("previous", "next"):
            player.step(1 if name == "next" else -1)
        else:
            player.go_to(0 if name == "go_in" else player.n - 1)

    def _on_speed(self, speed):
        self._player.set_speed(speed)
        self.duration.setText(tr("crosses in {seconds:.1f} s", seconds=self._player.seconds))

    def _change(self, **changes):
        self._scan.update_look(**changes)
        self.refresh()
