"""Asks how a Fill volume becomes a solid body for a 3D printer, and shows it."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QVBoxLayout,
)

from export.print_file import bytes_of
from export.print_solid import (
    FLOOR, NOTHING, SUPPORTS, Print, can_stand, fitting, has_outlines, suggested,
)
from ui.print_preview import BodyMaker, BodyView, Wanted
from ui.widgets.allow import allow
from ui.widgets.number_field import NumberField
from ui.widgets.visible_controls import VisibleControls
from utils.language import tr

_DETAILS = [(tr("Coarse, 1 mm"), 1.0), (tr("Medium, 0.6 mm"), 0.6), (tr("Fine, 0.35 mm"), 0.35)]
_STANDS = [
    (tr("Floor and supports"), SUPPORTS), (tr("Floor only"), FLOOR), (tr("Nothing"), NOTHING)]
_FILES = [
    (tr("STL, for every printer"), "stl", False), ("3MF", "3mf", False),
    (tr("3MF with the colours of the film"), "3mf", True)]
_GRAMS = 1.24               # for a cubic centimetre of PLA, the usual plastic
_REST = 250                 # ms after the last change, before the preview is made


class PrintDialog(QDialog):
    """Shape, size, stand and file, beside a preview that can be turned.

    *side* is the turn and tilt that the preview begins with.
    """

    def __init__(self, paths, layout, show, parent=None, side=(30.0, 20.0)):
        super().__init__(parent)
        self.setWindowTitle(tr("Save for 3D printing"))
        self._layout = layout
        self._wanted = self._body = None

        self.solid = VisibleControls(label=tr("Solid:"))
        self.solid.what.setAccessibleName(tr("What becomes solid"))
        self.solid.what.setToolTip(tr("Which parts of the frames become solid"))
        if has_outlines(paths):
            self.solid.what.setItemText(0, tr("What was cut out"))
        self.solid.set_value(suggested(paths, show))
        normal = Print()
        self.size = self._length(20, 1000, normal.size, 10, 0,
                                 tr("The longest side of the volume: width, height or time"))
        self.detail = self._list(_DETAILS, tr("How small the smallest features are.\n"
                                              "Finer takes longer and makes larger files."))
        self.detail.setCurrentIndex(1)
        self.smooth = self._length(0, 4, normal.smooth, 0.2, 1,
                                   tr("Evens out steps between frames and rough outlines"))
        self.thicker = self._length(0, 5, normal.thicker, 0.2, 1,
                                    tr("Added all around, so that thin parts don't break"))
        self.smallest = self._length(0, 100, normal.smallest, 1, 0,
                                     tr("Loose pieces shorter than this are left out"))
        self.stand = self._list(_STANDS, tr("The floor holds everything together. Supports are "
                                            "thin columns\n"
                                            "under the pieces that would float in the air."))
        if not can_stand(layout.shape):
            self.stand.setCurrentIndex(self.stand.findData(NOTHING))
            self.stand.setEnabled(False)
            self.stand.setToolTip(tr("Time climbs or twists here, so there is no floor for it. "
                                     "The program of your printer\ncan add supports."))
        self.file = self._list([(text, (kind, colors)) for text, kind, colors in _FILES],
                               tr("3MF also says that the numbers are millimetres.\n"
                                  "Colours need a printer or a printing service that has them."))
        self.view = BodyView(start=side)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setMinimumHeight(4 * self.fontMetrics().lineSpacing() + 4)

        form = QFormLayout()
        form.addRow(tr("Longest side:"), self.size)
        form.addRow(tr("Detail:"), self.detail)
        form.addRow(tr("Smooth over:"), self.smooth)
        form.addRow(tr("Thicken by:"), self.thicker)
        form.addRow(tr("Leave out under:"), self.smallest)
        form.addRow(tr("Stands on:"), self.stand)
        form.addRow(tr("File:"), self.file)
        note = QLabel(tr("The length in time follows the spacing of the planes on screen. All "
                         "frames count, not only those shown."))
        note.setWordWrap(True)
        note.setStyleSheet("color: #a0a0a0;")
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        side = QVBoxLayout()
        side.addWidget(self.solid)
        side.addLayout(form)
        side.addWidget(note)
        side.addStretch(1)
        side.addWidget(self.about)
        side.addWidget(self.buttons)
        row = QHBoxLayout(self)
        row.addWidget(self.view, 1)
        row.addLayout(side)
        # What is solid stands above the other rows and looks like one of them
        form.setHorizontalSpacing(8)
        self.solid.layout().setHorizontalSpacing(8)
        labels = [form.labelForField(form.itemAt(row, QFormLayout.FieldRole).widget())
                  for row in range(form.rowCount())]
        for label in labels:
            label.ensurePolished()
        self.solid.title.setMinimumWidth(max(label.sizeHint().width() for label in labels))
        for widget in (self.solid, note, self.about):
            widget.setFixedWidth(max(330, form.sizeHint().width()))

        self._maker = BodyMaker(paths, self)
        self._maker.made.connect(self._on_made)
        self._timer = QTimer(self, singleShot=True, interval=_REST)
        self._timer.timeout.connect(self._ask)
        self.solid.changed.connect(self._on_changed)
        for number in (self.size, self.smooth, self.thicker, self.smallest):
            number.valueChanged.connect(self._on_changed)
        for choice in (self.detail, self.stand, self.file):
            choice.currentIndexChanged.connect(self._on_changed)
        self.finished.connect(self._end)
        self._on_changed()
        self._timer.start(0)

    def _length(self, least, most, value, step, decimals, tip):
        box = NumberField()
        box.setRange(least, most)
        box.setDecimals(decimals)
        box.setSingleStep(step)
        box.setSuffix(" mm")
        box.setValue(value)
        box.setKeyboardTracking(False)
        box.setToolTip(tip)
        return box

    @staticmethod
    def _list(entries, tip):
        box = QComboBox()
        for text, value in entries:
            box.addItem(text, value)
        box.setToolTip(tip)
        return box

    # -- what was chosen ------------------------------------------------------------------

    def how(self):
        """The :class:`~export.print_solid.Print`, with cells that fit the memory."""
        return fitting(self._layout, Print(
            self.size.value(), self.detail.currentData(), self.smooth.value(),
            self.thicker.value(), self.smallest.value(), self.stand.currentData()))

    def show_parts(self):
        return self.solid.value()

    def extension(self):
        return self.file.currentData()[0]

    def colors(self):
        return self.file.currentData()[1]

    # -- the preview ----------------------------------------------------------------------

    def _on_changed(self, *_):
        self._body = None
        self._timer.start()
        self.view.set_busy(True)
        self._refresh()

    def _ask(self):
        wanted = Wanted(self._layout, self.how(), self.show_parts(), self.colors())
        self._wanted = wanted
        self._maker.want(wanted)

    def _on_made(self, wanted, body, picture, reason):
        if wanted is not self._wanted or self._timer.isActive():
            return
        self._body = body
        self.view.set_busy(False)
        if body is None:
            self.view.show_note(reason)
        else:
            self.view.show_body(picture)
        self._refresh(reason or "")

    def _refresh(self, reason=None):
        body = self._body
        allow(self.buttons.button(QDialogButtonBox.Save), body is not None,
              reason or tr("The model is still being made"))
        if body is None:
            if reason is not None:
                self.about.setText("")
            return
        self.about.setText("\n".join(self._facts(body)))

    def _facts(self, body):
        how, coarse = self._wanted.how, self._wanted.coarse()
        wide, long, high = (f"{side:.0f}" for side in body.size)
        yield tr("{wide} mm wide, {high} mm high, {long} mm long in time", wide=wide, high=high,
                 long=long)
        yield (tr("{volume:.0f} cm³, at most {value:.0f} g of plastic", volume=body.volume,
                  value=body.volume * _GRAMS)
               if body.volume >= 1 else tr("less than 1 cm³"))
        loose = tr("{left_out} small pieces left out",
                   left_out=body.left_out) if body.left_out > 1 else (
            tr("1 small piece left out") if body.left_out else "")
        parts = tr("in one piece") if body.pieces == 1 else (
            tr("{pieces} pieces that don't touch each other", pieces=body.pieces))
        yield f"{parts[0].upper()}{parts[1:]}{'; ' if loose else ''}{loose}"
        # The surface has four times as many triangles when the cells are half as wide.
        more = (coarse.detail / how.detail) ** 2
        size = bytes_of(len(body.triangles) * more, len(body.points) * more, self.extension())
        yield tr("File: about {max:.1f} MB", max=max(size / 1e6, 0.1)) + (
            tr("; cells of {detail:.2f} mm, the finest that fit in memory", detail=how.detail)
            if how.detail > self.detail.currentData() + 1e-9 else "")

    def _end(self, *_):
        self._timer.stop()
        self._maker.close()
