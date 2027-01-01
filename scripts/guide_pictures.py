"""Makes the pictures of the guide from the running Lab.

    python scripts/guide_pictures.py MAN_WITH_A_MOVIE_CAMERA.mp4 DESIGN_FOR_DREAMING.mp4
    KINOVOLUME_LANGUAGE=es python scripts/guide_pictures.py …     # the same for the Spanish guide

Both films are in the public domain (archive.org: ChelovekskinoapparatomManWithAMovieCamera and
Designfo1956).  Of the first, only 5:50 to 16:20 is used.  Run it again when the Lab looks
different, and look at the pictures before you commit them.  PICTURES_HOME=FOLDER keeps the
analysis of the films there, so that the next run is much quicker.
"""

import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HOME = os.environ.get("PICTURES_HOME") or tempfile.mkdtemp()
if os.path.exists(HOME) and os.path.samefile(HOME, os.path.expanduser("~")):
    sys.exit("PICTURES_HOME has to be a folder of its own")
os.makedirs(HOME, exist_ok=True)
for left in (".kinovolume_autosave", "KinoVolume"):     # else the app asks about the last run
    shutil.rmtree(os.path.join(HOME, left), ignore_errors=True)
if os.path.exists(os.path.join(HOME, ".kinovolume_settings.json")):
    os.remove(os.path.join(HOME, ".kinovolume_settings.json"))
os.environ["HOME"] = HOME                       # the settings of the user stay as they are
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from utils import language

language.use(os.environ.get("KINOVOLUME_LANGUAGE", "en"))       # before the interface loads
OUT = os.path.join(ROOT, "resources", "guide", "pictures",
                   *([] if language.language() == "en" else [language.language()]))
os.makedirs(OUT, exist_ok=True)

import cv2
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from lab import coding
from lab.model import Annotation

_BEGIN, _END = 350, 980                         # seconds of the first film
#: word -> seconds in the excerpt and in the second film; the shot there gets the word
WORDS = {
    "Car": ((70,), (130, 143, 183, 362, 372, 385, 393, 403, 412, 423)),
    "Machine": ((50, 90, 589,), (242, 292)),
    "Face": ((10,), (302, 325, 492, 502, 541)),
    "Rails and roads": ((190, 212, 230, 410), (512, 522, 551)),
    "Street": ((470, 490), ()),
}
SEQUENCES = {"Waking up": ((10, 48), (5, 62)), "The city begins": ((420, 560), ()),
             "The show": ((), (100, 205)), "The kitchen": ((), (208, 305)),
             "The road": ((184, 240), (478, 556))}
#: the same words in the other guides
_SAID = {"es": {
    "Car": "Carro", "Machine": "Máquina", "Face": "Rostro", "Rails and roads": "Rieles y caminos",
    "Street": "Calle", "Waking up": "Despertar", "The city begins": "La ciudad empieza",
    "The show": "El espectáculo", "The kitchen": "La cocina", "The road": "La carretera",
    "Themes": "Temas", "Sequences": "Secuencias",
    "The film": "La película",
    "Man with a Movie Camera (part)": "El hombre de la cámara (parte)"}}


def said(text):
    return _SAID.get(language.language(), {}).get(text, text)


