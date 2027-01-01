"""Makes the still pictures of the README from the running app.

    python scripts/readme_pictures.py MAN_WITH_A_MOVIE_CAMERA.mp4 DESIGN_FOR_DREAMING.mp4 [NAME…]

Both films are in the public domain; see scripts/guide_pictures.py for where they are, and for
PICTURES_HOME, which keeps their analysis for the next run.  The other pictures are made of the
example film that comes with KinoVolume.  They go to docs/images/readme/.  With NAMEs only these
are made again.  Look at them before you commit them.
"""

import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.guide_pictures import HOME, ROOT, numbered, run, said, studied, until  # sets the home
from scripts.guide_pictures_app import OffScreen, make, volume_image, whole_window

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from processing.visible_parts import Show
from ui.preview import camera_math

OUT = os.path.join(ROOT, "docs", "images", "readme")
_FENCE = 486, 612                               # of the example film: a man on a fence
_CAR = 373                                      # seconds of Design for Dreaming
_GROUND, _LETTERS = "#1e1e1e", "#e8e0dc"


def keep(picture, name):
    """In all its colours, because those of the words have to be the same in every picture."""
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".png")
    picture.convertToFormat(QImage.Format_RGB32).save(path, None, 0)    # 0: as small as it gets
    print(f"{name}: {picture.width()} x {picture.height()}, {os.path.getsize(path) // 1024} KB", flush=True)


