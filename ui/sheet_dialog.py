"""Composes a page with pictures of several results, and shows it while it changes."""

import os
from collections import Counter
from dataclasses import replace

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from export import comparison_sheet
from export.comparison_sheet import (
    ALIKE, AS_LEFT, GRID, MOST_PIXELS, ROWS, SAME_LENGTH, TRUE_TIME, Entry, Sheet, arrange,
    paint, shapes_of,
)
from models.sheet_pictures import (
    DOWN, Picture, details_of, has_3d, lasting_of, pictures_of, recipe_of,
)
from ui.results_list import fill_results
from ui.sheet_views import OWN, common_box
from ui.small_reader import SmallReader
from ui.widgets.allow import allow
from utils.captures import capture_path
from utils.language import tr

_MAIN, _SIDES, _VIEW = "", "sides", "3d view"
_PREVIEW = 1400, 420            # of a picture in the preview, in pixels
_VIEW_PREVIEW = 1000, 1000      # of a volume
_VIEW_PICTURE = Picture(_VIEW, tr("3D view"), "")
_WIDTHS = (2000, 3000, 4000, 6000, 8000, 12000, 16000)


class SheetDialog(QDialog):
    """After :meth:`exec`, :meth:`chosen` gives the sheet, where to save it and how wide.

    *views*, a :class:`~ui.sheet_views.SheetViews`, takes pictures of volumes; without it the
    sheet offers only pictures that are files.
    """

    def __init__(self, items, ticked, folder, parent=None, views=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Comparison sheet"))
        self.setMinimumSize(1040, 660)
        self._folder, self._path, self._views = folder, "", views
        self._facts = {}
        for item in items:
            made = recipe_of(item.folder)
            pictures = pictures_of(item.result, made)
            if pictures:
                self._facts[item] = pictures, lasting_of(item.result, made)
        self._small = {}            # path → picture, None while it's read
        self._shapes = {}           # (path, box) → (width, height) of the picture
        self._reader = SmallReader(self)
        self._reader.arrived.connect(self._on_small)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(60)
        self._later.timeout.connect(self._show)
        self._build([item for item in items if item in self._facts], ticked)
        if views is not None:
            views.changed.connect(self._refresh)
        self._refresh()

    # --- the window ---------------------------------------------------------------------

    def _build(self, items, ticked):
        layout = QHBoxLayout(self)
        holder = QWidget()
        holder.setFixedWidth(370)
        side = QVBoxLayout(holder)
        side.setContentsMargins(0, 0, 0, 0)
        head = QLabel(tr("Tick what goes on the page. Drag to change the order, double-click to "
                         "write another name."))
        head.setWordWrap(True)
        side.addWidget(head)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setTextElideMode(Qt.ElideMiddle)
        fill_results(self.list, items, QSize(64, 40), lambda item: item.title)
        names = Counter(item.title for item in items)
        for number, item in enumerate(items):
            row = self.list.item(number)
            label = item.result.get("label")
            if label:
                row.setText(f"{item.result.get('video_name') or item.title} · {label}")
            elif names[item.title] > 1:
                row.setText(item.title)
            row.setFlags((row.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                         & ~Qt.ItemIsDropEnabled)
            row.setForeground(QColor("#e0e0e0"))
            row.setCheckState(Qt.Checked if not ticked or item in ticked else Qt.Unchecked)
        self.list.itemChanged.connect(self._on_row_changed)
        self.list.model().rowsMoved.connect(self._refresh)
        side.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, state in ((tr("Tick All"), Qt.Checked), (tr("Tick None"), Qt.Unchecked)):
            button = QPushButton(text)
            button.clicked.connect(lambda _, state=state: self._tick(state))
            row.addWidget(button)
        side.addLayout(row)

        self.picture_combo = QComboBox()
        self.picture_combo.setToolTip(tr("Results that don't have this picture show their main "
                                         "one"))
        self.look_combo = QComboBox()
        self.look_combo.setToolTip(tr("How the volumes are shown. The looks are those of the 3D "
                                      "view"))
        self.layout_combo = QComboBox()
        self.layout_combo.addItem(tr("One under the other"), ROWS)
        self.layout_combo.addItem(tr("In a grid"), GRID)
        self.scale_combo = QComboBox()
        self.scale_combo.addItem(tr("One scale for all"), TRUE_TIME)
        self.scale_combo.addItem(tr("All equally long"), SAME_LENGTH)
        self.scale_combo.setToolTip(
            tr("One scale: a second is as long in every film.\n"
               "Equally long: the middle of one film stands under the middle of the other"))
        self.height_slider = QSlider(Qt.Horizontal)
        self.height_slider.setRange(15, 250)
        self.height_slider.setValue(90)
        self.columns_spin = QSpinBox()
        self.columns_spin.setRange(0, 12)
        self.columns_spin.setSpecialValueText(tr("As it fits"))
        self.title_edit, self.note_edit = QLineEdit(), QLineEdit()
        self.title_edit.setPlaceholderText(tr("Title"))
        self.note_edit.setPlaceholderText(tr("A line under the title"))
        self.details_check = QCheckBox(tr("Say which part, and how sampled"))
        self.details_check.setChecked(True)
        self.dark_combo = QComboBox()
        self.dark_combo.addItem(tr("White, to print"), False)
        self.dark_combo.addItem(tr("Dark, for screens"), True)
        self.width_combo = QComboBox()
        for width in _WIDTHS:
            self.width_combo.addItem(tr("{width:,} px wide", width=width), width)
        self.width_combo.setCurrentIndex(_WIDTHS.index(4000))
        self._form = form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        for name, widget in (
                (tr("Picture:"), self.picture_combo), (tr("Look:"), self.look_combo),
                (tr("Arrange:"), self.layout_combo),
                (tr("Time:"), self.scale_combo), (tr("Row height:"), self.height_slider),
                (tr("Columns:"), self.columns_spin), (tr("Title:"), self.title_edit),
                (tr("Note:"), self.note_edit), ("", self.details_check),
                (tr("Background:"), self.dark_combo), (tr("Size:"), self.width_combo)):
            form.addRow(name, widget)
        side.addLayout(form)
        self.size_label = QLabel()
        self.size_label.setWordWrap(True)
        self.size_label.setStyleSheet("color: #b0b0b0;")
        side.addWidget(self.size_label)
        buttons = QDialogButtonBox()
        self.save_btn = buttons.addButton(tr("Save…"), QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        side.addWidget(buttons)

        layout.addWidget(holder)
        self.page = _Page()
        layout.addWidget(self.page, 1)
        self.page.resized.connect(self._later.start)

        self._fill_pictures()
        self.picture_combo.currentIndexChanged.connect(self._on_picture_chosen)
        for combo in (self.look_combo, self.layout_combo, self.scale_combo, self.dark_combo,
                      self.width_combo):
            combo.currentIndexChanged.connect(self._refresh)
        for number in (self.height_slider, self.columns_spin):
            number.valueChanged.connect(self._refresh)
        for edit in (self.title_edit, self.note_edit):
            edit.textChanged.connect(self._refresh)
        self.details_check.toggled.connect(self._refresh)

    def _fill_pictures(self):
        """The pictures that the results have, each kind once."""
        found = {}
        sides = 0
        for pictures, _ in self._facts.values():
            sides = max(sides, sum(picture.time is not None for picture in pictures))
            for picture in pictures:
                found.setdefault(picture.key, picture.name)
        self.picture_combo.addItem(tr("The main one"), _MAIN)
        if sides > 1:
            self.picture_combo.addItem(tr("Every side with time"), _SIDES)
        if len(found) > 1:
            for key, name in found.items():
                self.picture_combo.addItem(name, key)
        if self._views is not None and any(has_3d(item.result) for item in self._facts):
            self.picture_combo.addItem(tr("3D view"), _VIEW)
            if not self._views.is_free():
                row = self.picture_combo.model().item(self.picture_combo.count() - 1)
                row.setEnabled(False)
                row.setText(tr("3D view (not while it is recorded)"))
            for text, name in self._views.choices():
                self.look_combo.addItem(text, name)
        self._form.setRowVisible(self.picture_combo, self.picture_combo.count() > 1)

    def _shows_volumes(self):
        return self.picture_combo.currentData() == _VIEW

    def _on_picture_chosen(self, *_):
        if self._shows_volumes():  # there is no time along a side to line up
            self.layout_combo.setCurrentIndex(self.layout_combo.findData(GRID))
        self._refresh()

    def _on_row_changed(self, _row):
        self._refresh()

    def _tick(self, state):
        self.list.blockSignals(True)
        for number in range(self.list.count()):
            self.list.item(number).setCheckState(state)
        self.list.blockSignals(False)
        self._refresh()

    # --- the sheet ----------------------------------------------------------------------

    def _rows(self):
        rows = (self.list.item(number) for number in range(self.list.count()))
        return [(row.text(), row.data(Qt.UserRole)) for row in rows
                if row.checkState() == Qt.Checked]

    def _wanted(self, pictures):
        """Those of the *pictures* of one result that go on the page."""
        key = self.picture_combo.currentData()
        if key == _SIDES:
            return [picture for picture in pictures if picture.time] or pictures[:1]
        return [picture for picture in pictures if picture.key == key] or pictures[:1]

    def _volumes(self, rows):
        """``{item: its view or None}`` of those that are shown as volumes."""
        if not self._shows_volumes():
            return {}
        name = self.look_combo.currentData()
        return {item: self._views.taken.get((item, name)) for _, item in rows
                if has_3d(item.result)}

    def sheet(self):
        entries, seconds, frames = [], [], []
        rows = self._rows()
        volumes = self._volumes(rows)
        box = common_box(volumes.values())
        kind = AS_LEFT if self.look_combo.currentData() == OWN else ALIKE
        for title, item in rows:
            pictures, lasting = self._facts[item]
            for picture in [_VIEW_PICTURE] if item in volumes else self._wanted(pictures):
                details = details_of(picture, lasting, len(pictures) > 1 and item not in volumes)
                entry = Entry(
                    title.strip(), details if self.details_check.isChecked() else "",
                    picture.path, picture.time,
                    backwards=lasting is not None and lasting.backwards)
                if item in volumes:
                    view = volumes[item]
                    entry = replace(entry, volume=kind, box=box) if view is None else replace(
                        entry, volume=kind, box=box, path=view.path, paper=view.paper)
                entries.append(entry)
                seconds.append(lasting.seconds if lasting else None)
                frames.append(lasting.frames if lasting else 0)
        entries, in_seconds = comparison_sheet.with_common_length(entries, seconds, frames)
        return Sheet(
            entries, self.title_edit.text().strip(), self.note_edit.text().strip(),
            self.layout_combo.currentData(), self.scale_combo.currentData(), in_seconds,
            self.height_slider.value() / 1000, self.columns_spin.value(),
            self.dark_combo.currentData())

    def _refresh(self, *_):
        volumes = self._volumes(self._rows())
        if self._views is not None:
            self._views.want(volumes, self.look_combo.currentData())
        sheet = self.sheet()
        rows = sheet.layout == ROWS
        self._form.setRowVisible(self.look_combo, self._shows_volumes())
        self._form.setRowVisible(self.height_slider, rows)
        self._form.setRowVisible(self.scale_combo, rows and sheet.has_scale)
        self._form.setRowVisible(self.columns_spin, not rows)
        self._refresh_size(sheet)
        self._later.start()

    def _shapes_on(self, sheet):
        """The sizes of the pictures of *sheet*."""
        shapes = []
        for entry in sheet.entries:
            key = entry.path, entry.box
            if key not in self._shapes:
                try:
                    self._shapes[key] = shapes_of(Sheet((entry,)))[0]
                except OSError:
                    if not entry.path:      # it is still being taken
                        shapes.append((4, 3))
                        continue
                    self._shapes[key] = 16, 9   # it has gone; saving says so
            shapes.append(self._shapes[key])
        return shapes

    def _refuse(self, text):
        """It can't be saved like this, and why."""
        self.size_label.setText(text)
        allow(self.save_btn, False, text)

    def _refresh_size(self, sheet):
        shapes = self._shapes_on(sheet)
        width = self.width_combo.currentData()
        if not shapes:
            self._refuse(tr("Tick at least one result."))
            return
        height = arrange(sheet, width, shapes)[2]
        if width * height > MOST_PIXELS:
            self._refuse(tr("{width:,} × {height:,} pixels are too many. Choose a "
                            "smaller size, or fewer results.", width=width,
                            height=height))
            return
        volumes = self._volumes(self._rows())
        left = self._views.left() if volumes else 0
        if left:
            self._refuse(
                tr("Taking picture {value} of {volumes}…", value=len(volumes) - left + 1,
                   volumes=len(volumes)))
            return
        failed = [entry.title for entry in sheet.entries if not entry.path]
        if failed:
            self._refuse(tr("These volumes can't be drawn: ") + ", ".join(failed)
                         + tr(". Untick them, or choose another picture."))
            return
        allow(self.save_btn, True)
        text = tr("{width:,} × {height:,} pixels as a picture. In a PDF the words stay words.",
                  width=width, height=height)
        most = max(shape[0] for shape in shapes)
        if sheet.has_scale and most > width:
            text += tr(" The longest picture has {most:,} moments; a wider page shows more of "
                       "them.", most=most)
        if volumes and (note := self._views.note(volumes, self.look_combo.currentData())):
            text += " " + note
        self.size_label.setText(text)

    def _on_small(self, path, picture):
        self._small[path] = picture
        self._later.start()

    def _show(self):
        """Draw the page as wide as there is room."""
        sheet = self.sheet()
        for entry in sheet.entries:
            if entry.path and entry.path not in self._small:
                self._small[entry.path] = None
                size = (_VIEW_PREVIEW if entry.volume else
                        _PREVIEW if entry.time != DOWN else _PREVIEW[::-1])
                self._reader.read(entry.path, entry.path, *size, keep_shape=False,
                                  keep_clear=True)
        if not sheet.entries:
            self.page.show_page(None)
            return
        shapes = self._shapes_on(sheet)
        ratio = self.devicePixelRatioF()
        width = round(self.page.room() * ratio)
        height = arrange(sheet, width, shapes)[2]
        page = QPixmap(width, min(height, 30_000))
        painter = QPainter(page)
        paint(painter, sheet, width, shapes, self._read)
        painter.end()
        page.setDevicePixelRatio(ratio)
        self.page.show_page(page)

    def _read(self, entry):
        import numpy as np
        picture = self._small.get(entry.path)
        if picture is None:  # it is still being read
            grey = QColor("#3a3a3a" if self.dark_combo.currentData() else "#e4e4e4")
            return np.full((2, 2, 3), (grey.red(), grey.green(), grey.blue()), np.uint8)
        return replace(entry, picture=picture).read()

    # --- saving -------------------------------------------------------------------------

    def _save(self):
        title = self.title_edit.text().strip()
        try:
            suggested = capture_path(self._folder, title, "comparison", "png")
        except OSError:
            suggested = os.path.join(os.path.expanduser("~"), "comparison.png")
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the sheet"), suggested,
            tr("PNG (*.png);;TIFF (*.tiff);;PDF, words stay words (*.pdf)"))
        if not path:
            return
        if os.path.splitext(path)[1].lower() not in (".png", ".tif", ".tiff", ".pdf"):
            path += ".png"
        missing = [entry.title for entry in self.sheet().entries
                   if not os.path.isfile(entry.path)]
        if missing:
            QMessageBox.warning(
                self, tr("Not saved"),
                tr("These pictures aren't in their place any more:\n\n") + "\n".join(missing))
            return
        self._path = path
        self.accept()

    def chosen(self):
        return self.sheet(), self._path, self.width_combo.currentData()

    def done(self, code):
        self._later.stop()
        self._reader.close()
        super().done(code)


class _Page(QScrollArea):
    """The page, as wide as the room beside the settings."""

    resized = Signal()

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setStyleSheet("QScrollArea { background: #333333; border: none; }")
        self._label = QLabel()
        self._label.setAlignment(Qt.AlignCenter)
        self._label.setStyleSheet("color: #b0b0b0; background: transparent;")
        self.setWidget(self._label)

    def room(self):
        return max(200, self.viewport().width() - 24)

    def show_page(self, page):
        if page is None:
            self._label.setPixmap(QPixmap())
            self._label.setText(tr("Nothing is ticked."))
        else:
            self._label.setPixmap(page)
        self._label.adjustSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()
