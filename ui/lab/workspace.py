"""The Lab: projects, pages, panels and what belongs to the whole window."""

import logging
import os
from contextlib import suppress

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QMessageBox, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout,
    QWidget)

from lab import LabError, package, store, subtitles
from lab.results import volume_values
from lab.shots import Detection
from lab.sound import MEASURES
from ui.commands import ANALYSE, FROM_LAB, INTO_LAB, PAGES, PROJECT
from ui.guide_window import GuideWindow
from ui.lab.charts_panel import ChartsPanel
from ui.lab.choices import open_section
from ui.lab.export_dialog import CHARTS, PACKAGE, TABLES, ExportDialog
from ui.lab.figure_dialog import FigureDialog
from ui.lab.film_page import FilmPage
from ui.lab.find_dialog import FindDialog
from ui.lab.groups_panel import GroupsPanel
from ui.lab.import_dialog import FILES, ImportDialog
from ui.lab.inspector import Inspector
from ui.lab.keys import HELP, Keys
from ui.lab.lab_bar import LabBar
from ui.lab.lab_tour import LabTour
from ui.lab.methods_window import MethodsWindow
from ui.lab.notice import Notice
from ui.lab.pictures_view import PicturesView
from ui.lab.sections_view import SectionsView
from ui.lab.session import LabSession
from ui.lab.side_panel import FilmList, TrackList
from ui.lab.strips import StripsView
from ui.lab.subtitle_dialog import SubtitleDialog
from ui.lab.tables_panel import TablesPanel
from ui.lab.timeline import TONES
from ui.lab.welcome import NextStep, Welcome
from ui.locate_video import ask_for_video
from ui.tour import example_film
from ui.widgets.export_status import ExportStatus
from ui.widgets.short_label import ShortLabel
from utils import preferences
from utils.find_video import find_video
from utils.language import moment, tr
from utils.reveal import BUTTON_TEXT, reveal
from utils.settings import load_setting, save_setting

logger = logging.getLogger(__name__)

PROJECTS = tr("Lab projects (*{suffix})", suffix=store.SUFFIX)
_LISTS = (".csv", ".tsv", ".json", ".edl", *subtitles.ENDINGS)
NARROW = 1200                   # below this the right panel is a drawer over the views
_ALONE = 1050                   # and below this only one view of the film shows
_TALL = 700                     # lower than this, the picture needs the room of the tables
_DRAWER = 390
_MESSAGE_MS = 7000
_RECENT, _MOST_RECENT = "lab_recent", 8
_NOT_ANALYSED = tr("This film wasn't analysed yet. That gives its cuts, brightness and colour.")
_NAMES = {number: command.name for number, command in PAGES}
_PANELS = ("left", "tables", "right")
#: The panels that a page has beside it until somebody chooses otherwise
_BESIDE = {"one_film": _PANELS, "films": ("left", "right"), "sections": ("left", "right"),
           "pictures": ("right",), "charts": ()}
_SENSITIVITY = ((tr("Fewer cuts"), 30), (tr("Normal"), 50), (tr("More cuts"), 70))


