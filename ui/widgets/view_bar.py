"""The bar above a view: what one can do there, with a word beside each icon."""

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLayout, QSizePolicy, QToolButton, QWidget,
)

from ui import icons


class ViewBar(QWidget):
    """Tools in groups.  When there isn't room for all the words, the last groups lose them first.

    What a button does is asked of whoever listens to ``asked``; a click never changes the look
    of a button by itself, because the view may refuse.
    """

    asked = Signal(str)                 # the name of a command

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.buttons = {}               # name -> button
        self._groups = []               # the buttons that lose their words together
        self._words = {}                # how wide their words are, see _word
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(6, 3, 6, 3)
        self._row.setSpacing(2)
        self._row.setSizeConstraint(QLayout.SetNoConstraint)        # see minimumSizeHint
        self._wordless = -1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    # -- building ----------------------------------------------------------------------

    def add(self, commands, words=True, line=True):
        """A group of commands.  *words*: with their names, as long as there is room."""
        if line and self._row.count():
            self.add_line()
        group = [self._button(command, words) for command in commands]
        if words:
            self._groups.append([button for button in group if not button.icon().isNull()])
        return group

    def _button(self, command, words):
        button = QToolButton()
        button.setObjectName("viewTool")
        button.setText(command.text)
        button.setToolTip(command.hint)
        button.setAccessibleName(command.text)
        button.setCheckable(command.checks)
        button.setFocusPolicy(Qt.TabFocus)
        if command.icon:
            icons.put(button, command.icon)
            button.setToolButtonStyle(
                Qt.ToolButtonTextBesideIcon if words else Qt.ToolButtonIconOnly)
        button.clicked.connect(lambda _=False: self._on_click(command, button))
        self.buttons[command.name] = button
        self._row.addWidget(button)
        return button

    def _on_click(self, command, button):
        if command.checks:
            button.setChecked(not button.isChecked())       # until the view says so
        self.asked.emit(command.name)

    def add_menu(self, command, menu, words=True):
        """A button that opens a menu."""
        button = self._button(command, words)
        button.clicked.disconnect()
        button.setMenu(menu)
        button.setPopupMode(QToolButton.InstantPopup)
        if words:
            self._groups.append([button])
        return button

    def add_widget(self, widget, stretch=0):
        self._row.addWidget(widget, stretch)

    def add_line(self):
        line = QFrame()
        line.setObjectName("viewBarLine")
        line.setFixedSize(1, 18)
        self._row.addSpacing(4)
        self._row.addWidget(line)
        self._row.addSpacing(4)

    def add_stretch(self):
        self._row.addStretch(1)

    # -- how things stand ----------------------------------------------------------------

    def show_on(self, name, on):
        self.buttons[name].setChecked(on)

    def set_enabled(self, name, on, tip=""):
        """*tip* says why not; the usual one comes back with the next call."""
        button = self.buttons[name]
        button.setEnabled(on)
        usual = button.property("usual_tip") or button.toolTip()
        button.setProperty("usual_tip", usual)
        button.setToolTip(tip or usual)

    def below(self, name):
        """Where something opens that belongs to a button."""
        button = self.buttons[name]
        return button.mapToGlobal(QPoint(0, button.height() + 4))

    # -- room ----------------------------------------------------------------------------

    def _show_words(self, wordless):
        """Without words: this many groups, counted from the end."""
        if wordless == self._wordless:
            return
        self._wordless = wordless
        for index, group in enumerate(reversed(self._groups)):
            for button in group:
                button.setToolButtonStyle(
                    Qt.ToolButtonIconOnly if index < wordless else Qt.ToolButtonTextBesideIcon)
        self._row.invalidate()

    def _fit(self):
        for wordless in range(len(self._groups) + 1):
            self._show_words(wordless)
            if self._row.minimumSize().width() <= self.width():
                return

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()

    def minimumSizeHint(self):
        """The window may become so narrow that only icons are left."""
        height = self._row.minimumSize().height()
        return QSize(self._least(), height)

    def sizeHint(self):
        return QSize(self._least(), self._row.sizeHint().height())

    def _least(self):
        """How wide the bar is without any words.

        Worked out and never tried: layouts ask for this all the time, and a button that changes
        makes them ask again, without end.
        """
        words = self._groups[:len(self._groups) - max(0, self._wordless)]
        return self._row.minimumSize().width() - sum(
            self._word(button) for group in words for button in group if not button.isHidden())

    def _word(self, button):
        """The width that the word of a button takes; measured once."""
        key = button, button.text(), button.font().key()
        if key not in self._words:
            button.ensurePolished()
            style, widths = button.toolButtonStyle(), []
            for look in (Qt.ToolButtonTextBesideIcon, Qt.ToolButtonIconOnly):
                button.setToolButtonStyle(look)
                widths.append(max(button.sizeHint().width(), button.minimumWidth()))
            button.setToolButtonStyle(style)
            self._words[key] = widths[0] - widths[1]
        return self._words[key]

    def changeEvent(self, event):
        if event.type() in (QEvent.StyleChange, QEvent.FontChange):
            self._words.clear()
        super().changeEvent(event)
