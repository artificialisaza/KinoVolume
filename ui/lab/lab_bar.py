"""The one row at the top of the Lab: the project, the pages, and what is shown beside them."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QWidget)

from ui import icons
from ui.commands import LAB_HELP, PAGES, Command
from ui.widgets.focus_ring import one_stop
from ui.widgets.short_label import ShortLabel
from ui.widgets.view_bar import ViewBar
from utils.language import tr

BACK = (Command("undo", tr("Undo"), "undo"), Command("redo", tr("Redo"), "redo"))
PANELS = (
    Command("left", tr("Films and Words"), "panel_left",
            tr("Show or hide the panel at the left: films and words"), "", True),
    Command("tables", tr("Tables"), "panel_bottom",
            tr("Show or hide the panel below: tables"), "", True),
    Command("right", tr("Details and Groups"), "panel_right",
            tr("Show or hide the panel at the right: details and groups"), "", True),
)
_PROJECT = Command("project", tr("Project"), "project", tr("New, open, save, import"))
_ANALYSE = Command("analyse_menu", tr("Analyse"), "analyse",
                   tr("Find the shots, and measure light, colour, movement and sound"))
_HELP = Command("help", tr("Help"), "info",
                tr("How to do things here, what the numbers mean, and the keys"))
_GUIDE = Command("guide", tr("Guide to the Lab"))


class PageSwitch(QWidget):
    """The five pages as one joined switch."""

    chosen = Signal(int)                # the number that projects keep

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self._group = QButtonGroup(self)
        for place, (number, command) in enumerate(PAGES):
            button = QToolButton()
            button.setObjectName("page")
            button.setProperty("end", {0: "first", len(PAGES) - 1: "last"}.get(place, ""))
            button.setText(command.text)
            button.setToolTip(command.hint)
            button.setAccessibleName(command.text)
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            icons.put(button, command.icon, 17)
            self._group.addButton(button, number)
            row.addWidget(button)
        one_stop(self._group)
        self._group.idClicked.connect(self.chosen)

    def button(self, number):
        return self._group.button(number)

    def show_page(self, number):
        self.button(number).setChecked(True)

    def show_icons(self, on):
        """The words of the pages are enough in a narrow window."""
        for button in self._group.buttons():
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if on else Qt.ToolButtonTextOnly)
        self.updateGeometry()               # now, and not when the next event comes


class LabBar(ViewBar):
    """What its buttons do is asked with ``asked``, by the names of ``ui/commands.py``.

    *fill_project* and *fill_analyse* add to a menu, just before it opens, what is in no list.
    """

    def __init__(self, fill_project, fill_analyse, able, parent=None):
        super().__init__(parent)
        self._able = able               # name -> why it can't be done now, or ""
        self.project_menu = self._menu(lambda menu: fill_project(menu))
        self.add_menu(_PROJECT, self.project_menu)
        self.title = ShortLabel(least=60)
        self.title.setObjectName("projectTitle")
        self.unsaved = QLabel(tr("not saved"))
        self.unsaved.setObjectName("quiet")
        self.unsaved.setToolTip(tr("There are changes that no file has yet"))
        self.add_widget(self.title)
        self.add_widget(self.unsaved)
        self.add(BACK, words=False, line=False)
        self.add_stretch()
        self.pages = PageSwitch()
        self.add_widget(self.pages)
        self.add_stretch()
        self.analyse_menu = self._menu(fill_analyse)
        self.analyse_button = self.add_menu(_ANALYSE, self.analyse_menu)
        self.add_line()
        self.add(PANELS, words=False, line=False)
        self.help_menu = self._menu(lambda menu: self.add_commands(menu, (_GUIDE, *LAB_HELP)))
        self.add_menu(_HELP, self.help_menu, words=False)

    def _menu(self, fill):
        menu = QMenu(self)
        menu.setToolTipsVisible(True)

        def renew():
            menu.clear()
            fill(menu)
        menu.aboutToShow.connect(renew)
        return menu

    def _fit(self):
        """The icons of the pages go before the word of "Analyse", which every film needs."""
        for icons_shown in (True, False):
            self.pages.show_icons(icons_shown)
            self._show_words(0)
            self._row.invalidate()
            if self._row.minimumSize().width() <= self.width():
                return
        super()._fit()

    def show_unsaved(self, on):
        if on is self.unsaved.isHidden():
            self.unsaved.setVisible(on)
            self._fit()

    def add_commands(self, menu, commands):
        """Commands as lines of a menu; what can't be done says why."""
        for command in commands:
            action = menu.addAction(command.text, lambda name=command.name: self.asked.emit(name))
            if command.icon:
                action.setIcon(icons.icon(command.icon))
            why = self._able(command.name)
            action.setEnabled(not why)
            action.setToolTip(why or command.hint)
