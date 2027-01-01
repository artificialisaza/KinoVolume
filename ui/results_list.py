"""The results of this session: a button with their list, and the question what to keep."""

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from ui.widgets.allow import allow
from ui.widgets.popup_button import PopupButton
from utils.language import language, moment, tr

THUMBNAIL = QSize(96, 60)
_ROW = 68
_MOST_ROWS = 6

POPUP_STYLE = """
QFrame#resultsPopup { background: #252526; border: 1px solid #4a4a4a; border-radius: 6px; }
QListWidget { background: #1e1e1e; border: 1px solid #3c3c3c; border-radius: 4px;
              color: #e0e0e0; font-size: 12px; outline: 0; }
QListWidget::item { padding: 3px; border-bottom: 1px solid #2d2d2d; }
QListWidget::item:selected { background: #4a2828; color: #ffffff; }
QListWidget::item:hover:!selected { background: #2f2f30; }
QLabel { color: #b0b0b0; font-size: 12px; background: transparent; }
"""


def readable_size(size):
    """Bytes as a person says them."""
    if size >= 1e9:
        return f"{size / 1e9:.1f} GB"
    return f"{size / 1e6:.0f} MB" if size >= 1e6 else f"{max(1, round(size / 1e3))} KB"


def describe(item):
    """The two lines about a result in a list."""
    details = [moment(item.made)]
    frames = (item.result or {}).get("frame_range")
    if frames:
        details.append(tr("frames {replace}", replace=frames.replace('-', '–')))
    details.append(readable_size(item.size))
    details.append(tr("saved") if item.saved else tr("not saved"))
    return f"{item.title}\n{' · '.join(details)}"


