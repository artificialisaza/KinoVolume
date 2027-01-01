"""The settings of the app: what somebody chooses once, on six pages.

Everything counts at once; there is nothing to confirm.  The window only writes down what is
chosen and says so; ``ui/preferences_desk.py`` carries it out in the main window.
"""

import os

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QMessageBox, QPushButton, QScrollArea, QSlider, QStackedWidget, QVBoxLayout,
    QWidget,
)

from config import APP_NAME, APP_VERSION
from lab.features import local_folder
from processing import models
from ui.preview.video_recorder import PRORES, find_ffmpeg
from ui.results_list import readable_size
from ui.sidebar.quiet import quiet
from ui.widgets.allow import allow
from ui.widgets.short_label import ShortLabel
from utils import language, preferences, recent
from utils.captures import captures_dir
from utils.language import counted, tr

GENERAL, SAVING, VIEW, VIDEO, LAB, STORAGE = range(6)

_STYLE = """
QListWidget#pages { background: #252525; border: none; outline: 0; padding: 8px 6px; }
QListWidget#pages::item { padding: 8px 10px; border-radius: 4px; color: #d0d0d0; }
QListWidget#pages::item:hover { background: #2f2f2f; }
QListWidget#pages::item:selected { background: #703030; color: #ffffff; }
QLabel#head { color: #ffffff; font-size: 14px; font-weight: 600; }
QLabel#note { color: #999999; font-size: 12px; }
QWidget#models { background: transparent; }
QFrame#line { background: #333333; max-height: 1px; border: none; }
"""
_WIDE = 260         # of the lists in the second column

#: What the models are for that are fetched when they are needed
_PURPOSES = (
    (models.U2NET, tr("Cuts figures out of the frames (Cuboid Fill)")),
    (models.U2NETP, tr("Cuts figures out of the frames, faster")),
    (models.YAMNET, tr("Finds speech and music (Lab)")),
    (models.YOLOX, tr("Finds animals and vehicles (Lab)")),
)


class _Page(QWidget):
    """Headings, and rows with a name, a control and a few words below it."""

    def __init__(self):
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(22, 18, 22, 18)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)

    def head(self, text):
        at = self._grid.rowCount()
        if self._grid.count():
            line = QFrame()
            line.setObjectName("line")
            self._grid.setRowMinimumHeight(at, 12)
            self._grid.addWidget(line, at + 1, 0, 1, 2)
            self._grid.setRowMinimumHeight(at + 2, 8)
            at += 3
        label = QLabel(text)
        label.setObjectName("head")
        self._grid.addWidget(label, at, 0, 1, 2)

    def row(self, text, control, note=""):
        """*control* is a widget, or several side by side."""
        at = self._grid.rowCount()
        label = QLabel(text)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._grid.addWidget(label, at, 0)
        if isinstance(control, (list, tuple)):
            line = QHBoxLayout()
            line.setSpacing(6)
            for widget in control:
                line.addWidget(widget, isinstance(widget, ShortLabel))
            if not any(isinstance(widget, ShortLabel) for widget in control):
                line.addStretch()
            self._grid.addLayout(line, at, 1)
        elif isinstance(control, QComboBox):
            self._grid.addWidget(control, at, 1, Qt.AlignLeft)
            control.setAccessibleName(text.rstrip(":"))
        else:
            self._grid.addWidget(control, at, 1)
        return self.note(note) if note else None

    def note(self, text, wide=False):
        """A few words below a control, or *wide* across both columns."""
        label = QLabel(text)
        label.setObjectName("note")
        label.setWordWrap(True)
        self._grid.addWidget(label, self._grid.rowCount(), 0 if wide else 1, 1, 2 if wide else 1)
        return label

    def wide(self, widget):
        """Across both columns."""
        self._grid.addWidget(widget, self._grid.rowCount(), 0, 1, 2)

    def end(self):
        self._grid.setRowStretch(self._grid.rowCount(), 1)


