"""How a chart looks: the fields that are folded away until somebody wants them.

``StyleFields`` shows a spec of ``lab.charts`` and says what was changed; it changes nothing
itself.  ``TickButton`` chooses several of a list, such as films.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMenu, QPlainTextEdit, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from lab import charts
from ui.lab.side_panel import ask_for_color, swatch
from utils.language import tr

_OWN = "own"                    # in the box of the background: ask for a colour
_PARTS = "Bars", "Dots", "Curve", "Trend"     # what a chart calls its own colours
_COLORS = 16                    # shown; more can't be told apart in a chart anyway


class _StaysOpen(QMenu):
    """A menu in which several things can be ticked before it closes."""

    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if action is not None and action.isCheckable() and action.isEnabled():
            action.trigger()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if event.key() == Qt.Key_Space and action is not None and action.isCheckable():
            action.trigger()
            return
        super().keyPressEvent(event)


class TickButton(QToolButton):
    """Says how many of a list are chosen, and opens the list."""

    ticked = Signal(object)             # the ids, in the order of the list

    def __init__(self, name, every, some, parent=None):
        """*every*: what it says if all are chosen; *some*: “films” in “2 of 5 films”."""
        super().__init__(parent)
        self._every, self._some = every, some
        self._entries, self._chosen = [], set()
        self.setAccessibleName(name)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setStyleSheet("color: #e0e0e0")            # it is a choice like those around it
        self.setMenu(_StaysOpen(self))
        self.menu().aboutToShow.connect(self._list)

    def offer(self, entries, chosen):
        """*entries*: ``(title, id)``; *chosen*: ids."""
        self._entries = list(entries)
        self._chosen = {key for _, key in entries}.intersection(chosen)
        self._say()

    def _say(self):
        count, total = len(self._chosen), len(self._entries)
        alone = next((title for title, key in self._entries if key in self._chosen), "")
        self.setText(self._every if count == total else alone if count == 1
                     else tr("{count} of {total} {what}", count=count, total=total,
                             what=self._some))
        self.setToolTip(", ".join(title for title, key in self._entries if key in self._chosen))
        self.setEnabled(total > 1)

    def _list(self):
        menu = self.menu()
        menu.clear()
        menu.addAction(self._every, lambda: self._choose({key for _, key in self._entries}))
        menu.addSeparator()
        for title, key in self._entries:
            action = QAction(title.replace("&", "&&"), menu, checkable=True)
            action.setChecked(key in self._chosen)
            action.triggered.connect(lambda on, key=key, action=action: self._tick(
                key, on, action))
            menu.addAction(action)

    def _tick(self, key, on, action):
        chosen = self._chosen | {key} if on else self._chosen - {key}
        if not chosen:                      # one always stays
            action.setChecked(True)
            return
        self._choose(chosen)

    def _choose(self, chosen):
        if chosen != self._chosen:
            self._chosen = chosen
            self._say()
            self.ticked.emit([key for _, key in self._entries if key in chosen])


def _form():
    form = QFormLayout()
    form.setContentsMargins(0, 0, 0, 0)
    form.setVerticalSpacing(5)
    form.setLabelAlignment(Qt.AlignLeft)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    return form


class StyleFields(QWidget):
    changed = Signal(object)             # fields of the spec with their new values

    def __init__(self, parent=None):
        super().__init__(parent)
        self._quiet = False
        self._spec = None
        self.palette_box = self._combo("palette", tr("Colours of the chart"), [
            (tr("Of the project"), ""), *((title, name) for name, (title, _) in
                                      charts.PALETTES.items())])
        for index, (_, colors) in enumerate(charts.PALETTES.values(), 1):
            self.palette_box.setItemIcon(index, swatch(colors[0]))
        self.palette_box.setToolTip(tr("Of the project: the colours that you gave your words and "
                                       "groups. In greyscale these have no effect"))
        self.legend = self._combo("legend", tr("Place of the legend"), [
            (title, name) for name, title in charts.LEGENDS.items()])
        self.ground = self._combo("", tr("Background"), [
            (tr("Of the look"), ""), (tr("None (transparent)"), charts.CLEAR), (tr("Own colour…"),
                                                                                _OWN)])
        self.ground.activated.connect(lambda _: self._on_ground())
        self.font_box = self._combo("font", tr("Font"), [(tr("Standard", sense="font"), "")])
        self.font_box.setMaxVisibleItems(24)
        self.letters = self._percent("letters", tr("Size of the letters"), charts.LETTERS)
        self.lines = self._percent("lines", tr("Thickness of lines and size of dots"), charts.LINES)
        self.across = self._centimetres(tr("Width"))
        self.up = self._centimetres(tr("Height"))
        self.x_title = self._line("x_title", tr("Name of the axis across"), tr("As it is"))
        self.y_title = self._line("y_title", tr("Name of the axis up"), tr("As it is"))
        self.low = self._line("", tr("Beginning of the axis of the numbers"), tr("from"))
        self.high = self._line("", tr("End of the axis of the numbers"), tr("to"))
        for field in (self.low, self.high):
            field.setToolTip(tr("Give several charts the same ends, so that they can be compared"))
            field.editingFinished.connect(self._on_limits)
        self.note = QPlainTextEdit()
        self.note.setAccessibleName(tr("Own text below the chart"))
        self.note.setPlaceholderText(tr("Own text below the chart"))
        self.note.setTabChangesFocus(True)
        self.note.setFixedHeight(48)
        self.note.textChanged.connect(lambda: self._say(note=self.note.toPlainText()))
        self.ticks = {name: self._tick(name, title, about) for name, title, about in (
            ("headed", tr("Title"),
             tr("Off, for example, if the title is in the text of an article")),
            ("below", tr("Facts below"),
             tr("The number of sections, and how the chart is to be read")),
            ("grid", tr("Lines behind"), ""))}

        self.colors = QGridLayout()
        self.colors.setSpacing(3)
        self.colors_title = QLabel(tr("Colours in this chart"))
        self.colors_title.setObjectName("panelHead")
        self.colors_title.setToolTip(tr("Click one to change it in this chart only"))
        form = _form()
        self._size = self._pair(self.across, self.up)
        for text, widget in ((tr("Colours"), self.palette_box), (tr("Background"), self.ground),
                             (tr("Font"), self.font_box), (tr("Letters"), self.letters),
                             (tr("Lines, dots"), self.lines), (tr("Own size"), self._size),
                             (tr("Legend"), self.legend), (tr("Across"), self.x_title),
                             (tr("Up"), self.y_title), (tr("Numbers"), self._pair(self.low,
                                                                                  self.high))):
            form.addRow(text, widget)
        self.form = form
        ticks = QGridLayout()
        ticks.setSpacing(4)
        for place, field in enumerate(self.ticks.values()):
            ticks.addWidget(field, place // 2, place % 2)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addLayout(form)
        column.addLayout(ticks)
        column.addWidget(self.note)
        column.addWidget(self.colors_title)
        column.addLayout(self.colors)

    # -- building -----------------------------------------------------------------------

    def _say(self, **values):
        if not self._quiet:
            self.changed.emit(values)

    def _combo(self, name, about, entries):
        box = QComboBox()
        box.setAccessibleName(about)
        box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(4)
        for title, value in entries:
            box.addItem(title, value)
        if name:
            box.activated.connect(lambda _: self._say(**{name: box.currentData()}))
        return box

    def _percent(self, name, about, limits):
        field = QSpinBox()
        field.setAccessibleName(about)
        field.setToolTip(about)
        field.setRange(round(100 * limits[0]), round(100 * limits[1]))
        field.setSingleStep(10)
        field.setSuffix(" %")
        field.setKeyboardTracking(False)
        field.valueChanged.connect(lambda value: self._say(**{name: value / 100}))
        return field

    def _centimetres(self, about):
        field = QDoubleSpinBox()
        field.setAccessibleName(tr("{about} in centimetres", about=about))
        field.setToolTip(tr("{about} in centimetres", about=about))
        field.setRange(*charts.CENTIMETRES)
        field.setDecimals(1)
        field.setSuffix(" cm")
        field.setButtonSymbols(QDoubleSpinBox.NoButtons)
        field.setKeyboardTracking(False)
        field.valueChanged.connect(
            lambda _: self._say(cm=[self.across.value(), self.up.value()], size="own"))
        return field

    def _line(self, name, about, empty):
        field = QLineEdit()
        field.setAccessibleName(about)
        field.setPlaceholderText(empty)
        if name:
            field.editingFinished.connect(lambda: self._say(**{name: field.text().strip()}))
        return field

    def _tick(self, name, title, about):
        field = QCheckBox(title)
        field.setToolTip(about)
        field.toggled.connect(lambda on: self._say(**{name: on}))
        return field

    @staticmethod
    def _pair(first, second):
        inside = QWidget()
        row = QHBoxLayout(inside)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(first, 1)
        row.addWidget(second, 1)
        return inside

    # -- showing ------------------------------------------------------------------------

    def show_spec(self, spec):
        self._spec, self._quiet = spec, True
        for box, value in ((self.palette_box, spec["palette"]), (self.legend, spec["legend"])):
            box.setCurrentIndex(box.findData(value))
        self._show_ground(spec["ground"])
        if spec["font"] and self.font_box.findData(spec["font"]) < 0:
            self.font_box.addItem(spec["font"], spec["font"])
        self.font_box.setCurrentIndex(self.font_box.findData(spec["font"]))
        self.letters.setValue(round(100 * spec["letters"]))
        self.lines.setValue(round(100 * spec["lines"]))
        self.across.setValue(spec["cm"][0])
        self.up.setValue(spec["cm"][1])
        self.form.setRowVisible(self._size, spec["size"] == "own")
        for field, text in ((self.x_title, spec["x_title"]), (self.y_title, spec["y_title"]),
                            *zip((self.low, self.high), map(_text, spec["limits"]))):
            if not field.hasFocus():
                field.setText(text)
        for name, field in self.ticks.items():
            field.setChecked(spec[name])
        if self.note.toPlainText() != spec["note"]:
            self.note.setPlainText(spec["note"])
        self._quiet = False

    def show_fonts(self, names):
        """The list, which takes a moment to find, so only when the fields are opened."""
        if self.font_box.count() > 2:
            return
        chosen = self.font_box.currentData()
        self.font_box.clear()
        for title, value in [(tr("Standard", sense="font"), ""), *((name, name) for name in names)]:
            self.font_box.addItem(title, value)
        self.font_box.setCurrentIndex(max(0, self.font_box.findData(chosen)))

    def _show_ground(self, ground):
        is_own = ground not in ("", charts.CLEAR)
        self.ground.setItemData(2, ground if is_own else _OWN)
        self.ground.setItemText(2, tr("Own colour ({ground})…",
                                      ground=ground) if is_own else tr("Own colour…"))
        self.ground.setCurrentIndex(self.ground.findData(ground))

    def show_colors(self, colors):
        """*colors*: name -> colour, as the chart was drawn."""
        colors = list(colors.items())[:_COLORS]
        while self.colors.count():
            self.colors.takeAt(0).widget().deleteLater()
        self.colors_title.setVisible(bool(colors))
        for place, (name, color) in enumerate(colors):
            button = QToolButton()
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            button.setIcon(swatch(color))
            shown = tr(name) if name in _PARTS else name
            button.setText(shown if len(shown) < 15 else shown[:13] + "…")
            button.setAccessibleName(tr("Colour of {name}", name=shown))
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            is_own = name in self._spec["colors"]
            button.setToolTip(tr("{name}\nClick to change the colour in this chart", name=shown) + (
                tr("\nRight-click to give back the usual one") if is_own else ""))
            button.clicked.connect(lambda _=False, name=name, color=color:
                                   self._on_color(name, color))
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(lambda _, name=name: self._usual(name))
            self.colors.addWidget(button, place // 2, place % 2)

    # -- changing -----------------------------------------------------------------------

    def _on_color(self, name, color):
        chosen = ask_for_color(self, color)
        if chosen:
            self._say(colors={**self._spec["colors"], name: chosen})

    def _usual(self, name):
        if name in self._spec["colors"]:
            self._say(colors={key: color for key, color in self._spec["colors"].items()
                              if key != name})

    def _on_ground(self):
        value = self.ground.currentData()
        if self.ground.currentIndex() == 2:
            before = self._spec["ground"]
            value = ask_for_color(self, "#ffffff" if value == _OWN else value)
            if not value:
                self._show_ground(before)
                return
        self._say(ground=value)

    def _on_limits(self):
        limits = [_value(field.text()) for field in (self.low, self.high)]
        if limits != self._spec["limits"]:
            self._say(limits=limits)


def _text(value):
    return "" if value is None else f"{value:g}"


def _value(text):
    """A number as people write it, also with a comma; None if it isn't one."""
    try:
        value = float(text.strip().replace(",", ".").replace("−", "-"))
    except ValueError:
        return None
    return value if abs(value) < 1e12 else None
