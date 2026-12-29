"""Saving charts, tables or everything together as files."""

import os
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QRadioButton, QStackedWidget, QVBoxLayout, QWidget)

from lab import charts, package
from ui.lab import style
from utils.settings import load_setting, save_setting

CHARTS, TABLES, PACKAGE = range(3)
_KINDS = (("Charts", "Pictures for a text or a slide"),
          ("Tables", "For a spreadsheet or a statistics program"),
          ("Research package", "One folder with everything, to publish or to keep"))
_FORMATS = (("svg", "SVG", "Sharp at any size, and can be changed in drawing programs"),
            ("pdf", "PDF", "Sharp at any size, for LaTeX and printers"),
            ("png", "PNG", "A picture of dots, for slides and word processors"))
_DPI = (("300 dots per inch", 300), ("600 dots per inch", 600))
_TABLES = (("observations", "Observations", "Sections, words, notes and measurements"),
           ("shots", "Shots", "Each shot with its length and the mean of each measure"),
           ("groups", "Groups", "The sections of each group, in all films"),
           ("topics", "Words, labels and groups", "Everything that has a name, in all films"),
           ("matrix", "Matrix", "As it is set in the tab “Matrix”"),
           ("timeseries", "Every frame", "All measures of each frame. This can be a large file"),
           ("codebook", "Codebook", "What the tracks, words and groups mean"),
           ("films", "Films", "The films with their speed, size and origin"))
_ENDINGS = (("CSV, for spreadsheets", "csv"), ("TSV, separated by tabs", "tsv"),
            ("JSON, for programs", "json"))
_FOLDER = "lab_export_folder"


