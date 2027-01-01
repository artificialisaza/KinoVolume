"""Asks how to save the pictures of the page “Pictures”."""

import os
from dataclasses import replace
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel,
    QLineEdit, QRadioButton, QSpinBox, QVBoxLayout)

from export.comparison_sheet import GRID, MOST_PIXELS, Entry, Sheet, arrange, grid_columns
from lab import pictures
from lab.package import file_name
from ui.lab import picture_files, style
from ui.widgets.allow import allow
from utils.language import counted, tr
from utils.settings import load_setting, save_setting

SHEET, EACH = range(2)
ALL, CHOSEN = "all", "chosen"
_FOLDER = "lab_export_folder"
_WIDTHS = 2000, 3000, 4000, 6000, 8000, 12000
_ENDINGS = ((tr("PNG, a picture"), "png"), (tr("PDF, for printers"), "pdf"),
            (tr("TIFF, without loss"), "tif"))


class PicturesDialog(QDialog):
    """*parts* are all that are shown, *chosen* the places of the chosen ones among them."""

    def __init__(self, session, parts, chosen, title, note, own_scale=False, columns=0,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Save pictures"))
        self.setMinimumWidth(460)
        self.setStyleSheet(style.DOTS)
        self.session, self._parts, self._chosen = session, parts, chosen
        self._own_scale, self._name = own_scale, title
        self.saved = lambda title, paths: None      # what to do at the end
        self.failed = lambda title, error: None

        self.how = QButtonGroup(self)
        column = QVBoxLayout(self)
        for number, text in ((SHEET, tr("All on one sheet, with their names")),
                             (EACH, tr("Each as a picture of its own, as large as the film, "
                                       "and a table"))):
            button = QRadioButton(text)
            self.how.addButton(button, number)
            column.addWidget(button)
        self.which = QComboBox()
        self.which.setAccessibleName(tr("Which pictures"))
        self.which.addItem(counted(len(parts), "The one that is shown", "All {n}"), ALL)
        if chosen:
            self.which.addItem(tr("The {chosen} chosen", chosen=len(chosen)) if len(chosen) > 1
                               else tr("The chosen one"), CHOSEN)
        self.heading, self.note = QLineEdit(title), QLineEdit(note)
        self.columns = QSpinBox()
        self.columns.setRange(0, 40)
        self.columns.setSpecialValueText(tr("As it fits"))
        self.columns.setValue(columns)
        self.paper = QComboBox()
        self.paper.addItem(tr("White, to print"), False)
        self.paper.addItem(tr("Dark, for screens"), True)
        self.width_ = QComboBox()
        for width in _WIDTHS:
            self.width_.addItem(tr("{width} pixels wide", width=width), width)
        self.width_.setCurrentIndex(_WIDTHS.index(4000))
        self.ending = QComboBox()
        for text, ending in _ENDINGS:
            self.ending.addItem(text, ending)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignLeft)
        self.form.addRow(tr("Pictures"), self.which)
        self._only_sheet = (self.heading, self.note, self.columns, self.paper, self.width_,
                            self.ending)
        names = (tr("Title"), tr("Under the title"), tr("In a row"), tr("Paper"), tr("Size"),
                 tr("File"))
        for name, widget in zip(names, self._only_sheet, strict=True):
            self.form.addRow(name, widget)
        column.addLayout(self.form)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self.words.setStyleSheet("color: #999999")
        column.addWidget(self.words)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText(tr("Save…"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        column.addWidget(self.buttons)
        self.how.idToggled.connect(lambda _, on: on and self._check())
        for box in (self.which, self.width_, self.paper):
            box.currentIndexChanged.connect(lambda _: self._check())
        self.columns.valueChanged.connect(lambda _: self._check())
        self.heading.textChanged.connect(lambda _: self._check())
        self.how.button(SHEET).setChecked(True)

    def parts(self):
        """What will be saved, in the order that is shown."""
        if self.which.currentData() == ALL:
            return self._parts
        return [self._parts[place] for place in self._chosen]

    def sheet(self):
        return Sheet((), self.heading.text().strip(), self.note.text().strip(),
                     columns=self.columns.value(), dark=self.paper.currentData())

    def _height(self):
        """Of the sheet, in pixels."""
        parts = self.parts()
        sheet = replace(self.sheet(), layout=GRID, entries=tuple(
            Entry(part.name, part.details) for part in parts))
        return arrange(sheet, self.width_.currentData(), [part.size for part in parts])[2]

    def _check(self):
        on_sheet = self.how.checkedId() == SHEET
        for widget in self._only_sheet:
            self.form.setRowVisible(widget, on_sheet)
        parts, works = self.parts(), True
        if on_sheet:
            height, width = self._height(), self.width_.currentData()
            works = height * width <= MOST_PIXELS
            across = grid_columns(replace(self.sheet(), entries=tuple(parts)))
            text = (tr("{width} × {height} pixels, {across} in a row.", width=width, height=height,
                       across=across) if works else
                    tr("That would be too large. Choose a smaller size, or more in a row."))
            if works and max(height, width) > 30000:
                text += tr(" Many programs can't open pictures longer than 30 000 pixels.")
        else:
            text = (tr("A folder with {parts} pictures and “pictures.csv”: the film, time, words "
                       "and measures of each.", parts=len(parts)))
        if works and any(part.wanted.kind not in pictures.STILLS for part in parts):
            text += tr(" For the files many more frames are read than on screen, which takes a "
                       "while.")
        self.words.setText(text)
        allow(self.buttons.button(QDialogButtonBox.Save), works, text)
        self.adjustSize()

    def ask(self):
        """Where to save, or an empty text."""
        before = load_setting(_FOLDER, "") or os.path.dirname(self.session.path or "")
        if self.how.checkedId() == EACH:
            return QFileDialog.getExistingDirectory(self, tr("Where to save the pictures"), before)
        ending = self.ending.currentData()
        name = file_name(self.heading.text().strip() or tr("Pictures"))
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the sheet"), os.path.join(before, f"{name}.{ending}"), f"*.{ending}")
        return path if not path or path.lower().endswith(f".{ending}") else f"{path}.{ending}"

    def accept(self):
        path = self.ask()
        if not path:
            return
        save_setting(_FOLDER, path if self.how.checkedId() == EACH else os.path.dirname(path))
        self.save(path)
        super().accept()

    def save(self, path):
        if self.how.checkedId() == EACH:
            title = tr("Pictures")
            work = partial(picture_files.save_each, self.parts(), path, file_name(self._name),
                           self._own_scale)
        else:
            title = tr("Sheet")
            work = partial(picture_files.save_sheet, self.parts(), path, self.sheet(),
                           self.width_.currentData(), self._own_scale)
        saved, failed = self.saved, self.failed
        self.session.exports.add(tr("Saving the {lower}", lower=title.lower()), work,
                                 saved=lambda path: saved(title, [path]),
                                 failed=lambda error: failed(title, error))
