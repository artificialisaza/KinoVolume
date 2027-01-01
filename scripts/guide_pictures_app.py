"""Makes the pictures of the guide to the whole app, from the running app.

    python scripts/guide_pictures_app.py DESIGN_FOR_DREAMING.mp4
    KINOVOLUME_LANGUAGE=es python scripts/guide_pictures_app.py …     # for the Spanish guide

It uses the example film that comes with KinoVolume.  That one is silent, so the picture of the
sound needs another (archive.org: Designfo1956, in the public domain); without it that picture
stays as it was.  Run it again when the window looks different, and look at the pictures before
you commit them.
"""

import math
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.guide_pictures import HOME, ROOT, numbered, run, said, save, until  # first: sets the home

import pyvista as pv
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from export.time_shape import KINDS, TimeShape
from processing.visible_parts import Show
from ui.preview import camera_math
from utils.language import tr

_DANCE = (0, 199)
_CARS = (4000, 4600)                            # of the film with sound
_TILE = 420, 300
_FLAT = "The film", "Rings", "Slice", "Slit-scan", "Slit-tear"
#: kind of line, how much, where to look from (turn, height)
_SHAPES = (("arc", 270, 20, 40), ("twist", 180, 55, 15), ("stairs", 720, 30, 22),
           ("snail", 720, 10, 55), ("wave", 55, 35, 45), ("path", 100, 30, 50))


class OffScreen(pv.Plotter):
    """Draws the volume without a window."""

    def __init__(self, parent=None, **_kwargs):
        super().__init__(off_screen=True, window_size=(800, 600))
        self.interactor = QWidget(parent)


def volume_image(view, wide=None, high=None):
    """What the 3D view shows, as large as its place in the window or as asked for."""
    place = view.plotter.interactor
    view.plotter.window_size = [wide or place.width(), high or place.height()]
    view.plotter.render()
    return pixels(view.plotter.screenshot(None, return_img=True))


def pixels(array):
    array = array[:, :, :3].copy()
    return QImage(array.data, array.shape[1], array.shape[0], 3 * array.shape[1],
                  QImage.Format_RGB888).copy()


def whole_window(window, places=()):
    """The window with the volume in it; without a screen the two are drawn apart."""
    picture = numbered(window, ())
    view = window._preview_3d
    if window.current_view() == "3d":
        painter = QPainter(picture)
        here = view.plotter.interactor
        painter.drawImage(here.mapTo(window, QPoint(0, 0)), volume_image(view))
        painter.end()
    return picture