def _dim(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: #999999")
    return label


class ExportDialog(QDialog):
    """Asks what to save.  The work itself is done in the background."""

    def __init__(self, session, charts_panel, tables_panel, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export from the Lab")
        self.setMinimumWidth(500)
        self.setStyleSheet(style.DOTS)
        self.session = session
        self._charts, self._tables = charts_panel, tables_panel
        self.saved = lambda title, paths: None      # what to do at the end
        self.failed = lambda title, error: None

        self.kinds = QButtonGroup(self)
        choices = QVBoxLayout()
        choices.setSpacing(4)
        for number, (title, about) in enumerate(_KINDS):
            button = QRadioButton(f"{title}:  {about[0].lower()}{about[1:]}")
            button.setAccessibleName(title)
            self.kinds.addButton(button, number)
            choices.addWidget(button)
        self.stack = QStackedWidget()
        for page in (self._chart_page(), self._table_page(), self._package_page()):
            self.stack.addWidget(page)
        self.kinds.idToggled.connect(self._on_kind)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText("Save…")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        column = QVBoxLayout(self)
        column.setSpacing(12)
        column.addLayout(choices)
        column.addWidget(self.stack)
        column.addWidget(self.buttons)
        self.kinds.button(CHARTS).setChecked(True)
        self._check()

    # -- the pages ----------------------------------------------------------------------

    @staticmethod
    def _page():
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 4, 0, 0)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        return page, form

    def _ticks(self, entries, on):
        boxes = {}
        for name, title, about in entries:
            box = QCheckBox(title)
            box.setToolTip(about)
            box.setChecked(name in on)
            box.toggled.connect(lambda _: self._check())
            boxes[name] = box
        return boxes

    @staticmethod
    def _choice(entries, name):
        box = QComboBox()
        box.setAccessibleName(name)
        for title, value in entries:
            box.addItem(title, value)
        return box

    def _format_row(self, on):
        """The boxes for the formats, and the one for the dots of a PNG."""
        boxes, row = self._ticks(_FORMATS, on), QHBoxLayout()
        dpi = self._choice(_DPI, "Dots of a PNG")
        boxes["png"].toggled.connect(dpi.setEnabled)
        dpi.setEnabled("png" in on)
        for box in boxes.values():
            row.addWidget(box)
        row.addWidget(dpi)
        row.addStretch(1)
        return boxes, dpi, row

    def _chart_page(self):
        page, form = self._page()
        kept = self.session.project.charts
        self.which = self._choice([("The chart that is shown", "shown"), *(
            [(f"All charts that are kept ({len(kept)})", "kept")] if kept else [])], "Which charts")
        form.addRow("Which:", self.which)
        self.formats, self.dpi, row = self._format_row(("svg", "png"))
        form.addRow("As:", row)
        size = charts.SIZE_NAMES.get(self._charts.spec.get("size"), "")
        form.addRow(_dim(f"The size is set beside the chart: {size}. "
                         "Text in SVG and PDF stays text."))
        return page

    def _table_page(self):
        page, form = self._page()
        self.names = self._ticks(_TABLES, ("observations", "shots", "groups", "matrix",
                                           "codebook"))
        column = QVBoxLayout()
        column.setSpacing(4)
        for name, _, about in _TABLES:
            row = QHBoxLayout()
            self.names[name].setMinimumWidth(130)
            row.addWidget(self.names[name])
            row.addWidget(_dim(about), 1)
            column.addLayout(row)
        form.addRow(column)
        self.ending = self._choice(_ENDINGS, "Kind of file")
        form.addRow("As:", self.ending)
        form.addRow(_dim("A blank cell means “not known”, never 0."))
        return page

    def _package_page(self):
        page, form = self._page()
        self.package_formats, self.package_dpi, row = self._format_row(("svg", "pdf", "png"))
        form.addRow("Charts as:", row)
        count = len(self.session.project.charts)
        kept = (f"{count} charts that are kept" if count > 1 else "the chart that is kept"
                if count else "no charts, because none is kept yet")
        form.addRow(_dim(
            f"Holds the project, all tables, the codebook, {kept}, how each number is "
            "calculated, and the versions of the programs. The project opens in KinoVolume "
            "with its analysis.\n\nThe films and pictures from them are not in it. Your notes "
            "are: read them once more before you publish."))
        return page

    # -- what is chosen -------------------------------------------------------------------

    def kind(self):
        return self.kinds.checkedId()

    def show_kind(self, kind):
        self.kinds.button(kind).setChecked(True)

    def _on_kind(self, kind, on):
        if on:
            self.stack.setCurrentIndex(kind)
            self._check()

    @staticmethod
    def _ticked(boxes):
        return [name for name, box in boxes.items() if box.isChecked()]

    def _check(self):
        if self.kind() < 0:
            return
        chosen = {CHARTS: self.formats, TABLES: self.names}.get(self.kind())
        self.buttons.button(QDialogButtonBox.Save).setEnabled(
            chosen is None or bool(self._ticked(chosen)))

    def specs(self):
        """``(title, spec)`` of the charts to save."""
        if self.which.currentData() == "kept":
            return [(charts.title_of(chart), chart.spec)
                    for chart in self.session.project.charts.values()]
        spec = self._charts.spec
        kept = self.session.project.charts.get(self._charts.chart_id)
        return [(charts.title_of(kept or charts.new_chart(spec)), spec)]

    # -- saving -----------------------------------------------------------------------------

    def ask_for_folder(self):
        titles = ("Where to save the charts", "Where to save the tables",
                  "Where to put the folder of the package")
        before = load_setting(_FOLDER, "") or os.path.dirname(self.session.path or "")
        return QFileDialog.getExistingDirectory(self, titles[self.kind()], before)

    def accept(self):
        folder = self.ask_for_folder()
        if not folder:
            return                      # back to the choices
        save_setting(_FOLDER, folder)
        self.save(folder)
        super().accept()

    def save(self, folder):
        """Begin to save.  A copy of the project is taken now; later changes don't count."""
        project, series = package.snapshot(self.session.project), self.session.series()
        title = _KINDS[self.kind()][0]
        panel = self._tables
        unit, combine = panel.unit.currentData() or "shot", panel.combine.currentData()
        if self.kind() == CHARTS:
            work = partial(package.write_charts, project, series, self.specs(), folder,
                           self._ticked(self.formats), self.dpi.currentData())
        elif self.kind() == TABLES:
            work = partial(package.write_tables, project, series, self._ticked(self.names),
                           folder, self.ending.currentData(), unit, combine,
                           panel.scale.currentData(), panel.yes_no.isChecked())
        else:
            features = {name: self.session.features(name) for name in project.sources}
            work = partial(package.write_package, project, features, folder,
                           self.session.view_state(), series,
                           self._ticked(self.package_formats), self.package_dpi.currentData(),
                           unit, combine)
        self.session.exports.add(
            f"Saving {title.lower()}", work,
            saved=lambda made: self.saved(title, [made] if isinstance(made, str) else made),
            failed=lambda error: self.failed(title, error))
