"""How many frames a Fill volume shows and how far apart they stand.

Used in the sidebar (starting values) and over the 3D view (live).
"""

import math

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QLabel, QSlider, QSpinBox, QWidget,
)

from export.fill_scene import convert_spacing, default_count
from ui.widgets.number_field import NumberField
from utils.language import tr

MIN_SPACING, MAX_SPACING = 0.1, 20.0
_STEPS = 1000  # positions of the logarithmic spacing slider
_DECADES = math.log10(MAX_SPACING / MIN_SPACING)


class FillSliders(QWidget):
    """Frames shown, spacing and "Keep total length"."""

    #: The user changed something: count, spacing, keep length.
    changed = Signal(int, float, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._total = 1
        self._count = 0  # 0 = the default for this film
        self._spacing = 1.0
        self._updating = False

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        grid.addWidget(QLabel(tr("Frames:")), 0, 0)
        self.count_slider = QSlider(Qt.Horizontal)
        self.count_slider.setToolTip(tr("How many frames of the volume to show"))
        grid.addWidget(self.count_slider, 0, 1)
        self.count_spin = QSpinBox()
        self.count_spin.setFixedWidth(76)
        self.count_spin.setKeyboardTracking(False)
        grid.addWidget(self.count_spin, 0, 2)
        for box in (self.count_slider, self.count_spin):
            box.setAccessibleName(tr("Frames"))
        self.count_label = QLabel()
        self.count_label.setObjectName("infoLabel")
        self.count_label.setWordWrap(True)
        grid.addWidget(self.count_label, 1, 1, 1, 2)

        grid.addWidget(QLabel(tr("Spacing:")), 2, 0)
        self.spacing_slider = QSlider(Qt.Horizontal)
        self.spacing_slider.setRange(0, _STEPS)
        self.spacing_slider.setToolTip(
            tr("Distance between the frames. Double-click for 1×."))
        self.spacing_slider.installEventFilter(self)
        grid.addWidget(self.spacing_slider, 2, 1)
        self.spacing_spin = NumberField()
        self.spacing_spin.setRange(MIN_SPACING, MAX_SPACING)
        self.spacing_spin.setDecimals(2)
        self.spacing_spin.setSingleStep(0.1)
        self.spacing_spin.setSuffix("×")
        self.spacing_spin.setFixedWidth(76)
        self.spacing_spin.setKeyboardTracking(False)
        grid.addWidget(self.spacing_spin, 2, 2)
        for box in (self.spacing_slider, self.spacing_spin):
            box.setAccessibleName(tr("Spacing"))
        self.lock_check = QCheckBox(tr("Keep total length"))
        self.lock_check.setChecked(True)
        self.lock_check.setToolTip(
            tr("On: more frames fill the same volume more densely.\n"
               "Off: the gap between frames stays the same, so more frames make a longer volume."))
        grid.addWidget(self.lock_check, 3, 0, 1, 3)
        grid.setColumnStretch(1, 1)

        self.count_slider.valueChanged.connect(self._on_count)
        self.count_spin.valueChanged.connect(self._on_count)
        self.spacing_slider.valueChanged.connect(
            lambda place: self._on_spacing(round(_spacing_at(place), 2)))
        self.spacing_spin.valueChanged.connect(self._on_spacing)
        self.lock_check.toggled.connect(self._on_lock)
        self.set_total(1)

    def values(self):
        """``(count, spacing, keep length)``; a count of 0 is the default."""
        return self._count, self._spacing, self.lock_check.isChecked()

    def set_total(self, total):
        """How many frames there are to choose from."""
        self._total = max(1, int(total))
        self._show()

    def set_values(self, count, spacing, keep_length):
        """Show these values without reporting a change."""
        self._count = int(count)
        self._spacing = float(spacing)
        self._show(keep_length)

    def shown_count(self):
        """The count on display: the choice, within this film's frames."""
        count = self._count or default_count(self._total)
        return min(max(count, 2), self._total)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonDblClick:
            self._on_spacing(1.0)
            return True
        return super().eventFilter(watched, event)

    def _show(self, keep_length=None):
        self._updating = True
        count = self.shown_count()
        for widget in (self.count_slider, self.count_spin):
            widget.setRange(min(2, self._total), self._total)
            widget.setValue(count)
        self.spacing_slider.setValue(_place_of(self._spacing))
        self.spacing_spin.setValue(self._spacing)
        if keep_length is not None:
            self.lock_check.setChecked(keep_length)
        every = (self._total - 1) / max(1, count - 1)
        self.count_label.setText(
            tr("{count} of {total}", count=count, total=self._total)
            + (tr(", every {every:.3g} frames", every=every) if every > 1 else ""))
        self._updating = False

    def _on_count(self, count):
        if not self._updating:
            self._count = count
            self._report()

    def _on_spacing(self, spacing):
        if not self._updating:
            self._spacing = spacing
            self._report()

    def _on_lock(self, keep_length):
        if not self._updating:
            spacing = convert_spacing(
                self._total, self.shown_count(), self._spacing, keep_length)
            self._spacing = min(max(spacing, MIN_SPACING), MAX_SPACING)
            self._report()

    def _report(self):
        self._show()
        self.changed.emit(*self.values())


def _spacing_at(place):
    return MIN_SPACING * 10 ** (_DECADES * place / _STEPS)


def _place_of(spacing):
    spacing = min(max(spacing, MIN_SPACING), MAX_SPACING)
    return round(_STEPS * math.log10(spacing / MIN_SPACING) / _DECADES)
