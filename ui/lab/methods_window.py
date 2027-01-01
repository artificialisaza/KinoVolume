"""What the numbers mean: the pages of ``lab.methods`` in a window beside the work."""

import re
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QTextBrowser,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from lab import methods
from utils.language import tr

_NAME = Qt.UserRole
_LINK = re.compile(r"https?://[^\s<]*[^\s<.,)]")


def _html(page):
    parts = [f"<h2>{escape(page.title)}</h2><p>{escape(page.meaning)}</p>",
             tr("<h4>How it is calculated</h4><p>{escape}</p>", escape=escape(page.formula)),
             tr("<h4>When it misleads</h4><p>{escape}</p>", escape=escape(page.misleads))]
    if page.reference:
        source = _LINK.sub(lambda found: f'<a href="{found[0]}" style="color: #e08a8a">'
                                         f"{found[0]}</a>", escape(page.reference))
        parts.append(tr("<h4>Source</h4><p>{source}</p>", source=source))
    return "".join(parts)


class MethodsWindow(QDialog):
    """Not modal, so that one can read and look at the chart at the same time."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("What the numbers mean"))
        self.resize(760, 520)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Find a word"))
        self.search.setAccessibleName(tr("Find a page"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.list = QTreeWidget()
        self.list.setHeaderHidden(True)
        self.list.setRootIsDecorated(False)
        self.list.setAccessibleName(tr("Pages"))
        for heading, pages in methods.SECTIONS.items():
            section = QTreeWidgetItem(self.list, [tr(heading)])
            section.setFlags(Qt.ItemIsEnabled)
            for name, page in pages.items():
                QTreeWidgetItem(section, [page.title]).setData(0, _NAME, name)
        self.list.expandAll()
        self.list.currentItemChanged.connect(lambda entry, _: self._show(entry))
        self.words = QTextBrowser()
        self.words.setOpenExternalLinks(True)
        self.words.setAccessibleName(tr("Explanation"))

        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.list, 1)
        across = QSplitter()
        across.setChildrenCollapsible(False)
        across.addWidget(left)
        across.addWidget(self.words)
        across.setStretchFactor(1, 1)
        across.setSizes([240, 520])
        cite = QLabel(tr("To cite: {citation}", citation=methods.CITATION))
        cite.setWordWrap(True)
        cite.setTextInteractionFlags(Qt.TextSelectableByMouse)
        copy = QPushButton(tr("Copy"))
        copy.setAccessibleName(tr("Copy the citation"))
        copy.clicked.connect(lambda: QApplication.clipboard().setText(methods.CITATION))
        foot = QHBoxLayout()
        foot.addWidget(cite, 1)
        foot.addWidget(copy)
        layout = QVBoxLayout(self)
        layout.addWidget(across, 1)
        layout.addLayout(foot)
        self.show_page("shots")

    def _entries(self):
        for index in range(self.list.topLevelItemCount()):
            section = self.list.topLevelItem(index)
            yield section, [section.child(row) for row in range(section.childCount())]

    def show_page(self, name):
        """Show the page about a measure, table or chart; other names change nothing."""
        page = methods.page(name)
        for _, entries in self._entries():
            for entry in entries:
                if page is not None and methods.page(entry.data(0, _NAME)) is page:
                    self.search.clear()
                    self.list.setCurrentItem(entry)
                    return

    def _show(self, entry):
        page = methods.page(entry.data(0, _NAME)) if entry is not None else None
        if page is not None:
            self.words.setHtml(_html(page))

    def _filter(self, text):
        wanted = text.casefold().split()
        for section, entries in self._entries():
            for entry in entries:
                words = methods.page(entry.data(0, _NAME)).text().casefold()
                entry.setHidden(not all(word in words for word in wanted))
            section.setHidden(all(entry.isHidden() for entry in entries))
