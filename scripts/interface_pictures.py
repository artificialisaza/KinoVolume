"""Photographs every state of the interface, to judge it or to compare two versions of it.

    python scripts/interface_pictures.py FOLDER [FILM_FOR_THE_LAB.mp4]
    KINOVOLUME_LANGUAGE=es python scripts/interface_pictures.py FOLDER

The pictures go to FOLDER, one for each state: every mode, view, panel, menu and dialog.  Nothing
is checked, and the folders and settings of the user are left alone.
"""

import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.guide_pictures import HOME, ROOT, run, until  # first: sets the home
from scripts.guide_pictures_app import OffScreen, make, whole_window

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QToolButton

_SIZE = tuple(map(int, os.environ.get("SIZE", "1280x860").split("x")))
_SMALL = 1100, 750


class Atlas:
    """Names and numbers the pictures; a state that can't be reached is said, not fatal."""

    def __init__(self, app, folder):
        self.app, self.folder = app, folder
        os.makedirs(folder, exist_ok=True)

    def keep(self, picture, name):
        picture.save(os.path.join(self.folder, f"{name}.png"))
        print(name, flush=True)

    def shot(self, widget, name, seconds=0.3):
        run(self.app, seconds)
        self.keep(widget.grab().toImage(), name)

    def window(self, window, name, seconds=0.3):
        run(self.app, seconds)
        self.keep(whole_window(window), name)

    def state(self, work, *args):
        try:
            work(self, *args)
        except Exception:
            print("couldn't:", work.__name__)
            traceback.print_exc()
            if os.environ.get("STOP"):
                raise

    def menu(self, menu, name):
        """A menu as it opens, with its submenus beside it."""
        menu.aboutToShow.emit()
        run(self.app, 0.05)
        pictures = [menu.grab()]
        for action in menu.actions():
            if action.menu():
                action.menu().aboutToShow.emit()
                pictures.append(action.menu().grab())
        wide = sum(picture.width() + 8 for picture in pictures)
        high = max(picture.height() for picture in pictures)
        page = QImage(wide, high, QImage.Format_RGB32)
        page.fill(QColor("#101010"))
        painter, x = QPainter(page), 0
        for picture in pictures:
            painter.drawPixmap(x, 0, picture)
            x += picture.width() + 8
        painter.end()
        self.keep(page, name)


def start(atlas, window):
    atlas.window(window, "01-start")
    menus(atlas, window, "02")


def menus(atlas, window, number):
    for action in window.menuBar().actions():
        atlas.menu(action.menu(), f"{number}-menu-{action.text().replace('&', '').lower()}")
    atlas.menu(window.top_bar.export.menu(), f"{number}-menu-export")


def sidebars(atlas, window):
    """The settings of every mode, as they stand in the window and in full length."""
    for number, kind in enumerate(window.mode_selector.tiles):
        window.mode_selector.choose(kind)
        atlas.window(window, f"1{number}-{kind}")
        area = window._sidebar_scroll
        height = area.height()
        inside = area.widget()
        size = inside.size()
        inside.resize(area.viewport().width(), inside.sizeHint().height())
        atlas.shot(inside, f"1{number}-{kind}-long")
        inside.resize(size)
        assert area.height() == height


def presets(atlas, window):
    window.mode_selector.choose("Cuboid")
    atlas.menu(window.settings_desk.menu, "18-menu-presets")


def volumes(atlas, window):
    for number, (name, mode, settings) in enumerate((
            ("fill", "Cuboid", {"cuboid_fill_mode": "Fill"}),
            ("void", "Cuboid", {"cuboid_fill_mode": "Void"}),
            ("cylinder", "Cylinder", None), ("rings", "Rings", None), ("slice", "Slice", None),
            ("slit-scan", "Slit-scan", None),
            ("slit-tear", "Slit-tear", {
                "slittear_lines": [[(150, 130), (240, 190), (330, 120)]],
                "slittear_line_width": 2}))):
        make(atlas.app, window, mode, settings)
        view = window._preview_3d
        until(atlas.app, lambda: view is None or not view.fill_is_loading())
        atlas.window(window, f"2{number}-made-{name}")
        for which, button in (("2d", window._btn_2d), ("3d", window._btn_3d),
                              ("mask", window._btn_mask)):
            if button.isVisible() and button.isEnabled():
                button.click()
                atlas.window(window, f"2{number}-made-{name}-{which}", 0.8)
                if (name, which) == ("slice", "2d"):
                    menus(atlas, window, "28")


