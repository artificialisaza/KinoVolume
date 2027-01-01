"""Makes the moving pictures of the README from the running app.

    python scripts/readme_movies.py [NAME…]

It uses the example film that comes with KinoVolume.  They go to docs/images/readme/ as GIFs that
repeat.  With NAMEs only these are made again.  Look at them before you commit them.
"""

import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.guide_pictures import HOME, ROOT, run, until       # first: sets the home
from scripts.guide_pictures_app import OffScreen, make

from PIL import Image
from PySide6.QtWidgets import QApplication

from export.time_shape import TimeShape
from processing.visible_parts import Show
from ui.preview import camera_math, move_presets

OUT = os.path.join(ROOT, "docs", "images", "readme")
SIZE = 600, 400
FPS = 10
WINGS, SKIRT, FENCE = (0, 199), (364, 480), (486, 612)       # of the example film


def film(view, name, seconds, closer=1.0):
    """The pictures of a ready-made move, as the app renders a video of it.

    *closer* leaves out some of the empty ground around the volume.
    """
    wide, high = (round(closer * side) for side in SIZE)
    left, top = (wide - SIZE[0]) // 2, (high - SIZE[1]) // 2
    director = view.director
    director.aspect = SIZE[0] / SIZE[1]
    move = move_presets.make(name, view.moves_panel.scene()).stretched(seconds)
    director.begin(move)
    director.start_pictures()
    try:
        for t in move.times(FPS):
            director.show(t, draw=False)
            yield director.take((wide, high))[top:top + SIZE[1], left:left + SIZE[0]]
    finally:
        director.end_pictures()
        director.release()
        director.aspect = None


def write(pictures, name, colours=48):
    """A GIF with one palette for all its pictures, so that nothing flickers."""
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".gif")
    pictures = [Image.fromarray(picture[:, :, :3]) for picture in pictures]
    wide, high = pictures[0].size
    some = pictures[::max(1, len(pictures) // 12)]
    page = Image.new("RGB", (wide, high * len(some)))
    for row, picture in enumerate(some):
        page.paste(picture, (0, row * high))
    palette = page.quantize(colours, Image.Quantize.MEDIANCUT)
    first, *others = [picture.quantize(palette=palette, dither=Image.Dither.NONE)
                      for picture in pictures]
    first.save(path, save_all=True, append_images=others, duration=round(1000 / FPS), loop=0,
               optimize=True)
    print(f"{name}: {len(pictures)} pictures, {os.path.getsize(path) / 1e6:.1f} MB", flush=True)


def look_from(app, view, turn, height):
    view.show_view("front")
    run(app, 0.6)
    view.camera.jump(camera_math.orbit(view.camera.goal(), turn, height))
    view.show_view("fit")
    run(app, 0.6)


def show(app, view, what, **values):
    """Choose the visible parts, and wait until each frame has them."""
    view.set_visible_parts(replace(Show.of(what), **values))
    view.update_planes()
    run(app, 1)
    until(app, lambda: not view.fill_is_loading())
    run(app, 4)


def bend(app, view, count):
    """Straight time rolls up into an arc, then into a snail."""
    show(app, view, "bright")
    view.set_planes(count, 1.0, True)

    def pictures():
        for kind, amount, turn, height in (("arc", 270, 25, 40), ("snail", 720, 15, 50)):
            view.set_time_shape(replace(TimeShape.of(kind), amount=amount))
            look_from(app, view, turn, height)
            yield from film(view, "Roll up", 4, 1.35)
    write(pictures(), "time-bends")
    view.set_time_shape(TimeShape())


def scan(app, view, count):
    """One whole frame goes through, and leaves the dancer behind."""
    show(app, view, "bright", least=0.45)
    view.set_scanning(True)
    view.scan.update_look(mode="Build")
    look_from(app, view, 52, 16)
    write(film(view, "Scan through", 5, 1.3), "scan")
    view.set_scanning(False)


def moving(app, view, count):
    """Whole frames melt down to the man who moves."""
    show(app, view, "new", least=0.4)
    look_from(app, view, 48, 18)
    write(film(view, "Dissolve", 5, 1.3), "only-what-moves")


def fly(app, view, count):
    """Into the film, from the first frame to the last."""
    show(app, view, "new", least=0.4)
    view.set_planes(count, 3.0, False)
    run(app, 2)
    write(film(view, "Fly through time", 6), "fly-through-time")
    view.set_planes(count, 1.0, True)


MOVIES = {"time-bends": (WINGS, bend), "scan": (SKIRT, scan),
          "only-what-moves": (FENCE, moving), "fly-through-time": (FENCE, fly)}


def main(*names):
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
    now = None
    for name in names or MOVIES:
        frames, movie = MOVIES[name]
        if frames != now:
            now = frames
            scrubber = window.frame_scrubber
            scrubber.go_to(frames[1])
            scrubber.mark_out()
            scrubber.go_to(frames[0])
            scrubber.mark_in()
            make(app, window, "Cuboid", {"cuboid_fill_mode": "Fill"}, frames)
            until(app, lambda: not window._preview_3d.fill_is_loading())
        movie(app, window._preview_3d, frames[1] - frames[0] + 1)
    sys.stdout.flush()
    os._exit(0)                                 # nothing here has to be kept


if __name__ == "__main__":
    main(*sys.argv[1:])