def _icon(item, size):
    picture = QPixmap(size)
    picture.fill(QColor("#141414"))
    if item.thumbnail is not None:
        height, width = item.thumbnail.shape[:2]
        image = QImage(item.thumbnail.tobytes(), width, height, 3 * width,
                       QImage.Format_RGB888).copy()
        painter = QPainter(picture)
        small = image.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        painter.drawImage((size.width() - small.width()) // 2,
                          (size.height() - small.height()) // 2, small)
        painter.end()
    icon = QIcon(picture)
    icon.addPixmap(picture, QIcon.Selected)  # not tinted
    return icon


def fill_results(widget, items, size=THUMBNAIL, text=describe):
    """Put *items* in a list, each with its small picture."""
    widget.clear()
    widget.setIconSize(size)
    for item in items:
        row = QListWidgetItem(_icon(item, size), text(item))
        row.setData(Qt.UserRole, item)
        row.setSizeHint(QSize(0, size.height() + _ROW - THUMBNAIL.height()))
        row.setToolTip(item.folder)
        if not item.saved:
            row.setForeground(QColor("#f0c987"))
        widget.addItem(row)


def _fill(widget, items):
    fill_results(widget, items)
    widget.setFixedHeight(_ROW * max(1, min(_MOST_ROWS, len(items))) + 6)


def fit_popup(popup, width):
    """Wide enough for the words on its buttons, which are longer in some languages."""
    popup.ensurePolished()              # the frame, too, takes room
    popup.setFixedWidth(max(width, popup.sizeHint().width()))
    popup.adjustSize()


class ResultsButton(PopupButton):
    """Opens the list.  What is asked for goes out as a signal; the window does it."""

    chosen = Signal(object)
    save_wanted = Signal(list)
    rename_wanted = Signal(object)
    reveal_wanted = Signal(object)
    settings_wanted = Signal(object)
    discard_wanted = Signal(list)
    compare_wanted = Signal(list)

    def __init__(self, shelf, parent=None):
        super().__init__(parent)
        self._shelf = shelf

        self.popup = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        self.popup.setObjectName("resultsPopup")
        self.popup.setStyleSheet(POPUP_STYLE)
        layout = QVBoxLayout(self.popup)
        layout.setContentsMargins(10, 10, 10, 10)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.list = QListWidget()
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._on_clicked)
        self.list.currentRowChanged.connect(self._refresh_buttons)
        layout.addWidget(self.hint)
        layout.addWidget(self.list)

        self.save_btn = self._button(tr("Save"), lambda item: self.save_wanted.emit([item]))
        self.rename_btn = self._button(tr("Rename…"), self.rename_wanted.emit)
        self.reveal_btn = self._button(tr("Show in Folder"), self.reveal_wanted.emit)
        self.settings_btn = self._button(tr("Use Its Settings"), self.settings_wanted.emit)
        self.settings_btn.setToolTip(tr("Put the settings of this result at the left"))
        self.discard_btn = self._button(
            tr("Move to Trash"), lambda item: self.discard_wanted.emit([item]))
        row = QHBoxLayout()
        for button in (self.save_btn, self.settings_btn, self.rename_btn, self.reveal_btn,
                       self.discard_btn):
            row.addWidget(button)
        layout.addLayout(row)

        self.save_all_btn = QPushButton()
        self.save_all_btn.clicked.connect(
            lambda: self._ask(self.save_wanted, self._shelf.unsaved()))
        self.discard_all_btn = QPushButton()
        self.discard_all_btn.clicked.connect(
            lambda: self._ask(self.discard_wanted, self._shelf.unsaved()))
        self.compare_btn = QPushButton(tr("Comparison Sheet…"))
        self.compare_btn.setToolTip(tr("Put pictures of several results on one page"))
        self.compare_btn.clicked.connect(lambda: self._ask(self.compare_wanted, []))
        row = QHBoxLayout()
        row.addWidget(self.compare_btn)
        row.addWidget(self.save_all_btn)
        row.addWidget(self.discard_all_btn)
        layout.addLayout(row)

        self.clicked.connect(self.open)
        shelf.changed.connect(self._refresh)
        self._refresh()

    def _button(self, text, action):
        button = QPushButton(text)

        def act():
            item = self.selected()
            if item is not None:
                self.popup.hide()
                action(item)
        button.clicked.connect(act)
        return button

    def _ask(self, signal, items):
        self.popup.hide()
        signal.emit(items)

    def selected(self):
        row = self.list.currentItem()
        return row.data(Qt.UserRole) if row is not None else None

    def open(self):
        """Show the list under the button, inside the screen."""
        self._shelf.measure()
        fit_popup(self.popup, 620)
        corner = self.mapToGlobal(QPoint(self.width() - self.popup.width(), self.height() + 4))
        area = self.screen().availableGeometry()
        corner.setX(max(area.left() + 4, corner.x()))
        self.popup.move(corner)
        self.popup.show()
        self.list.setFocus()

    def _on_clicked(self, row):
        item = row.data(Qt.UserRole)
        if item is not self._shelf.current:
            self.chosen.emit(item)

    def _refresh(self):
        shelf = self._shelf
        waiting = len(shelf.unsaved())
        self.setEnabled(bool(shelf.items))
        self.setToolTip(
            tr("All results of this session: go back to one, save it or delete it") if shelf.items
            else tr("There is no result yet."))
        self.setText(tr("Results: {items}", items=len(shelf.items)) if shelf.items
                     else tr("Results"))
        self.hint.setText(
            tr("There is no result yet.") if not shelf.items
            else tr("{waiting} not saved yet. Click a result to see it.", waiting=waiting)
            if waiting else tr("All are saved. Click a result to see it."))
        chosen = shelf.current or self.selected()
        self.list.blockSignals(True)
        shown = shelf.items[::-1]  # the newest first
        _fill(self.list, shown)
        if chosen in shown:
            self.list.setCurrentRow(shown.index(chosen))
        self.list.blockSignals(False)
        self.save_all_btn.setText(tr("Save All ({waiting})", waiting=waiting))
        self.discard_all_btn.setText(tr("Move All Unsaved to Trash ({waiting})", waiting=waiting))
        self.save_all_btn.setVisible(waiting > 1)
        self.discard_all_btn.setVisible(waiting > 1)
        self._refresh_buttons()

    def _refresh_buttons(self, *_):
        item, first = self.selected(), tr("Choose a result first")
        for button in (self.rename_btn, self.reveal_btn, self.settings_btn):
            allow(button, item is not None, first)
        for button in (self.save_btn, self.discard_btn):
            allow(button, item is not None and not item.saved,
                  first if item is None else tr("This result is saved."))