def row_of(pictures, names, wide, columns):
    """Pictures of one size beside each other, each with its name below."""
    high = round(wide * pictures[0].height() / pictures[0].width())
    gap, words = 10, 32
    rows = -(-len(pictures) // columns)
    page = QImage(columns * (wide + gap) - gap, rows * (high + words) + gap // 2,
                  QImage.Format_RGB32)
    page.fill(QColor(_GROUND))
    painter = QPainter(page)
    font = QFont()
    font.setPixelSize(16)
    painter.setFont(font)
    painter.setPen(QColor(_LETTERS))
    for number, (picture, name) in enumerate(zip(pictures, names, strict=True)):
        x, y = number % columns * (wide + gap), number // columns * (high + words)
        painter.drawImage(QRect(x, y, wide, high), picture.scaled(
            wide, high, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        painter.drawText(QRect(x, y + high, wide, words), Qt.AlignCenter, name)
    painter.end()
    return page


# -- a volume -----------------------------------------------------------------------------


def what_to_show(app, window):
    """The same volume with four choices of “Show”."""
    make(app, window, "Cuboid", {"cuboid_fill_mode": "Fill"}, _FENCE)
    view = window._preview_3d
    until(app, lambda: not view.fill_is_loading())
    view.set_planes(60, 1.0, True)
    view.camera.jump(camera_math.orbit(view.camera.goal(), 48, 18))
    pictures, names = [], []
    for what, least in (("", None), ("new", 0.4), ("still", None), ("bright", None)):
        show = Show.of(what) if what else Show()
        view.set_visible_parts(show if least is None else replace(show, least=least))
        run(app, 1)
        until(app, lambda: not view.fill_is_loading())
        run(app, 4)
        pictures.append(volume_image(view, 900, 640))
        names.append(view._visible_controls.what.currentText())
    keep(row_of(pictures, names, 480, 2), "what-stays-visible")


# -- the Lab ------------------------------------------------------------------------------


class LabPictures:
    """One method for each picture.  The project is the same in all of them."""

    def __init__(self, app, window, lab, films, themes):
        self.app, self.window, self.lab = app, window, lab
        self.camera, self.dream = films
        self.themes = themes
        self.session = lab.session
        self.fps = float(self.session.project.sources[self.dream].fps)

    def near(self, second, start, end):
        """The second film at one moment, with the part around it."""
        self.lab.show_page(0)
        self.session.show_film(self.dream)
        self.session.set_window(round(start * self.fps), round(end * self.fps))
        self.session.go_to(round(second * self.fps))
        run(self.app, 2.5)

    def one_film(self):
        self.near(_CAR, 355, 430)
        lab, page = self.lab, self.lab.page
        page.volume.canvas.fit()
        run(self.app, 1)
        picture = numbered(self.window, (
            (lab.films, 0.86, 0.66), (lab.tracks, 0.55, 0.62), (page.picture, 0.08, 0.14),
            (page.volume, 0.08, 0.14), (page.side, 0.06, 0.55), (page.timeline, 0.62, 0.42)))
        keep(picture, "lab-one-film")

    def tools(self):
        """The menu of the tools as it hangs from its button, with one of them in use."""
        self.near(_CAR, 355, 430)
        page = self.lab.page
        source = self.session.source
        box = {"frame": round(_CAR * self.fps), "x": round(0.26 * source.width),
               "y": round(0.32 * source.height), "width": round(0.54 * source.width),
               "height": round(0.44 * source.height)}
        made = self.session.measure("region", box, said("Red car"))
        page.tools.take("region")
        run(self.app, 1)
        picture = self.window.grab().toImage().convertToFormat(QImage.Format_RGB32)
        corner = page.tool_button.mapTo(self.window, QPoint(0, page.tool_button.height()))
        menu = page.tool_menu.grab()
        painter = QPainter(picture)
        painter.drawPixmap(corner, menu)
        painter.end()
        start = page.mapTo(self.window, QPoint(0, 0))
        keep(picture.copy(QRect(start, QPoint(
            self.window.width() - 1, corner.y() + menu.height() + 60))), "lab-tools")
        page.tools.take("select")
        self.session.history.delete(made.id)

    def films(self):
        self.lab.show_page(1)
        run(self.app, 1.5)
        keep(self.window.grab().toImage(), "lab-films")

    def sections(self):
        """Every machine of both films, as large as the picture allows."""
        self.lab.show_page(2)
        self.lab.bar.buttons["right"].setChecked(False)
        view = self.lab.sections
        machine = next(word.id for word in self.session.project.categories.values()
                       if word.name == said("Machine"))
        view.show_key(next(view.what.itemData(row) for row in range(view.what.count())
                           if machine in str(view.what.itemData(row))))
        camera = view.canvas.camera
        camera.look_from(replace(camera.look(), zoom=1.25, shift=(0.0, 0.0)))
        run(self.app, 7)
        keep(self.window.grab().toImage(), "lab-sections")

    def pictures(self):
        view = self._shots("middle", "brightness", True)
        keep(self.window.grab().toImage(), "lab-pictures")
        return view

    def kinds(self):
        """One shot as four kinds of picture."""
        pictures, names = [], []
        shot = next(shot for shot in self.session.project.in_source("shots", self.dream)
                    if shot.start <= _CAR * self.fps < shot.end)
        for kind in ("middle", "average", "difference", "movement"):
            view = self._shots(kind, "time", False, 320)
            canvas = view.canvas
            index = next(place for place, cell in enumerate(canvas.cells)
                         if cell.section.item == shot.id)
            canvas._show(index)
            run(self.app, 0.3)
            until(self.app, lambda: not view.loader.is_working())
            run(self.app, 0.3)
            made = canvas._found(canvas.wanted(index))[1]
            pictures.append(canvas._image(canvas.wanted(index), made, made.strongest()
                                          if kind == "movement" else canvas.scale_end()))
            names.append(view.kind.currentText())
        keep(row_of(pictures, names, 300, 4), "lab-kinds-of-pictures")

    def _shots(self, kind, measure, falling, size=150):
        self.lab.show_page(4)
        view = self.lab.pictures
        view.films.only(self.dream)
        view.show_key("shots")
        view.kind.setCurrentIndex(view.kind.findData(kind))
        view.sort.setCurrentIndex(view.sort.findData(measure))
        view.falling.setChecked(falling)
        view._on_sort()
        view.size.setValue(size)
        self.window.grab()
        until(self.app, lambda: not view.loader.is_working())
        run(self.app, 1)
        return view

    def charts(self):
        self.lab.show_page(3)
        self.lab.charts.show_kind("amounts", of=self.themes.id, measure="count")
        run(self.app, 1.5)
        keep(self.window.grab().toImage(), "lab-charts")


_LAB = {"lab-one-film": LabPictures.one_film, "lab-tools": LabPictures.tools,
        "lab-films": LabPictures.films, "lab-sections": LabPictures.sections,
        "lab-pictures": LabPictures.pictures, "lab-kinds-of-pictures": LabPictures.kinds,
        "lab-charts": LabPictures.charts}
_VOLUMES = {"what-stays-visible": what_to_show}


def main(first, second, *names):
    from ui.preview import preview_3d
    preview_3d.QtInteractor = OffScreen
    from ui.main_window import MainWindow
    from ui.tour import example_film

    from ui import appearance
    app = QApplication.instance() or QApplication([])
    appearance.dress(app)
    with open(os.path.join(ROOT, "resources", "styles", "theme.qss"), encoding="utf-8") as file:
        app.setStyleSheet(file.read())
    window = MainWindow()
    window.resize(1280, 860)
    window.state.output_dir = os.path.join(HOME, "KinoVolume")
    window.show()
    names = names or (*_VOLUMES, *_LAB)
    if set(names) & set(_LAB):
        lab = window.show_lab()
        run(app, 0.5)
        films, themes, _ = studied(app, lab, first, second)
        pictures = LabPictures(app, window, lab, films, themes)
        for name in names:
            if name in _LAB:
                _LAB[name](pictures)
    if set(names) & set(_VOLUMES):              # after the Lab, which takes the film that is open
        window.video_panel.open_path(example_film())
        for name in names:
            if name in _VOLUMES:
                _VOLUMES[name](app, window)
    sys.stdout.flush()
    os._exit(0)                                 # nothing here has to be kept


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