def panels(atlas, window):
    """Everything that opens over or under the volume."""
    make(atlas.app, window, "Cuboid", {"cuboid_fill_mode": "Fill"})
    view = window._preview_3d
    window._btn_3d.click()
    until(atlas.app, lambda: not view.fill_is_loading())
    for name, switch in (("spin", view.set_spinning),
                         ("clip", view.set_clipping), ("sound", view.set_sounding),
                         ("scan", view.set_scanning), ("moves", view.set_moves),
                         ("record", view.set_recording)):
        switch(True)
        atlas.window(window, f"30-panel-{name}", 0.6)
        switch(False)
    menus(atlas, window, "29")
    from export.time_shape import TimeShape
    from processing.visible_parts import Show
    view.set_visible_parts(Show.of("bright"))
    view.set_time_shape(TimeShape.of("arc"))
    atlas.window(window, "31-panel-bent-bright", 0.8)
    view.set_visible_parts(Show())
    view.set_time_shape(TimeShape())
    window.look_desk.fill_menu()
    atlas.menu(window.look_desk.menu, "32-menu-looks")
    atlas.menu(view.column.background_menu, "33-menu-background")
    atlas.menu(view.bar.buttons["views"].menu(), "34-menu-views")
    view.do("look")
    atlas.window(window, "35-column-folded", 0.6)
    view.do("look")
    for section in (view.column.look, view.column.time):
        section.set_open(False)
    view.column.about.set_open(True)
    atlas.window(window, "36-column-sections-folded", 0.6)


def lists(atlas, window):
    window._btn_results.open()
    run(atlas.app, 0.3)
    atlas.shot(window._btn_results.popup, "40-results")
    window._btn_results.popup.close()
    window._btn_mask.click()
    window.mode_selector.choose("Cylinder")
    window.queue_desk.add_current()
    atlas.window(window, "41-queue")
    button = window.queue_desk.button
    button.open()
    atlas.shot(button.popup, "41-queue-list")
    button.popup.close()
    until(atlas.app, lambda: not window.is_generating(), 120)


def settings(atlas, window):
    dialog = window.preferences_desk.open()
    for page in range(dialog.pages.count()):
        dialog.open_page(page)
        atlas.shot(dialog, f"50-settings-{page}")
    dialog.close()


def small(atlas, window):
    window.resize(*_SMALL)
    window._btn_mask.click()
    window.mode_selector.choose("Cuboid")
    atlas.window(window, "60-small-mask", 0.6)
    window._btn_3d.click()
    atlas.window(window, "61-small-3d", 0.6)
    window.resize(*_SIZE)
    window._btn_mask.click()


def lab(atlas, window, film):
    """The pages of the Lab with something in them."""
    from lab import coding
    from lab.model import Annotation
    window._btn_lab.click()
    run(atlas.app, 0.5)
    space = window._lab
    atlas.window(window, "70-lab-empty")
    session, history = space.session, space.session.history
    made = session.add_film(film)
    session.show_film(made)
    atlas.window(window, "71-lab-new-film", 1)
    space.analyse()
    until(atlas.app, lambda: not session.is_analysing(), 1200)
    track = coding.add_track(history, "Themes")
    words = [coding.add_category(history, track.id, word) for word in ("Car", "Machine", "Face")]
    shots = session.project.in_source("shots", made)
    history.add(*(Annotation(source=made, track=track.id, category=words[number % 3].id,
                             start=shot.start, end=shot.end)
                  for number, shot in enumerate(shots[:40:2])), text="Words")
    for page, name in ((0, "one-film"), (1, "films"), (2, "sections"), (4, "pictures"),
                       (3, "charts")):
        space.show_page(page)
        atlas.window(window, f"72-lab-{name}", 2.5)
    space.show_page(0)
    for name, (button, _) in space._panels.items():
        button.setChecked(False)
    atlas.window(window, "73-lab-bare", 1)
    for name, (button, _) in space._panels.items():
        button.setChecked(True)
    for number, button in enumerate(space.findChildren(QToolButton)):
        if button.menu() is not None and button.isVisible():
            atlas.menu(button.menu(), f"74-lab-menu-{number}-{button.text().lower()}")
    window.resize(*_SMALL)
    atlas.window(window, "75-lab-small", 1)
    window.resize(1600, 1000)
    atlas.window(window, "76-lab-large", 1)
    window.resize(*_SIZE)


def main(folder, film=None):
    from ui.preview import preview_3d
    preview_3d.QtInteractor = OffScreen
    from ui import appearance
    from ui.main_window import MainWindow
    from ui.tour import example_film

    app = QApplication.instance() or QApplication([])
    appearance.dress(app)
    with open(os.path.join(ROOT, "resources", "styles", "theme.qss"), encoding="utf-8") as file:
        app.setStyleSheet(file.read())
    window = MainWindow()
    window.resize(*_SIZE)
    window.state.output_dir = os.path.join(HOME, "KinoVolume")
    window.show()
    atlas = Atlas(app, folder)
    wanted = os.environ.get("ONLY", "").split()
    atlas.state(start, window)
    window.video_panel.open_path(example_film())
    window.frame_scrubber.go_to(199)
    window.frame_scrubber.mark_out()
    window.frame_scrubber.go_to(70)
    run(app, 1)
    for work in (sidebars, presets, volumes, panels, lists, settings, small):
        if not wanted or work.__name__ in wanted:
            atlas.state(work, window)
    if not wanted or "lab" in wanted:
        atlas.state(lab, window, film or example_film())
    os._exit(0)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:])
