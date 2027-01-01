"""The guides of ``resources/guide`` in a window beside the work: contents, search, text."""

import os
import re

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QImage, QTextCharFormat, QTextCursor, QTextDocument)
from PySide6.QtWidgets import (
    QDialog, QLineEdit, QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from utils.language import language, tr
from utils.paths import resource_path

_BLOCK = Qt.UserRole
_LINK = "#f0a0a0"
_LEVELS = 3                     # headings that the contents have


def folder(code=None):
    """Where the guides are; English where a language has none."""
    here = resource_path("guide")
    found = os.path.join(here, code or language())
    return found if os.path.isdir(found) else os.path.join(here, "en")


def headings_of(path):
    """The headings of a guide that are in its contents, in their order."""
    with open(path, encoding="utf-8") as file:
        return [line.lstrip("#").strip() for line in file
                if re.match(rf"#{{1,{_LEVELS}}} ", line)]


def slug(title):
    """The name of a heading in links, as GitHub makes it."""
    return re.sub(r"[^\w\- ]", "", title.lower()).strip().replace(" ", "-")


class _Text(QTextBrowser):
    """Pictures are never wider than the text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pictures = {}
        self.setOpenLinks(False)

    def loadResource(self, kind, name):
        if kind != QTextDocument.ImageResource:
            return super().loadResource(kind, name)
        path = os.path.normpath(os.path.join(self.searchPaths()[0], name.toString()))
        if path not in self._pictures:
            self._pictures[path] = QImage(path)
        picture = self._pictures[path]
        room = max(200, self.viewport().width() - 40)
        if picture.isNull() or picture.width() <= room:
            return picture
        ratio = self.devicePixelRatioF()        # sharp on a fine screen too
        small = picture.scaledToWidth(min(round(room * ratio), picture.width()),
                                      Qt.SmoothTransformation)
        small.setDevicePixelRatio(small.width() / room)
        return small

    def sizeHint(self):
        return QSize(640, 560)


class GuideWindow(QDialog):
    """Not modal, so that one can read and try at the same time."""

    show_wanted = Signal(str)           # "films": a “Show me” link was clicked

    def __init__(self, parent=None, name="lab", code=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Guide"))
        self.resize(1000, 720)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Find a word"))
        self.search.setAccessibleName(tr("Find in the guide"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._next)
        self.contents = QTreeWidget()
        self.contents.setHeaderHidden(True)
        self.contents.setAccessibleName(tr("Contents"))
        self.contents.itemClicked.connect(lambda entry, _: self._go(entry))
        self.contents.currentItemChanged.connect(lambda entry, _: self._go(entry))
        self.text = _Text()
        self.text.setAccessibleName(tr("Guide"))
        self.text.anchorClicked.connect(self._on_link)
        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addWidget(self.contents, 1)
        across = QSplitter()
        across.setChildrenCollapsible(False)
        across.addWidget(left)
        across.addWidget(self.text)
        across.setStretchFactor(1, 1)
        across.setSizes([320, 680])
        layout = QVBoxLayout(self)
        layout.addWidget(across)
        self._language = code
        self.name = ""
        self._width = 0
        self.open_guide(name)

    # -- reading ------------------------------------------------------------------------

    def open_guide(self, name):
        if name == self.name:
            return
        here = folder(self._language)
        with open(os.path.join(here, f"{name}.md"), encoding="utf-8") as file:
            self._markdown = file.read()
        self.name = name
        self.text.setSearchPaths([here])
        self._draw()
        self._list()

    def _draw(self):
        self._width = self.text.viewport().width()
        document = self.text.document()
        document.setDocumentMargin(14)
        self.text.setMarkdown(self._markdown)
        cursor = QTextCursor(document)
        block = document.begin()
        after_list = False
        while block.isValid():                  # room between the parts, and links to be seen
            level = block.blockFormat().headingLevel()
            shape = block.blockFormat()
            shape.setTopMargin({1: 0, 2: 22, 3: 14}.get(
                level, 10 if after_list and not block.textList() else 3))
            after_list = bool(block.textList())
            shape.setBottomMargin(6 if level or not block.textList() else 2)
            cursor.setPosition(block.position())
            cursor.setBlockFormat(shape)
            for part in block.textFormats():
                if part.format.isAnchor():      # the blue of Qt can't be read on black
                    look = QTextCharFormat()
                    look.setForeground(QColor(_LINK))
                    cursor.setPosition(block.position() + part.start)
                    cursor.setPosition(block.position() + part.start + part.length,
                                       QTextCursor.KeepAnchor)
                    cursor.mergeCharFormat(look)
            block = block.next()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if abs(self.text.viewport().width() - self._width) > 40:        # pictures fit again
            place = self.text.verticalScrollBar()
            share = place.value() / max(1, place.maximum())
            self._draw()
            place.setValue(round(share * place.maximum()))

    def headings(self):
        """``(level, title, number of the block)`` in the order of the text."""
        found, block = [], self.text.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            if 0 < level <= _LEVELS:
                found.append((level, block.text(), block.blockNumber()))
            block = block.next()
        return found

    def _list(self):
        self.contents.clear()
        parents = {0: self.contents}
        for level, title, number in self.headings():
            above = max(entry for entry in parents if entry < level)
            entry = QTreeWidgetItem(parents[above], [title])
            entry.setData(0, _BLOCK, number)
            parents = {**{key: value for key, value in parents.items() if key < level},
                       level: entry}
        self.contents.expandAll()

    def _entries(self, above=None):
        above = above or self.contents.invisibleRootItem()
        for row in range(above.childCount()):
            yield above.child(row)
            yield from self._entries(above.child(row))

    # -- going places -------------------------------------------------------------------

    def _go(self, entry):
        if entry is not None:
            self._show_block(self.text.document().findBlockByNumber(entry.data(0, _BLOCK)))

    def _show_block(self, block):
        top = self.text.document().documentLayout().blockBoundingRect(block).top()
        self.text.verticalScrollBar().setValue(round(top) - 6)

    def show_heading(self, wanted):
        """Go to a heading by its title or by the name it has in links."""
        for entry in self._entries():
            if slug(entry.text(0)) == slug(wanted):
                self.contents.setCurrentItem(entry)
                self._go(entry)
                return True
        return False

    def show_part(self, english):
        """Go to the part with an English heading, in whatever language the guide is.

        The guides have the same parts in the same order.
        """
        path = os.path.join(folder("en"), f"{self.name}.md")
        for number, title in enumerate(headings_of(path)):
            if title == english:
                for entry in list(self._entries())[number:number + 1]:
                    self.contents.setCurrentItem(entry)
                    self._go(entry)
                    return True
        return False

    def _on_link(self, link):
        name = link.fragment()
        if link.scheme() in ("http", "https"):
            QDesktopServices.openUrl(link)
        elif name.startswith("show-"):
            self.show_wanted.emit(name[len("show-"):])
        elif link.path().endswith(".md"):
            self.open_guide(QUrl(link).fileName()[:-3])
            self.show_heading(name)
        else:
            self.show_heading(name)

    # -- finding ------------------------------------------------------------------------

    def _parts(self):
        """The text below each heading, with the heading, by the number of its block."""
        document, headings = self.text.document(), self.headings()
        ends = [number for _, _, number in headings[1:]] + [document.blockCount()]
        return {number: " ".join(document.findBlockByNumber(place).text()
                                 for place in range(number, end)).casefold()
                for (_, _, number), end in zip(headings, ends)}

    def _filter(self, text):
        wanted, parts = text.casefold().split(), self._parts()

        def fits(entry):
            below = [fits(entry.child(row)) for row in range(entry.childCount())]
            fit = all(word in parts[entry.data(0, _BLOCK)] for word in wanted)
            entry.setHidden(not (fit or any(below)))
            return fit or any(below)
        root = self.contents.invisibleRootItem()
        for row in range(root.childCount()):
            fits(root.child(row))
        self.text.moveCursor(QTextCursor.Start)
        if wanted:
            self._next()

    def _next(self):
        """The next place where it is written."""
        text = self.search.text().strip()
        if text and not self.text.find(text):
            self.text.moveCursor(QTextCursor.Start)
            self.text.find(text)