class LabWorkspace(QWidget):
    cuts_changed = Signal()             # the cuts of the film that is shown
    settings_wanted = Signal()          # of the whole app
    stands_changed = Signal()           # what :meth:`can` and :meth:`is_on` say may be different

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = LabSession(self)
        self.session.view_state = self.state
        self.page = FilmPage(self.session)
        self.strips = StripsView(self.session)
        self.sections = SectionsView(self.session, self.page.tools)
        self.charts = ChartsPanel(self.session)
        self.pictures = PicturesView(self.session)
        self.tables = TablesPanel(self.session)
        self.inspector = Inspector(self.session)
        self.groups = GroupsPanel(self.session)
        self.films = FilmList(self.session)
        self.tracks = TrackList(self.session, self.page.tools)
        self.notice = Notice()
        self._seen = None               # the result that was brought here last
        self._unwanted = False          # changes that the user doesn't want to save
        self._narrow, self._tall = False, True
        self._chosen = {}               # page -> the panels somebody opened or closed there
        self._placing = False           # the panels change because the page does
        self._sizes = {}                # of splitters, from when all their parts were seen
        self._right_wide = _DRAWER
        self._actions = {}
        self._methods = None            # the window with what the numbers mean
        self._guide = None              # the window that explains how to work here
        self.dialog = None              # the one for import or export that is open

        self._make_actions()
        self._build()
        self.keys = Keys(self.session, self.page)
        self.keys.open_item = self.open_item
        for canvas in (*self.page.canvases(), self.strips.canvas, self.sections.canvas,
                       self.charts.canvas, self.pictures.canvas):
            canvas.on_key = self.keys
        self.tables.set_key_handler(self.keys)
        for view in (self.page.picture, self.page.volume.canvas, self.page.side, self.page.top,
                     self.page.timeline, self.tables):
            view.activated.connect(self.open_item)
        self.strips.opened.connect(self.open_section)
        self.strips.chart_wanted.connect(self.chart_of)
        self.sections.opened.connect(self.open_section)
        self.charts.opened.connect(self.open_section)
        self.pictures.opened.connect(self.open_section)
        self.pictures.save_wanted.connect(self.save_pictures)
        self.pictures.method_wanted.connect(self.explain)
        self.charts.export_wanted.connect(lambda: self.export(CHARTS))
        self.charts.method_wanted.connect(self.explain)
        self.tables.export_wanted.connect(lambda: self.export(TABLES))
        for view in (self.page.volume, self.sections):
            view.figure_wanted.connect(self.save_view)
        self.inspector.method_wanted.connect(self.explain)
        self.session.message.connect(self.tell)
        self._stands = QTimer(self, singleShot=True, interval=0)    # many changes are one
        self._stands.timeout.connect(self._show_standing)
        for signal in (self.session.changed, self.session.replaced, self.session.films_changed,
                       self.session.film_changed, self.session.features_changed,
                       self.session.saved_changed, self.session.jobs.changed,
                       self.pages.currentChanged):
            signal.connect(lambda *_: self._stands.start())
        self.session.saved_changed.connect(self._show_standing)
        self.session.shots_changed.connect(self.cuts_changed)
        self.session.features_changed.connect(self.cuts_changed)
        self.welcome.asked.connect(self._take_step)
        self.welcome.film_wanted.connect(self.session.add_film)
        self.next_step.asked.connect(self._take_step)
        self.setAcceptDrops(True)
        self.setMinimumSize(900, 480)       # else the panel that becomes a drawer keeps it wide
        self._show_standing()
        self._offer_recovery()

    # -- building -----------------------------------------------------------------------

    def _make_actions(self):
        for name, title, key, work in (
                ("new", tr("New Project"), QKeySequence.New, self.new),
                ("open", tr("Open…"), QKeySequence.Open, self.ask_open),
                ("save", tr("Save"), QKeySequence.Save, self.save),
                ("save_as", tr("Save as…"), QKeySequence.SaveAs, self.save_as),
                ("undo", tr("Undo"), QKeySequence.Undo, self.session.undo),
                ("redo", tr("Redo"), QKeySequence.Redo, self.session.redo),
                ("guide", tr("Guide to the Lab"), QKeySequence.HelpContents, self.show_guide),
                ("keys", tr("Keys"), QKeySequence("?"), self.show_keys)):
            action = QAction(title, self)
            action.setShortcut(key)
            action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            action.triggered.connect(lambda _=False, work=work: work())
            self.addAction(action)
            self._actions[name] = action

    def _build(self):
        self._left = QSplitter(Qt.Vertical)
        self._left.addWidget(self.films)
        self._left.addWidget(self.tracks)
        self._left.setStretchFactor(1, 1)
        self._left.setSizes([170, 400])
        self._left.setMinimumWidth(max(244, self.films.minimumSizeHint().width()))
        self._right = QTabWidget()
        self._right.setDocumentMode(True)
        self._right.tabBar().setDrawBase(False)
        self._right.addTab(self.inspector, tr("Details"))
        self._right.addTab(self.groups, tr("Groups"))
        self._right.setMinimumWidth(260)
        self._right.setAutoFillBackground(True)
        self.pages = QStackedWidget()
        for page in (self.page, self.strips, self.sections, self.charts, self.pictures):
            self.pages.addWidget(page)      # new ones at the end: projects keep the number
        self._middle = QSplitter(Qt.Vertical)
        self.welcome, self.next_step = Welcome(), NextStep()
        self._stack = QStackedWidget()      # without a film there is nothing on any page
        self._stack.addWidget(self.pages)
        self._stack.addWidget(self.welcome)
        self._middle.addWidget(self._stack)
        self._middle.addWidget(self.tables)
        self._middle.setStretchFactor(0, 1)
        self._middle.setSizes([640, 210])
        self._across = QSplitter(Qt.Horizontal)
        for widget in (self._left, self._middle, self._right):
            self._across.addWidget(widget)
        self._across.setStretchFactor(1, 1)
        self._across.setSizes([270, 820, 340])
        self._splitters = {"left": self._left, "middle": self._middle, "across": self._across,
                           **self.page.splitters}
        for splitter in (self._left, self._middle, self._across):
            splitter.setChildrenCollapsible(False)

        self.tour = LabTour(self)
        self._words = ShortLabel()
        self._words.setAccessibleName(tr("Messages"))
        self._clear_words = QTimer(self, singleShot=True, interval=_MESSAGE_MS)
        self._clear_words.timeout.connect(self._words.clear)
        foot = QHBoxLayout()
        foot.setContentsMargins(8, 0, 4, 0)
        foot.addWidget(self._words, 1)
        for queue in (self.session.exports, self.session.jobs):
            foot.addWidget(ExportStatus(queue, self, verb=""))
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._make_bar())
        column.addWidget(self.tour.strip)
        column.addWidget(self.notice)
        column.addWidget(self.next_step)
        column.addWidget(self._across, 1)
        column.addLayout(foot)
        self._words.setMinimumHeight(24)

    def _make_bar(self):
        self.bar = LabBar(self._fill_project_menu, self._fill_analyse_menu, self.why_not)
        self.bar.asked.connect(self.do)
        self.bar.pages.chosen.connect(self.show_page)
        self.title, self.analyse_button = self.bar.title, self.bar.analyse_button
        self._project_menu, self._analyse_menu = self.bar.project_menu, self.bar.analyse_menu
        self._panels = {name: (self.bar.buttons[name], widget) for name, widget in (
            ("left", self._left), ("tables", self.tables), ("right", self._right))}
        for button, _ in self._panels.values():
            button.setChecked(True)
            button.toggled.connect(lambda _: self._on_panel())
        for menu in (self._project_menu, self._analyse_menu, self.bar.help_menu):
            menu.aboutToShow.emit()     # a menu that never opened says what is in it, too
        self.bar.pages.show_page(0)
        return self.bar

    # -- what one can do here, by name -------------------------------------------------------

    def _works(self):
        """What each name of ``ui/commands.py`` does."""
        return {
            **{command.name: lambda number=number: self.show_page(number)
               for number, command in PAGES},
            **{name: button.toggle for name, (button, _) in self._panels.items()},
            "new": self.new, "open": self.ask_open, "save": self.save, "save_as": self.save_as,
            "undo": self.session.undo, "redo": self.session.redo,
            "add_film": self.films.add, "import": self.ask_import,
            "analyse": self.analyse, "analyse_motion": lambda: self.analyse(motion=True),
            "analyse_stretch": lambda: self.analyse(stretch=self.session.window),
            "listen": self.listen, "find": self.ask_find,
            "export_charts": lambda: self.export(CHARTS),
            "export_tables": lambda: self.export(TABLES),
            "export_pictures": self._export_pictures, "export_view": self.save_view,
            "export_package": lambda: self.export(PACKAGE),
            "lab_steps": self.show_around, "guide": self.show_guide, "numbers": self.explain,
            "keys": self.show_keys}

    def do(self, name):
        """Do what a menu or a button asks for; what can't be done says why."""
        why = self.why_not(name)
        if why:
            self.tell(why)
        else:
            self._works()[name]()

    def can(self, name):
        return not self.why_not(name)

    def is_on(self, name):
        """Whether it is the page that is shown, or a panel that is open."""
        if name in self._panels:
            return self._panels[name][0].isChecked()
        return name == _NAMES[self.pages.currentIndex()]

    def why_not(self, name):
        """What is missing for it, or an empty text."""
        session = self.session
        if name in ("undo", "redo"):
            text = session.history.undo_text() if name == "undo" else session.history.redo_text()
            return "" if text else (
                tr("Nothing to undo") if name == "undo" else tr("Nothing to redo"))
        if name in {command.name for command in FROM_LAB}:
            if not session.project.sources:
                return tr("There is nothing to export yet. Add a film first")
            if name == "export_view" and self.pages.currentWidget() is not self.sections and (
                    not session.file_of(session.source_id)):
                return tr("The 3D view can be saved when a film is open and its file is found")
        if name in {command.name for command in ANALYSE} or name == "find_cuts":
            if not session.source_id:
                return tr("Add a film first")
            if not session.file_of(session.source_id):
                return tr("{title} isn't on this computer", title=session.source.title)
            if session.is_analysing() and name != "find":
                return tr("Something is being calculated already. It can be cancelled below")
            if name == "find_cuts" and not session.features().done.any():
                return tr("Analyse the film first")
        return ""

    def _show_standing(self):
        self._show_title()
        self._show_next_step()
        self.stands_changed.emit()

    def _show_next_step(self):
        """What there is to do while there isn't much here yet."""
        session, name = self.session, _NAMES[self.pages.currentIndex()]
        film = self._seen[1] if self._seen else None
        known = {session.file_of(source_id) for source_id in session.project.sources}
        self.welcome.show_page(name, film if film not in known else None)
        self._stack.setCurrentIndex(0 if session.project.sources else 1)
        self.next_step.renew(name, session.project, session.source_id)
        if self.tour.is_running():          # one thing at a time
            self.next_step.hide()
        if self.notice.words.text() == _NOT_ANALYSED:       # said once is enough
            self.notice.setVisible(bool(self.notice.buttons) and self.next_step.isHidden())

    def _take_step(self, name):
        """A button of the first steps, or of a page that still lacks something."""
        if name == "words":
            self.show_place(0, "left")
            self.tracks.add_word()
        elif name == "example":
            self.session.add_film(example_film())
        else:
            self.do(name)

    # -- the walk through the window ------------------------------------------------------

    def places(self):
        """Which page and panels are shown, to come back to them."""
        return self.pages.currentIndex(), {name: dict(now) for name, now in self._chosen.items()}

    def put_places(self, places):
        index, self._chosen = places
        self.show_page(index)
        self._place_panels()
        self._show_next_step()

    def show_place(self, index, panel=""):
        """A page, with a panel that somebody needs to see now."""
        self.show_page(index)
        if panel:
            self._panels[panel][0].setChecked(True)
        self._show_next_step()

    def _fill_analyse_menu(self, menu):
        self.bar.add_commands(menu, ANALYSE)
        menu.addSeparator()
        why = self.why_not("find_cuts")
        for title, sensitivity in _SENSITIVITY:
            action = menu.addAction(
                tr("Find cuts again: {lower}", lower=title.lower()),
                lambda value=sensitivity: self.find_shots(Detection(sensitivity=value)))
            action.setEnabled(not why)
            action.setToolTip(why or tr("The cuts you made or confirmed stay as they are"))

    def _export_pictures(self):
        self.show_page(4)
        self.save_pictures()

    # -- panels and narrow windows ------------------------------------------------------

    def _on_panel(self):
        if self._placing:
            return
        name = _NAMES[self.pages.currentIndex()]
        seen = self._beside(name)
        now = {panel: button.isChecked() for panel, (button, _) in self._panels.items()}
        if self._narrow:                # a drawer is opened for a moment
            now["right"] = seen["right"]
        if now != seen:
            self._chosen[name] = now
        self._show_panels()
        self._stands.start()

    def _beside(self, name):
        """Which panels the page with this name has: as they were left there, or as usual."""
        return self._chosen.get(name) or {
            panel: panel in _BESIDE[name] and (panel != "tables" or self._tall)
            for panel in _PANELS}

    def _place_panels(self):
        """The panels of the page that is shown.  A drawer stays closed until it is wanted."""
        self._placing = True
        for panel, on in self._beside(_NAMES[self.pages.currentIndex()]).items():
            self._panels[panel][0].setChecked(on and not (self._narrow and panel == "right"))
        self._placing = False
        self._show_panels()

    def _note_sizes(self):
        """How the room is divided, for when a closed panel comes back."""
        for name, splitter in self._splitters.items():
            if all(splitter.sizes()):
                self._sizes[name] = splitter.sizes()

    def _show_panels(self):
        self._note_sizes()
        for button, widget in self._panels.values():
            widget.setVisible(button.isChecked())
        if self._narrow:
            self._place_drawer()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow, tall = self.width() < NARROW, self.height() >= _TALL
        turned, self._tall = tall != self._tall, tall
        self.page.set_alone(self.width() < _ALONE)
        if narrow != self._narrow:
            self._narrow = narrow
            if narrow:
                if self.isVisible():
                    self._right_wide = self._right.width() or self._right_wide
                self._right.setParent(self)
            else:
                self._across.addWidget(self._right)
                left = self._across.sizes()[0]
                self._across.setSizes([left, self.width() - left - self._right_wide,
                                       self._right_wide])
            self._place_panels()
        elif turned:
            self._place_panels()
        elif narrow:
            self._place_drawer()

    def _place_drawer(self):
        """The right panel lies over the views, against the right edge."""
        place = self._across.geometry()
        width = min(_DRAWER, place.width() - 40)
        self._right.setGeometry(place.right() - width + 1, place.top(), width, place.height())
        self._right.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._narrow and self._place_drawer())
        if self.focusWidget() is None:
            self.page.picture.setFocus()

    def chart_of(self, kind, values):
        """A chart of what is on the page “Films”."""
        self.charts.show_kind(kind, **values)
        self.show_page(3)

    def show_page(self, index):
        self.bar.pages.show_page(index)
        self.page.player.pause()
        if index != self.pages.currentIndex():
            self.pages.setCurrentIndex(index)
            self._place_panels()
        (self.page.picture, self.strips.canvas, self.sections.canvas,
         self.charts.canvas, self.pictures.canvas)[index].setFocus()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.page.player.pause()

    # -- words --------------------------------------------------------------------------

    def tell(self, text):
        self._words.setText(text)
        self._words.setToolTip(text)
        self._clear_words.start()

    def _show_title(self):
        history = self.session.history
        self.title.setText(self.session.title())
        self.title.setToolTip(self.session.path or tr("This project has no file yet"))
        self.bar.show_unsaved(bool(self.session.has_changes()))
        for name, title, text in (("undo", tr("Undo"), history.undo_text()),
                                  ("redo", tr("Redo"), history.redo_text())):
            self.bar.set_enabled(name, bool(text),
                                 f"{title}: {text}" if text else self.why_not(name))

    def show_keys(self):
        QMessageBox.information(self, tr("Keys in the Lab"), HELP)

    # -- projects -----------------------------------------------------------------------

    def _fill_project_menu(self, menu):
        new_open, saving = PROJECT[:2], PROJECT[2:]
        self.bar.add_commands(menu, new_open)
        recent = [path for path in load_setting(_RECENT, []) if os.path.exists(path)]
        if recent:
            more = menu.addMenu(tr("Open Recent"))
            more.setToolTipsVisible(True)
            for path in recent:
                more.addAction(os.path.basename(path), lambda path=path: self.open(path)
                               ).setToolTip(path)
        menu.addSeparator()
        self.bar.add_commands(menu, saving)
        menu.addSeparator()
        self.bar.add_commands(menu, INTO_LAB)
        out = menu.addMenu(tr("Export"))
        out.setToolTipsVisible(True)
        self.bar.add_commands(out, FROM_LAB)
        menu.addSeparator()
        menu.addAction(tr("Settings…"), self.settings_wanted.emit)

    def show_around(self):
        """Walk through this window, a step at a time."""
        self.tour.start()

    # -- files that go out and come in ---------------------------------------------------

    def show_guide(self, heading=""):
        """Open the guide beside the work, at a heading."""
        if self._guide is None:
            self._guide = GuideWindow(self)
            self._guide.show_wanted.connect(self._show_from_guide)
        self._guide.open_guide("lab")
        self._guide.show()
        self._guide.raise_()
        self._guide.activateWindow()
        if heading:
            self._guide.show_heading(heading)

    def show_guide_part(self, name, english):
        """What a small “i” leads to: a part, by its heading in the English guide."""
        self.show_guide()
        self._guide.open_guide(name)
        self._guide.show_part(english)

    def _show_from_guide(self, name):
        pages = ("one-film", "films", "sections", "charts", "pictures")
        if name in pages:
            self.show_page(pages.index(name))

    def explain(self, name=""):
        """Open the pages about the measures, at the one called *name*."""
        if self._methods is None:
            self._methods = MethodsWindow(self)
        self._methods.show_page(name)
        self._methods.show()
        self._methods.raise_()
        self._methods.activateWindow()

    def export(self, kind):
        if not self.session.project.sources:
            self.tell(tr("There is nothing to export yet. Add a film first"))
            return
        dialog = ExportDialog(self.session, self.charts, self.tables, self)
        dialog.show_kind(kind)
        self._open_saving(dialog)

    def save_view(self):
        """Ask how to save the volumes of the page Sections, or else that of the film."""
        if self.pages.currentWidget() is self.sections:
            dialog = self.sections.figure_dialog(self)
            if dialog is None:
                self.tell(tr("Choose what to show first; it can be saved if the film is found"))
            else:
                self._open_saving(dialog)
            return
        if self.session.source is None or not self.session.file_of(self.session.source_id):
            self.tell(tr("The 3D view can be saved when a film is open and its file is found"))
            return
        self._open_saving(FigureDialog(
            self.session, self.page.volume.canvas, self.page.slices, self))

    def save_pictures(self):
        """Ask how to save what the page Pictures shows."""
        dialog = self.pictures.dialog(self)
        if dialog is None:
            self.tell(tr("Choose what to show first; it can be saved if the film is found"))
        else:
            self._open_saving(dialog)

    def _open_saving(self, dialog):
        dialog.saved = self._on_saved
        dialog.failed = lambda title, error: QMessageBox.warning(
            self, tr("{what} not saved", what=title),
            tr("{title} couldn't be saved.\n\n{error}", title=title, error=error))
        self._open_dialog(dialog)

    def _open_dialog(self, dialog):
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        self.dialog = dialog
        dialog.finished.connect(lambda _: setattr(self, "dialog", None))
        dialog.open()

    def _on_saved(self, title, paths):
        """Say so, and warn of names of folders in what is meant to be published."""
        text = tr("Saved: {basename}",
                  basename=os.path.basename(paths[0])) if len(paths) == 1 else (
            tr("Saved {paths} files in “{basename}”", paths=len(paths),
               basename=os.path.basename(os.path.dirname(paths[0]))))
        found = package.personal_paths(paths[0]) if os.path.isdir(paths[0]) else []
        if found:
            files = ", ".join(sorted({os.path.basename(name) for name, _ in found})[:3])
            text += (tr(". Something you wrote names a folder of a computer ({value}), in "
                        "{files}. Look at it before you publish the package", value=found[0][1],
                        files=files))
        self.notice.offer(text, (BUTTON_TEXT, lambda: reveal(paths[0])), close=tr("Close"))

    def ask_import(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Import tables, shot lists or subtitles"),
                                                self._folder(), FILES)
        if paths:
            self.import_files(paths)

    def import_files(self, paths):
        """Show what the files would bring; the dialog does it."""
        said = [path for path in paths if path.lower().endswith(subtitles.ENDINGS)]
        try:
            if said and len(paths) > 1:
                raise LabError(tr("Import subtitles one file at a time, so that each finds its "
                                  "film"))
            dialog = (SubtitleDialog if said else ImportDialog)(
                self.session, paths[0] if said else paths, self)
        except LabError as error:
            QMessageBox.warning(self, tr("Can't be imported"), f"{error}.".replace("..", "."))
            return
        self._open_dialog(dialog)

    def may_leave(self):
        """Ask about unsaved changes.  Returns whether the project can be closed."""
        self._unwanted = False
        if not self.session.has_changes():
            return True
        answer = self.ask_about_changes()
        if answer == "save":
            return self.save()
        self._unwanted = answer == "discard"
        return self._unwanted

    def ask_about_changes(self):
        """``save``, ``discard`` or ``stay``."""
        answer = QMessageBox.question(
            self, tr("Unsaved changes"), tr("Save the changes in “{title}”?",
                                        title=self.session.title()),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return {QMessageBox.Save: "save", QMessageBox.Discard: "discard"}.get(answer, "stay")

    def new(self):
        if self.may_leave():
            self._seen = None
            self.notice.clear()
            self.session.new()

    def ask_open(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Open a Lab project"), self._folder(),
                                              PROJECTS)
        if path:
            self.open(path)

    def _folder(self):
        return os.path.dirname(self.session.path) if self.session.path else ""

    def open(self, path):
        """Open a project file and put everything back where it was."""
        if not self.may_leave():
            return False
        newer = store.recoverable(path)
        if newer and self.ask_newer(newer[0]):
            opened = self.session.recover(newer[0], path)
        else:
            opened = self.session.open(path)
            if opened and newer:
                self.session.discard()
        if not opened:
            return False
        self.notice.clear()
        self._restore(self.session.project.view_state)
        self._note_recent(path)
        missing = [source.title for source in self.session.project.sources.values()
                   if self.session.file_of(source.id) is None]
        if missing:
            self.tell(tr("Not found on this computer: {join}. Use “Find File…” on the left",
                         join=', '.join(missing)))
        return True

    def ask_newer(self, autosave):
        """Whether to go on with changes that were never saved."""
        when = moment(os.path.getmtime(autosave))
        return QMessageBox.question(
            self, tr("Unsaved changes found"),
            tr("The Lab ended with changes from {when} that weren't saved. Open them?\n\n"
               "No opens the project as it was saved, and the changes are lost.", when=when),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes

    def save(self):
        if self.session.path is None:
            return self.save_as()
        return self._save_to(self.session.path)

    def save_as(self):
        start = self.session.path or os.path.join(
            os.path.expanduser("~"), self.session.title() + store.SUFFIX)
        path, _ = QFileDialog.getSaveFileName(self, tr("Save the project"), start, PROJECTS)
        if not path:
            return False
        return self._save_to(path if path.endswith(store.SUFFIX) else path + store.SUFFIX)

    def _save_to(self, path):
        if not self.session.save(path):
            return False
        self._note_recent(path)
        return True

    @staticmethod
    def _note_recent(path):
        path = os.path.abspath(path)
        before = [other for other in load_setting(_RECENT, []) if other != path]
        save_setting(_RECENT, [path, *before][:_MOST_RECENT])

    def _offer_recovery(self):
        """Projects that never had a file and weren't closed properly."""
        found = store.recoverable()
        if not found:
            return
        path = found[0]
        when = moment(os.path.getmtime(path))

        def forget():
            with suppress(OSError):
                os.remove(path)
            self._offer_recovery()

        def recover():
            if self.may_leave() and self.session.recover(path):
                self._restore(self.session.project.view_state)
        self.notice.offer(tr("A project that was never saved was found, from {when}.", when=when),
                          (tr("Open it"), recover), (tr("Delete it"), forget))

    # -- what is generated and loaded in the rest of the app ----------------------------

    def bring(self, result, film=None):
        """Come from the other views, with their open result and their film.

        The same result is only brought once: whoever comes back finds the Lab as it was.
        """
        mark = (id(result) if result else None, film)
        if mark == self._seen or mark == (None, None):
            return
        self._seen = mark
        info = (result or {}).get("source_video") or {}
        values = volume_values(result)
        if info:
            path = find_video(info, (result or {}).get("output_dir") or "")[0]
            if path is None and film and os.path.basename(film) == info.get("filename"):
                path = film
        else:
            path = film
        if path is None:
            if info:
                self.notice.offer(
                    tr("The film of this result, {get}, wasn't found.", get=info.get("filename")),
                    (tr("Find it…"), lambda: self._locate(info, values)))
            return
        self._bring_film(path, values)

    def result_moved(self, old, new):
        """The folder of a result has another name now."""
        self.session.result_moved(old, new)

    def _locate(self, info, values):
        path, _ = ask_for_video(self, info, "")
        if path:
            self._bring_film(path, values, sure=True)

    def _bring_film(self, path, values, sure=False):
        session = self.session
        known = any(session.file_of(source_id) == path for source_id in session.project.sources)
        if session.project.sources and not known and not sure:
            self.notice.offer(tr("Add {basename} to this project?",
                                 basename=os.path.basename(path)),
                              (tr("Add"), lambda: self._bring_film(path, values, sure=True)))
            return
        with session.history.group(tr("Open result")):
            source_id = session.add_film(path)
            volume = session.add_volume(source_id, **values) if source_id and values else None
        if volume is not None:
            self.films.open(volume.id)
        if (source_id and not session.features(source_id).done.any()
                and not (preferences.get("analyse_new_films") and session.is_analysing())):
            self.notice.offer(_NOT_ANALYSED, (tr("Analyse"), self.analyse))

    def shows(self, path):
        """Whether the film at *path* is the one that is shown here."""
        found = self.session.file_of(self.session.source_id)
        return found is not None and os.path.realpath(found) == os.path.realpath(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        project = next((path for path in paths if path.endswith(store.SUFFIX)), None)
        if project is not None:
            self.open(project)
            return
        listed = [path for path in paths if path.lower().endswith(_LISTS)]
        for path in paths:
            if path not in listed:
                self.session.add_film(path)
        if listed:                      # after the drop, which must end first
            QTimer.singleShot(0, lambda: self.import_files(listed))

    # -- working ------------------------------------------------------------------------

    def analyse(self, motion=False, stretch=None):
        """Calculate the features; the cuts follow if there are none yet."""
        session, source_id = self.session, self.session.source_id
        if not source_id:
            self.tell(tr("Add a film first"))
            return
        if session.is_analysing():
            self.tell(tr("Something is being calculated already. It can be cancelled below"))
            return

        if self.notice.words.text() == _NOT_ANALYSED:       # it happens now
            self.notice.clear()
        session.analyse_with_cuts(source_id, motion, stretch)

    def listen(self):
        """Loudness, pitch and tones of the film, and show them in the timeline."""
        session, source_id = self.session, self.session.source_id
        if not source_id:
            self.tell(tr("Add a film first"))
        elif session.is_analysing():
            self.tell(tr("Something is being calculated already. It can be cancelled below"))
        else:
            session.listen(source_id, self.page.timeline.show_sound)

    def ask_find(self):
        """Ask what a program should look for in the film or in all of them."""
        session = self.session
        if not session.source_id:
            self.tell(tr("Add a film first"))
        elif not session.file_of(session.source_id):
            self.tell(tr("{title} isn't on this computer", title=session.source.title))
        else:
            self._open_dialog(FindDialog(session, self.explain, self))

    def find_shots(self, settings=None):
        if not self.session.source_id:
            self.tell(tr("Add a film first"))
        elif not self.session.features().done.any():
            self.tell(tr("Analyse the film first"))
        else:
            self.session.find_shots(self.session.source_id, settings)

    def open_item(self, item_id):
        """Go to a shot, section or measurement and look at the time around it."""
        item = self.session.project.find(item_id)
        if item is None or not hasattr(item, "start"):
            return
        self.session.select(item_id, go=True)
        around = max(4, (item.end - item.start) // 2)
        self.session.set_window(item.start - around, item.end + around)
        self.show_page(0)

    def open_section(self, section):
        if section.end > section.start:
            open_section(self.session, section)
        else:
            self.session.show_film(section.source)
        self.show_page(0)

    # -- what is remembered in the project ----------------------------------------------

    def state(self):
        session = self.session
        self._note_sizes()
        return {
            "page": self.pages.currentIndex(),
            # of this page for versions that know only one answer, and what was chosen on each
            "panels": self._beside(_NAMES[self.pages.currentIndex()]),
            "page_panels": {name: dict(panels) for name, panels in self._chosen.items()},
            "right": self._right.currentIndex(),
            "splitters": dict(self._sizes),
            "film": self.page.state(), "tables": self.tables.state(),
            "sections": self.sections.state(), "strips": self.strips.state(),
            "charts": self.charts.state(), "pictures": self.pictures.state(),
            "compare": self.groups.compare.state(),
            "curves": list(self.page.timeline.features),
            "source": session.source_id, "window": list(session.window),
            "fragment": list(session.fragment or ()),
            "cursor": [session.cursor.frame, session.cursor.x, session.cursor.y],
            "marks": list(session.marks) if session.marks else None,
            "selection": list(session.selection), "highlight": sorted(session.highlight),
            "track": session.track_id}

    def _restore(self, state):
        """Put everything back.  A part that can't be read leaves the others alone."""
        state = state if isinstance(state, dict) else {}
        for work in (self._restore_session, self._restore_views, self._restore_panels):
            try:
                work(state)
            except (TypeError, ValueError, KeyError, AttributeError, IndexError):
                logger.exception("A part of the view can't be restored")

    def _restore_session(self, state):
        session = self.session
        if state.get("source") in session.project.sources:
            session.show_film(state["source"])
        if state.get("track") in session.project.tracks:
            session.track_id = state["track"]
        if session.source is not None:
            if state.get("fragment"):
                session.set_window(*state["fragment"])      # so that W finds it again
            if state.get("window"):
                session.set_window(*state["window"])
            if state.get("cursor"):
                session.cursor.set(*state["cursor"])
            if state.get("marks"):
                start, end = map(int, state["marks"])
                if 0 <= start < end <= session.source.frame_count:
                    session.set_marks((start, end))
        session.set_highlight(entry for entry in state.get("highlight") or ()
                              if entry in session.project.groups)
        session.select(*map(str, state.get("selection") or ()))

    def _restore_views(self, state):
        curves = state.get("curves")
        if isinstance(curves, list):
            self.page.timeline.show_curves(
                [name for name in curves if name in MEASURES or name == TONES])
        self.page.restore(state.get("film") or {})
        self.tables.restore(state.get("tables") or {})
        self.sections.restore(state.get("sections") or {})
        self.strips.restore(state.get("strips") or {})
        self.charts.restore(state.get("charts") or {})
        self.pictures.restore(state.get("pictures") or {})
        self.groups.compare.restore(state.get("compare") or {})

    def _restore_panels(self, state):
        for name, splitter in self._splitters.items():
            sizes = (state.get("splitters") or {}).get(name)
            if sizes and len(sizes) == splitter.count():
                splitter.setSizes([int(size) for size in sizes])
        chosen, everywhere = state.get("page_panels"), state.get("panels")
        if not isinstance(chosen, dict):        # older projects had the same on every page
            chosen = dict.fromkeys(_BESIDE, everywhere) if everywhere else {}
        self._chosen = {name: {panel: bool(chosen[name].get(panel, True)) for panel in _PANELS}
                        for name in _BESIDE if isinstance(chosen.get(name), dict)}
        self._right.setCurrentIndex(int(state.get("right") or 0))
        page = int(state.get("page") or 0)
        self.show_page(page if 0 <= page < self.pages.count() else 0)
        self._place_panels()

    # -- the end ------------------------------------------------------------------------

    def shut(self):
        """The app closes, after :meth:`may_leave`: end all threads."""
        if self._unwanted:
            self.session.discard()
        self._clear_words.stop()
        self.session.close()
        ended = self.page.close_threads()
        ended = self.pictures.close_reader() and ended
        return self.sections.close_reader() and ended
