"""The worked example of plans/LAB_DESIGN.md in the real window, with mouse and keys only."""

import csv

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from lab import package
from models.video_source import VideoSource
from tests.conftest import run_interface, wait
from tests.lab.conftest import write_film
from tests.lab_ui.conftest import scenes, settle
from ui.lab.export_dialog import PACKAGE


@pytest.fixture
def window(fake_interactor, monkeypatch):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.resize(1440, 900)
    window.show()
    window.activateWindow()
    yield window
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()
    window.deleteLater()


def drag(view, first, second):
    first, second = (view.to_screen(*place).toPoint() for place in (first, second))
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, first)
    QTest.mouseMove(view, (first + second) / 2)
    QTest.mouseMove(view, second)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, second)


def test_from_a_result_to_a_saved_comparison(window, tmp_path, monkeypatch):
    film = write_film(tmp_path / "first.mp4", scenes(240, 30))
    second = write_film(tmp_path / "second.mp4", scenes(60, 30, (128, 96)), 10)

    # 1. A cuboid result; the film's data fills in by itself
    window.video_panel.video_loaded.emit(VideoSource(film))
    window._last_result = {"result_mode": "Cuboid", "fill_mode": True, "frames_dir": "x",
                           "source_start": 0, "source_step": 2, "frames_processed": 120}
    QTest.mouseClick(window._btn_lab, Qt.LeftButton)
    lab = window._lab
    session, page = lab.session, lab.page
    source = session.source
    assert (source.frame_count, float(source.fps), source.width) == (240, 25.0, 160)
    assert len(session.project.volumes) == 1

    # 2. Shots, and three cuts that a person corrects
    lab.notice.buttons[0].click()
    settle(session)
    wait(lambda: len(session.project.shots) == 8)
    page.picture.setFocus()

    def key(key, held=Qt.NoModifier, view=page.picture):
        QTest.keyClick(view, key, held)
    for frame in (75, 135, 195):
        session.go_to(frame)
        key(Qt.Key_C)
    assert len(session.project.shots) == 11
    assert {75, 135, 195} <= set(session.cut_frames())
    wait(lambda: window.playback._cuts is not None and 75 in window.playback._cuts.frames)

    # 3. The ready-made words; every shot gets one with a number key
    lab.tracks.add_starter()
    scale = next(track for track in session.project.tracks.values()
                 if track.name == "Shot scale")
    session.track_id = scale.id
    shots = session.project.in_source("shots", source.id)
    for number, shot in enumerate(shots):
        session.select(shot.id)
        key((Qt.Key_1, Qt.Key_2, Qt.Key_3)[number % 3])
    assert len(session.project.in_source("annotations", source.id)) == len(shots)

    # 4. The square moves 2 pixels a frame: 50 px/s
    session.select()
    session.set_window(0, 60)
    session.cursor.set(5, 80, 50)
    run_interface(0.1)
    key(Qt.Key_S)
    drag(page.top, (2.5, 4.5), (22.5, 44.5))
    slope, = session.project.in_source("measurements", source.id)
    assert (slope.unit, slope.value) == ("px/s", pytest.approx(50, rel=0.05))

    # 5. A region: its brightness through time
    key(Qt.Key_R)
    drag(page.picture, (100, 2), (150, 30))
    region = next(item for item in session.project.in_source("measurements", source.id)
                  if item.kind == "region")
    session.select(region.id)
    run_interface(0.05)
    session.set_marks((0, 120))
    next(button for button in lab.inspector.findChildren(QPushButton)
         if button.text() == "Through time").click()
    region, = session.selected()
    assert (region.kind, region.start, region.end) == ("region_time", 0, 120)
    wait(lambda: session.curve_of(region) is not None)
    frames, rows = session.curve_of(region)
    assert len(frames) and np.ptp(np.asarray(rows, float)[:, 0]) > 0.05

    # 6. First and second half; the difference is that of lab.stats
    key(Qt.Key_Escape)
    from ui.lab import actions
    actions.halves(session)
    first_half, second_half = session.project.groups.values()
    assert (first_half.code, second_half.code) == ("A", "B")

    # 7. A film with another speed and size; one group with a section of each
    lab.bring(None, second)
    lab.notice.buttons[0].click()
    other = session.source_id
    assert other != source.id
    session.set_marks((5, 45))
    session.select()
    key(Qt.Key_G)
    theme = list(session.project.groups.values())[-1]
    session.show_film(source.id)
    session.set_marks((10, 60))
    session.select()
    key(Qt.Key(getattr(Qt, f"Key_{theme.code}")), Qt.ShiftModifier)
    theme = session.project.groups[theme.id]
    assert {member.source for member in theme.members} == {source.id, other}
    lab.show_page(2)
    lab.sections.show_key(theme.id)
    boxes = [(entry.source, entry.end - entry.start) for entry in lab.sections.canvas.sections]
    assert sorted(boxes) == sorted([(other, 40), (source.id, 50)])

    # 8. The shot length chart; its tallest bar opens the longest shot
    QTest.mouseClick(next(button for button in lab.findChildren(type(window._btn_lab))
                          if button.text() == "Charts"), Qt.LeftButton)
    wait(lambda: not lab.charts._old and not lab.charts._timer.isActive())
    canvas = lab.charts.canvas
    run_interface(0.2)
    tallest = min(range(len(canvas.marks())), key=lambda index: canvas.box_of(index).top())
    longest = max(session.project.in_source("shots", canvas.marks()[tallest].source),
                  key=lambda shot: shot.end - shot.start)
    place = canvas.box_of(tallest).center().toPoint()
    QTest.mouseClick(canvas, Qt.LeftButton, pos=place)
    chosen, = session.selected()
    assert chosen.end - chosen.start == longest.end - longest.start
    QTest.mouseDClick(canvas, Qt.LeftButton, pos=place)
    assert lab.pages.currentIndex() == 0
    assert session.window[0] <= chosen.start < chosen.end <= session.window[1]
    lab.show_page(3)
    lab.charts.keep()
    lab.show_page(2)

    # 9. Save, close, open again
    path = str(tmp_path / "work.kvlab")
    monkeypatch.setattr("ui.lab.workspace.QFileDialog.getSaveFileName", lambda *_: (path, ""))
    QTest.mouseClick(next(button for button in lab.findChildren(type(window._btn_lab))
                          if button.text() == "Save"), Qt.LeftButton)
    counts = {name: len(getattr(session.project, name)) for name in
              ("shots", "annotations", "measurements", "groups", "sources", "charts")}
    assert counts["charts"] == 1
    assert not session.has_changes()
    lab.new()
    assert not session.project.sources
    lab.open(path)
    assert counts == {name: len(getattr(session.project, name)) for name in counts}
    assert lab.pages.currentIndex() == 2 and lab.sections.what.currentData() == theme.id
    assert all(session.file_of(source_id) for source_id in session.project.sources)

    # 10. The research package, and its matrix as a spreadsheet would read it
    lab.export(PACKAGE)
    monkeypatch.setattr(type(lab.dialog), "ask_for_folder", lambda _: str(tmp_path))
    lab.dialog.accept()
    wait(lambda: lab.notice.isVisible() and "Saved" in lab.notice.words.text(), 60)
    folder, = [entry for entry in tmp_path.iterdir() if (entry / "README.txt").exists()]
    assert not package.personal_paths(str(folder))
    table, = folder.rglob("matrix.csv")
    with open(table, encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == counts["shots"]
    assert list(folder.rglob("*.kvlab")) and list(folder.rglob("*.svg"))