def excerpt(path, folder):
    """The part of the film that is used, as a file of its own."""
    film = cv2.VideoCapture(path)
    fps, size = film.get(cv2.CAP_PROP_FPS), (int(film.get(3)), int(film.get(4)))
    target = os.path.join(folder, "Man with a Movie Camera.mp4")
    if os.path.exists(target):                  # from the run before
        return target
    unfinished = target + ".part.mp4"
    writer = cv2.VideoWriter(unfinished, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    film.set(cv2.CAP_PROP_POS_MSEC, 1000 * _BEGIN)
    for _ in range(round((_END - _BEGIN) * fps)):
        ok, picture = film.read()
        if not ok:
            break
        writer.write(picture)
    writer.release()
    os.replace(unfinished, target)
    return target


def run(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def until(app, done, limit=600):
    end = time.monotonic() + limit
    while not done():
        run(app, 0.05)
        assert time.monotonic() < end, "waited too long"


def numbered(window, places):
    """A picture of the window with a number at each of *places*: ``(widget, dx, dy)``."""
    picture = window.grab().toImage().convertToFormat(QImage.Format_RGB32)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.Antialiasing)
    font = QFont()
    font.setPixelSize(17)
    font.setBold(True)
    painter.setFont(font)
    for number, (widget, dx, dy) in enumerate(places, 1):
        middle = widget.mapTo(window, QPoint(0, 0)) + QPoint(
            round(widget.width() * dx), round(widget.height() * dy))
        box = QRect(0, 0, 30, 30)
        box.moveCenter(middle)
        painter.setPen(QColor("#ffffff"))
        painter.setBrush(QColor("#a03030"))
        painter.drawEllipse(box)
        painter.drawText(box, Qt.AlignCenter, str(number))
    painter.end()
    return picture


def save(picture, name):
    path = os.path.join(OUT, f"{name}.png")
    picture.save(path)
    image = cv2.imread(path)                    # smaller: few colours are needed
    cv2.imwrite(path, image, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    print(path, os.path.getsize(path) // 1024, "KB", image.shape[1], "x", image.shape[0])


def studied(app, lab, first, second):
    """Both films in the Lab, analysed, with words on them: the films and the two tracks."""
    named = os.path.join(HOME, "Design for Dreaming.mp4")
    if not os.path.lexists(named):
        os.symlink(os.path.abspath(second), named)
    session, history = lab.session, lab.session.history
    films = [session.add_film(path) for path in (excerpt(first, HOME), named)]
    for film, title, director, year in zip(
            films, ("Man with a Movie Camera (part)", "Design for Dreaming"),
            ("Dziga Vertov", "William Beaudine"), (1929, 1956)):
        history.change(film, label=said(title), director=director, year=year)
        session.show_film(film)
        lab.analyse()
        until(app, lambda: not session.is_analysing())
    themes = coding.add_track(history, said("Themes"))
    parts = coding.add_track(history, said("Sequences"))
    items = []
    for track, entries in ((themes, WORDS), (parts, SEQUENCES)):
        for name, places in entries.items():
            word = coding.add_category(history, track.id, said(name))
            for film, found in zip(films, places):
                fps = float(session.project.sources[film].fps)
                spans = [tuple(round(entry * fps) for entry in found)] if (
                    track is parts and found) else [] if track is parts else [
                    (shot.start, shot.end) for second in found
                    for shot in session.project.in_source("shots", film)
                    if shot.start <= second * fps < shot.end]
                items += [Annotation(source=film, track=track.id, category=word.id, start=start,
                                     end=end) for start, end in dict.fromkeys(spans)]
    history.add(*items, text="Words")
    return films, themes, parts


def main(first, second):
    from ui.lab.on_volume import FIT
    from ui.lab.workspace import LabWorkspace
    from ui import appearance
    app = QApplication([])
    appearance.dress(app)
    with open(os.path.join(ROOT, "resources", "styles", "theme.qss"), encoding="utf-8") as file:
        app.setStyleSheet(file.read())
    lab = LabWorkspace()
    lab.resize(1280, 860)
    lab.show()
    session = lab.session
    films, themes, parts = studied(app, lab, first, second)

    session.show_film(films[1])
    fps = float(session.source.fps)
    session.set_window(round(355 * fps), round(430 * fps))
    session.go_to(round(373 * fps))
    run(app, 2.5)
    lab.page.volume.canvas.fit()
    run(app, 1)
    page = lab.page
    page.splitters["film"].setSizes([430, 210])
    lab._middle.setSizes([660, 130])
    run(app, 0.5)
    save(numbered(lab, ((lab.films, 0.86, 0.35), (lab.tracks, 0.55, 0.62), (page.picture, 0.08, 0.1),
                        (page.volume, 0.08, 0.1), (page.stretch, 0.96, 0.5),
                        (page.timeline, 0.6, 0.5), (lab.tables, 0.6, 0.75))), "one-film")
    session.toggle_whole()
    lab._right.hide()
    lab.tables.hide()
    page.splitters["film"].setSizes([330, 330])
    run(app, 0.5)
    corner = page.stretch.mapTo(lab, QPoint(0, 0))
    save(lab.grab().toImage().copy(QRect(corner, QPoint(
        lab.width() - 1, corner.y() + page.stretch.height() + 180))), "words")
    lab.show_page(1)
    run(app, 1)
    save(lab.strips.grab().toImage(), "films")

    lab.show_page(2)
    view = lab.sections
    car = next(word.id for word in session.project.categories.values() if word.name == said("Car"))
    view.show_key(next(view.what.itemData(row) for row in range(view.what.count())
                       if car in str(view.what.itemData(row))))
    run(app, 6)
    view._on_view(FIT)
    run(app, 1)
    save(view.grab().toImage(), "sections")

    lab.show_page(4)
    view = lab.pictures
    view.films.only(films[1])
    view.show_key("shots")
    view.kind.setCurrentIndex(view.kind.findData("movement"))
    view.sort.setCurrentIndex(view.sort.findData("brightness"))
    view._on_sort()
    view.size.setValue(190)
    lab.grab()
    until(app, lambda: not view.loader.is_working())
    run(app, 1)
    save(view.grab().toImage(), "pictures")

    from ui.lab.charts_panel import image_of
    lab.show_page(3)
    lab.charts.show_kind("amounts", of=themes.id, measure="count")
    save(image_of(lab.charts.draw(lab.charts.spec), 1100), "bars")
    lab.charts.show_kind("connected", of=themes.id, scale="percent")
    save(image_of(lab.charts.draw(lab.charts.spec), 1100), "connected")

    lab.show_page(0)
    session.show_film(films[1])
    lab.listen()
    until(app, lambda: not session.is_analysing())
    session.set_window(round(355 * fps), round(430 * fps))
    session.go_to(round(373 * fps))
    page.splitters["film"].setSizes([200, 460])
    run(app, 1)
    save(lab.grab().toImage().copy(QRect(page.stretch.mapTo(lab, QPoint(0, 0)), QPoint(
        lab.width() - 1, lab.height() - 60))), "tones")

    page.timeline.show_curves(())
    lab.ask_find()
    for name, box in lab.dialog.boxes.items():
        box.setChecked(name in ("faces", "scale", "people"))
    lab.dialog.accept()
    until(app, lambda: not session.is_analysing())
    lab._right.show()
    session.set_window(round(290 * fps), round(345 * fps))
    page.splitters["film"].setSizes([330, 330])
    chosen = next(entry for entry in session.project.in_source("annotations", films[1])
                  if entry.track not in (themes.id, parts.id) and entry.start > 318 * fps)
    session.select(chosen.id)
    session.go_to((chosen.start + chosen.end) // 2)
    run(app, 1)
    save(lab.grab().toImage(), "found")
    lab.shut()


if __name__ == "__main__":
    main(*sys.argv[1:3])