class PreferencesWindow(QDialog):
    """*looks* gives ``(name, value)`` of what new volumes can begin with."""

    changed = Signal(str)               # the name of a preference
    output_folder_chosen = Signal(str)
    restart_wanted = Signal()
    logs_wanted = Signal()
    recent_cleared = Signal()

    def __init__(self, state, looks, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        self.setStyleSheet(_STYLE)
        self._state, self._looks = state, looks
        self._shown = []                # called to show what counts now
        self.pages = QListWidget()
        self.pages.setObjectName("pages")
        self.pages.setAccessibleName(tr("Pages of the settings"))
        self._stack = QStackedWidget()
        for name, build in (
                (tr("General"), self._general), (tr("Saving"), self._saving),
                (tr("3D View"), self._view), (tr("Video"), self._video),
                (tr("Lab"), self._lab), (tr("Storage"), self._storage)):
            page = _Page()
            build(page)
            page.end()
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(page)
            self.pages.addItem(name)
            self._stack.addWidget(area)
        self.pages.setFixedWidth(max(150, self.pages.sizeHintForColumn(0) + 40))
        self.pages.currentRowChanged.connect(self._stack.setCurrentIndex)
        self.pages.setCurrentRow(GENERAL)

        hint = QLabel(tr("What you choose here counts at once."))
        hint.setObjectName("note")
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        foot = QHBoxLayout()
        foot.setContentsMargins(16, 8, 16, 10)
        foot.addWidget(hint, 1)
        foot.addWidget(close)
        across = QHBoxLayout()
        across.setSpacing(0)
        across.addWidget(self.pages)
        across.addWidget(self._stack, 1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(across, 1)
        column.addLayout(foot)
        self.resize(820, min(760, self.screen().availableGeometry().height() - 60))
        self.refresh()

    # -- controls that know the name of a preference --------------------------------------

    def _choice(self, name, choices):
        """A list of ``(text, value)``."""
        box = QComboBox()
        box.setMinimumWidth(_WIDE)
        for text, value in choices:
            box.addItem(text, value)
        box.currentIndexChanged.connect(lambda _: self._put(name, box.currentData()))

        def show():
            with quiet(box):
                box.setCurrentIndex(max(0, box.findData(preferences.get(name))))
        self._shown.append(show)
        return box

    def _check(self, name, text):
        box = QCheckBox(text)
        box.toggled.connect(lambda on: self._put(name, on))

        def show():
            with quiet(box):
                box.setChecked(preferences.get(name))
        self._shown.append(show)
        return box

    def _button(self, text, work, tip=""):
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _=False: work())
        return button

    def _put(self, name, value):
        preferences.put(name, value)
        self.changed.emit(name)
        self.refresh()

    def refresh(self):
        """Show what counts now: some of it can be changed in the main window too."""
        for show in self._shown:
            show()

    def event(self, event):
        if event.type() in (QEvent.WindowActivate, QEvent.Show):
            self.refresh()
        return super().event(event)

    def open_page(self, page):
        self.pages.setCurrentRow(page)

    # -- pages ----------------------------------------------------------------------------

    def _general(self, page):
        # Named in both languages, so that nobody is lost in a foreign one
        page.head("Language · Idioma")
        self.language = self._choice(language.SETTING, (
            *((name, code) for code, name in language.LANGUAGES.items()),
            (tr("Like the computer"), "")))
        page.row(tr("Language:"), self.language)
        self._language_note = page.note(tr("The buttons, the messages and the guides."))
        self.restart = self._button(tr("Restart Now"), self.restart_wanted.emit)
        page.row("", [self.restart])
        self._shown.append(self._show_language)

        page.head(tr("When KinoVolume opens"))
        page.row(tr("It begins with:"), self._choice("at_start", (
            (tr("The start page"), preferences.START_PAGE),
            (tr("What was open the last time"), preferences.GO_ON))),
            tr("“What was open the last time” brings back the film, its settings and the results "
               "that you saved."))

        page.head(tr("All settings"))
        self.reset = self._button(tr("As at the Beginning"), self._reset)
        page.row("", [self.reset])
        page.note(tr("Puts back every page of this window, but for the language and the folders. "
                     "Your films, results, looks and presets stay as they are."))
        self._shown.append(lambda: allow(self.reset, not preferences.is_usual(),
                                         tr("Everything is as at the beginning")))
        page.head(APP_NAME)
        page.note(tr("Version {version}", version=APP_VERSION))

    def _show_language(self):
        chosen = preferences.get(language.SETTING)
        waiting = language.waiting(chosen)
        self.restart.setVisible(bool(waiting))
        self.restart.setText(language.said_in(waiting or language.language(), "Restart Now"))
        self._language_note.setText(
            language.said_in(waiting, "KinoVolume uses this language the next time that you "
                                      "open it") + "." if waiting
            else tr("The buttons, the messages and the guides."))

    def _saving(self, page):
        page.head(tr("Folders"))
        self.output = ShortLabel(least=120, cut=Qt.ElideMiddle)
        page.row(tr("Results:"), [self.output, self._button(tr("Choose…"), self._choose_output)],
                 tr("Every result gets a folder of its own in there."))
        self.captures = ShortLabel(least=120, cut=Qt.ElideMiddle)
        self.beside = self._button(tr("Beside the Results"),
                                   lambda: self._put("captures_folder", ""))
        page.row(tr("Pictures and videos:"), [
            self.captures, self.beside, self._button(tr("Choose…"), self._choose_captures)])
        self._captures_note = page.note("")
        self._shown.append(self._show_folders)

        page.head(tr("Results that you didn't save"))
        page.row(tr("What happens:"), self._choice("unsaved_results", (
            (tr("Ask when I close"), "close"), (tr("Ask before the next one"), "next"),
            (tr("Save every one"), "keep"))),
            tr("Those that you don't want go to the Trash."))

        page.head(tr("New files"))
        page.row(tr("Image format:"), self._choice(
            "image_format", (("PNG", "png"), ("TIFF", "tiff"))),
            tr("PNG is smaller. TIFF is what archives ask for."))
        page.row(tr("3D format:"), self._choice(
            "mesh_format", (("glTF/GLB", "glTF/GLB"), ("OBJ (Wavefront)", "OBJ (Wavefront)"))),
            tr("glTF is one file with its pictures inside. OBJ is older, with files beside it."))
        page.row(tr("Paper:"), self._choice(
            "paper", ((tr(name), name) for name in ("A4", "A3", "Letter", "Legal", "Tabloid"))),
            tr("For the paper box that can be cut out and folded."))
        page.row("", self._check("include_video_path", tr("Include video location in metadata")),
                 tr("So KinoVolume finds the film when you open a result again. The location can "
                    "contain your name: turn this off before you share a folder."))

    def _show_folders(self):
        own, place = preferences.get("captures_folder"), captures_dir(self._state.output_dir)
        self.output.setText(self._state.output_dir)
        self.output.setToolTip(self._state.output_dir)
        self.captures.setText(place)
        self.captures.setToolTip(place)
        self.beside.setVisible(bool(own))
        if own and own != place:
            note = tr("{folder} isn't there now, so they go beside the results.", folder=own)
        else:
            note = tr("What “Picture” and “Render Video…” save.")
        self._captures_note.setText(note)

    def _choose_output(self):
        folder = QFileDialog.getExistingDirectory(
            self, tr("Folder for results"), self._state.output_dir)
        if folder:
            self.output_folder_chosen.emit(folder)
            self.refresh()

    def _choose_captures(self):
        folder = QFileDialog.getExistingDirectory(
            self, tr("Folder for pictures and videos"), captures_dir(self._state.output_dir))
        if folder:
            self._put("captures_folder", folder)

    def _view(self, page):
        page.head(tr("A new volume"))
        self.look = self._choice("start_look", ())
        self._shown.insert(-1, self._offer_looks)
        page.row(tr("Look:"), self.look, tr(
            "“Keep colours and shape” takes opacity, what is visible and the shape of time from the "
            "volume before it. Your own looks are here too: save one at “Choose or Save…”, "
            "in the column beside the volume."))
        page.row("", self._check("same_look", tr("Same look for every volume")), tr(
            "Volumes that you open next are shown like the one before them. Otherwise each one "
            "comes back as you left it."))
        page.row(tr("Quality:"), self._choice("preview_quality", (
            (tr("Low (512)"), "Low"), (tr("Medium (1024)"), "Medium"),
            (tr("High (2048)"), "High"), (tr("Ultra (4096)"), "Ultra"), (tr("Full"), "Full"))),
            tr("The longer side of its pictures, in pixels. Lower is faster, higher is sharper."))
        amounts = [*preferences.memory_choices()]
        if preferences.get("fill_memory") not in amounts:
            amounts.append(preferences.get("fill_memory"))
        page.row(tr("Memory:"), self._choice("fill_memory", (
            (readable_size(amount * 1e6), amount) for amount in amounts)), tr(
            "For the frames inside a filled volume. More keeps them sharp when many are shown."))

        page.head(tr("Pictures of the 3D View"))
        page.row(tr("Size of a picture:"), self._choice("capture_size", (
            (tr("As on screen"), preferences.SCREEN),
            (tr("4K, 3840 pixels on the longer side"), preferences.LARGE))), tr(
            "For print, take the large one. It shows the same view with more detail, as far as "
            "the quality above allows."))

        page.head(tr("Mouse and trackpad"))
        self._speed_note = QLabel()
        self._speed_note.setFixedWidth(48)
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(25, 300)
        self.speed.setFixedWidth(_WIDE - 54)
        self.speed.setAccessibleName(tr("Zoom speed"))
        self.speed.valueChanged.connect(lambda value: self._put("zoom_speed", value / 100))
        self._shown.append(self._show_speed)
        page.row(tr("Zoom speed:"), [self.speed, self._speed_note])
        page.row("", self._check("invert_zoom", tr("Reverse zoom direction")))
        page.row("", self._check("scroll_zooms", tr("Two-finger scroll zooms")),
                 tr("Off: scrolling with two fingers turns the volume"))

    def _offer_looks(self):
        """Looks come and go in the 3D view."""
        with quiet(self.look):
            self.look.clear()
            for name, value in self._looks():
                self.look.addItem(name, value)

    def _show_speed(self):
        percent = round(preferences.get("zoom_speed") * 100)
        if not self.speed.isSliderDown():
            with quiet(self.speed):
                self.speed.setValue(percent)
        self._speed_note.setText(f"{percent} %")

    def _video(self, page):
        page.head(tr("Render video"))
        page.note(tr("The window begins with this. Each video can still have its own."), wide=True)
        sizes = ("Full HD, 1920 × 1080", "4K, 3840 × 2160", "Square, 1080 × 1080",
                 "Vertical, 1080 × 1920")
        page.row(tr("Size:"), self._choice(
            "video_size", ((tr(text), name)
                           for text, name in zip(sizes, preferences.VIDEO_SIZES))))
        page.row(tr("Speed:"), self._choice("video_rate", (
            (tr("{rate} pictures per second", rate=rate), rate)
            for rate in preferences.VIDEO_RATES)))
        kinds = [name for name in ("MP4 video", "PNG frames", "PNG frames, transparent background",
                                   PRORES) if name != PRORES or find_ffmpeg()]
        page.row(tr("File:"), self._choice("video_kind", ((tr(name), name) for name in kinds)),
                 tr("MP4 plays everywhere. PNG frames lose nothing and are for editing programs."))

    def _lab(self, page):
        page.head(tr("New films"))
        page.row("", self._check("analyse_new_films", tr("Analyse a film when it is added")), tr(
            "Brightness, colour and cuts, in the background. Otherwise you begin it yourself, "
            "with “Analyse”. Movement and sound are only calculated when you ask for them."))

    def _storage(self, page):
        page.head(tr("Models"))
        page.note(tr("Some things are found by a trained model. Small ones come with KinoVolume. "
                     "These are fetched once, after asking, and stay on this computer:"), wide=True)
        self._models = QWidget()
        self._models.setObjectName("models")
        self._models_grid = QGridLayout(self._models)
        self._models_grid.setContentsMargins(0, 4, 0, 4)
        self._models_grid.setColumnStretch(0, 1)
        page.wide(self._models)

        page.head(tr("Analyses of films"))
        self.kept = QLabel()
        self.forget = self._button(tr("Delete…"), self._delete_analyses)
        page.row(tr("Kept now:"), [self.kept, self.forget])
        page.note(tr("What the Lab calculated, so that a film opens at once the next time. Your "
                     "projects, marks and words aren't part of it, nor are the analyses beside "
                     "a project."))

        page.head(tr("Other files"))
        self.clear_recent = self._button(tr("Clear the List"), self._clear_recent)
        page.row(tr("Recent films and sessions:"), [self.clear_recent])
        page.row(tr("Records for finding errors:"), [
            self._button(tr("Open Log Folder"), self.logs_wanted.emit)])
        page.note(tr("Films, pictures and sound stay on this computer. KinoVolume only goes "
                     "online to fetch a model, and only when you say so."))
        self._shown.append(self._show_storage)

    # -- what lies on the disk ------------------------------------------------------------

    def _show_storage(self):
        while self._models_grid.count():
            self._models_grid.takeAt(0).widget().deleteLater()
        there = [(model, purpose) for model, purpose in _PURPOSES if models.is_fetched(model)]
        for at, (model, purpose) in enumerate(there):
            size = QLabel(readable_size(model.size))
            size.setObjectName("note")
            delete = self._button(tr("Delete…"), lambda model=model: self._delete_model(model))
            delete.setAccessibleName(tr("Delete {name}", name=model.name))
            self._models_grid.addWidget(QLabel(f"{model.name} — {purpose}"), at, 0)
            self._models_grid.addWidget(size, at, 1)
            self._models_grid.addWidget(delete, at, 2)
        if not there:
            self._models_grid.addWidget(QLabel(tr("None was fetched yet.")), 0, 0)

        files = _analyses()
        self.kept.setText(counted(
            len(files), "1 file, {size}", "{n} files, {size}",
            size=readable_size(sum(os.path.getsize(path) for path in files)))
            if files else tr("None is kept now."))
        self.forget.setVisible(bool(files))
        allow(self.clear_recent, recent.entries(), tr("The list is empty"))

    def sure(self, question, detail):
        """Whether something may be deleted."""
        box = QMessageBox(QMessageBox.Question, tr("Settings"), question, parent=self)
        box.setInformativeText(detail)
        delete = box.addButton(tr("Delete"), QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        return box.clickedButton() is delete

    def _delete_model(self, model):
        if self.sure(tr("Delete {name}?", name=model.name),
                     tr("It is fetched again when you use it, after asking.")):
            models.delete(model)
            self.refresh()

    def _delete_analyses(self):
        if not self.sure(tr("Delete the analyses of all films?"),
                         tr("The Lab calculates them again when you ask for them. That can take a "
                            "few minutes for a whole film.")):
            return
        for path in _analyses():
            try:
                os.remove(path)
            except OSError:
                pass            # it stays in the list
        self.refresh()

    def _clear_recent(self):
        recent.clear()
        self.recent_cleared.emit()
        self.refresh()

    def _reset(self):
        before = {name: preferences.get(name) for name in preferences.PREFERENCES}
        preferences.reset()
        for name, value in before.items():
            if preferences.get(name) != value:
                self.changed.emit(name)
        self.refresh()


def _analyses():
    """The files that the Lab keeps on this computer."""
    folder = local_folder()
    try:
        return [entry.path for entry in os.scandir(folder)
                if entry.name.endswith(".npz") and entry.is_file(follow_symlinks=False)]
    except OSError:
        return []