def tile(picture, name):
    """A picture on dark ground with its name below."""
    wide, high = _TILE
    result = QImage(wide, high + 34, QImage.Format_RGB32)
    ground = picture.pixelColor(2, 2)
    result.fill(ground if name not in _FLAT else QColor("#1e1e1e"))
    small = picture.scaled(wide - 24, high - 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter = QPainter(result)
    painter.drawImage((wide - small.width()) // 2, 12 + (high - 24 - small.height()) // 2, small)
    font = QFont()
    font.setPixelSize(17)
    painter.setFont(font)
    painter.setPen(QColor("#e8e0dc"))
    painter.drawText(QRect(0, high - 4, wide, 30), Qt.AlignCenter, said(tr(name)))
    painter.end()
    return result


def page_of(tiles, name, columns=3):
    """Saves a page with so many tiles in each row."""
    wide, high = tiles[0].width(), tiles[0].height()
    rows = math.ceil(len(tiles) / columns)
    page = QImage(columns * (wide + 10) - 10, rows * (high + 10) - 10, QImage.Format_RGB32)
    page.fill(QColor("#101010"))
    painter = QPainter(page)
    for number, picture in enumerate(tiles):
        painter.drawImage(number % columns * (wide + 10), number // columns * (high + 10), picture)
    painter.end()
    save(page, name)


def shapes(app, view):
    """The same volume along six lines of time."""
    start, planes, tiles = view.camera.goal(), view.planes(), []
    view.set_planes(_DANCE[1] - _DANCE[0] + 1, 1.0, True)
    for kind, amount, turn, height in _SHAPES:
        view.set_time_shape(replace(TimeShape.of(kind), amount=amount))
        view.show_view("front")
        run(app, 1)
        view.camera.jump(camera_math.orbit(view.camera.goal(), turn, height))
        view.show_view("fit")
        run(app, 1)
        view.camera.zoom_by(1.35)
        run(app, 1)
        tiles.append(tile(volume_image(view, 1000, 700), KINDS[kind].text))
    page_of(tiles, "shapes")
    view.set_time_shape(TimeShape())
    view.set_planes(*planes)
    view.camera.jump(start)
    run(app, 1)


def middle(window):
    """The part of the window with the volume."""
    return whole_window(window).copy(QRect(
        window.preview_stack.mapTo(window, QPoint(0, 0)), window.preview_stack.size()))


def sound(app, window, film):
    """The tones of a film beside its volume."""
    view = window._preview_3d
    window.video_panel.open_path(film)
    for frame, mark in ((_CARS[1], "mark_out"), (_CARS[0], "mark_in")):
        window.frame_scrubber.go_to(frame)
        getattr(window.frame_scrubber, mark)()
    make(app, window, "Cuboid", {"cuboid_fill_mode": "Fill"}, _CARS)
    until(app, lambda: not view.fill_is_loading())
    view.set_visible_parts(Show())
    view.set_sounding(True)
    until(app, lambda: view.sound.is_ready())
    view.show_view("fit")
    run(app, 1)
    save(middle(window), "sound")
    view.set_sounding(False)


def settings_window(app, window):
    """The window with the settings of the app."""
    from ui.preferences_window import VIEW
    dialog = window.preferences_desk.open()
    dialog.open_page(VIEW)
    run(app, 0.3)
    save(dialog.grab().toImage(), "settings")
    dialog.close()


def make(app, window, mode, settings=None, frames=_DANCE):
    window.mode_selector.choose(mode)
    if settings:
        window.settings_desk.show({"version": 1, "mode": mode, "size": [480, 360],
                                   "range": {"start": frames[0], "end": frames[1], "skip": 1},
                                   "settings": settings})
    before = window._last_result
    window._on_generate()
    until(app, lambda: not window.is_generating() and window._last_result is not before)
    until(app, lambda: not window.exports.is_busy())
    run(app, 0.8)
    return window._last_result


def main(with_sound=None):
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
    window.resize(1280, 860)
    window.state.output_dir = os.path.join(HOME, "KinoVolume")
    window.show()
    window.video_panel.open_path(example_film())
    window.frame_scrubber.go_to(_DANCE[1])
    window.frame_scrubber.mark_out()
    window.frame_scrubber.go_to(70)
    run(app, 1)
    tiles = [tile(pixels(window.state.video_source.get_frame(70)), "The film")]
    make(app, window, "Cuboid", {"cuboid_fill_mode": "Void", "cuboid_border_left": 150,
                                 "cuboid_border_right": 110, "cuboid_border_top": 60,
                                 "cuboid_border_bottom": 40})
    view = window._preview_3d                   # not there before the first volume
    view.camera.jump(camera_math.orbit(view.camera.goal(), 50, 18))
    run(app, 1)
    tiles.append(tile(volume_image(view, 1000, 700), "Cuboid Void"))
    make(app, window, "Cuboid", {"cuboid_fill_mode": "Fill"})
    until(app, lambda: not view.fill_is_loading())
    view.set_visible_parts(Show.of("bright"))
    run(app, 1)
    view.camera.jump(camera_math.orbit(view.camera.goal(), 62, 14))
    run(app, 1)
    save(middle(window), "volume")
    tiles.append(tile(volume_image(view, 1000, 700), "Cuboid Fill"))
    shapes(app, view)
    make(app, window, "Cylinder", {"cylinder_center_x": 240, "cylinder_center_y": 190,
                                   "cylinder_radius": 130})
    view.camera.jump(camera_math.orbit(view.camera.goal(), 50, 12))
    tiles.append(tile(volume_image(view, 1000, 700), "Cylinder"))
    for mode, settings, key in (
            ("Rings", {"rings_center_x": 240, "rings_center_y": 190}, "output_path"),
            ("Slice", {"slit_orientation": "Vertical", "slit_width": 2, "slit_position": 240,
                       "orthogonal_enabled": False}, "output_path"),
            ("Slit-scan", {}, "output_path"),
            ("Slit-tear", {"slittear_lines": [[(150, 130), (240, 190), (330, 120)]],
                           "slittear_line_width": 2}, "output_path")):
        result = make(app, window, mode, settings)
        path = result.get(key) or next(value for value in result.values() if isinstance(
            value, str) and value.endswith((".png", ".tiff")))
        tiles.append(tile(QImage(path), mode))
    page_of(tiles, "modes", 4)

    scrubber = window.frame_scrubber
    make(app, window, "Cuboid", {"cuboid_fill_mode": "Fill"})
    window._btn_mask.click()
    scrubber.go_to(70)
    run(app, 1)
    save(numbered(window, (
        (window.video_panel, 0.93, 0.5), (window.mode_selector, 0.5, 0.5),
        (window.generate_panel.generate_btn, 0.12, 0.5), (window._btn_lab, 1.05, 0.05),
        (window.preview_stack, 0.06, 0.08), (scrubber.slider, 0.62, 0.5),
        (scrubber.transport, 0.93, 0.2))), "window")
    settings_window(app, window)
    if with_sound:
        sound(app, window, with_sound)
    sys.stdout.flush()
    os._exit(0)                                 # nothing here has to be kept


if __name__ == "__main__":
    main(*sys.argv[1:2])