class KeepDialog(QDialog):
    """Which unsaved results to keep.  The rest goes to the Trash, unless *trash* is off."""

    def __init__(self, items, question, parent=None, go_on=tr("Close"), trash=True):
        super().__init__(parent)
        self.setWindowTitle(tr("Unsaved results"))
        self.setStyleSheet(POPUP_STYLE)
        self.setMinimumWidth(520)
        self._go_on, self._trash = go_on, trash
        layout = QVBoxLayout(self)
        title = QLabel(question)
        title.setStyleSheet("color: #e0e0e0; font-size: 14px; font-weight: bold;")
        title.setWordWrap(True)
        layout.addWidget(title)
        note = QLabel(tr("Tick the ones to keep. The others go to the Trash, where you can still "
                         "get them back. Pictures and videos that you saved always "
                         "stay.") if trash else
                      tr("The ones you tick are saved and come back with the session. The others "
                         "stay in the list of results, not saved."))
        note.setWordWrap(True)
        layout.addWidget(note)

        self.list = QListWidget()
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setSelectionMode(QListWidget.NoSelection)
        _fill(self.list, items[::-1])
        for index in range(self.list.count()):
            row = self.list.item(index)
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
            row.setCheckState(Qt.Checked)
        self.list.itemChanged.connect(self._refresh)
        self.list.itemClicked.connect(self._toggle)
        layout.addWidget(self.list)

        row = QHBoxLayout()
        self.all_btn, self.none_btn = QPushButton(tr("Keep All")), QPushButton(tr("Keep None"))
        self.all_btn.clicked.connect(lambda: self._tick(Qt.Checked))
        self.none_btn.clicked.connect(lambda: self._tick(Qt.Unchecked))
        row.addWidget(self.all_btn)
        row.addWidget(self.none_btn)
        row.addStretch()
        layout.addLayout(row)

        buttons = QDialogButtonBox()
        self.accept_btn = buttons.addButton("", QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.accept_btn.setDefault(True)
        layout.addWidget(buttons)
        self._before = {}
        self._refresh()

    def _toggle(self, row):
        """A click anywhere on the row counts, also one that hit the box itself."""
        if self._before.get(id(row.data(Qt.UserRole))) == row.checkState():
            row.setCheckState(
                Qt.Unchecked if row.checkState() == Qt.Checked else Qt.Checked)
        self._remember()

    def _tick(self, state):
        for index in range(self.list.count()):
            self.list.item(index).setCheckState(state)
        self._remember()

    def _remember(self):
        rows = (self.list.item(index) for index in range(self.list.count()))
        self._before = {id(row.data(Qt.UserRole)): row.checkState() for row in rows}

    def kept(self):
        rows = (self.list.item(index) for index in reversed(range(self.list.count())))
        return [row.data(Qt.UserRole) for row in rows if row.checkState() == Qt.Checked]

    def _refresh(self, *_):
        if not self._before:
            self._remember()
        kept, count = len(self.kept()), self.list.count()
        steps = [tr("Save {kept}", kept=kept)] * bool(kept)
        if self._trash and kept < count:
            steps.append(tr("Trash {value}", value=count - kept))
        first, *more = [*steps, self._go_on]
        if language() != "en":              # only English writes buttons Like This
            more = [step[:1].lower() + step[1:] for step in more]
        self.accept_btn.setText(tr("{join} and {go_on}", join=", ".join([first, *more[:-1]]),
                                   go_on=more[-1]) if more else first)
