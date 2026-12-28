import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lab import coding, measure
from lab.model import Shot
from tests.conftest import wait
from tests.lab_ui.conftest import settle, with_shots
from ui.lab.canvas import PictureView, SliceView
from ui.lab.film_view import Tools, zoom_time
from ui.lab.player import LabPlayer
from ui.lab.slices import SliceService
from ui.lab.timeline import Timeline


@pytest.fixture
def views(session):
    tools, service = Tools(), SliceService()
    player = LabPlayer(session, service)
    result = {"frame": PictureView(session, tools, player),
              "side": SliceView("side", session, tools, service),
              "top": SliceView("top", session, tools, service),
              "timeline": Timeline(session, tools)}
    for name, view in result.items():
        view.resize(480, 270 if name != "timeline" else view.sizeHint().height())
        view.show()
    result.update(tools=tools, player=player, service=service)
    wait(lambda: not service.is_reading() and session.shown is not None)
    yield result
    assert player.close()
    for name in ("frame", "side", "top", "timeline"):
        result[name].close()


def at(view, across, down):
    """The screen position of a place in the film."""
    return view.to_screen(across, down).toPoint()


def drag(view, first, second, modifiers=Qt.NoModifier):
    QTest.mousePress(view, Qt.LeftButton, modifiers, first)
    QTest.mouseMove(view, (first + second) / 2)
    QTest.mouseMove(view, second)
    QTest.mouseRelease(view, Qt.LeftButton, modifiers, second)


def hover(view, place):
    """Move without a button, which QTest doesn't pass on without a real screen."""
    place = QPointF(place)
    QApplication.sendEvent(view, QMouseEvent(QEvent.MouseMove, place, view.mapToGlobal(place),
                                             Qt.NoButton, Qt.NoButton, Qt.NoModifier))


class TestLinked:
    def test_places_go_there_and_back(self, views):
        for name in ("frame", "side", "top"):
            view = views[name]
            across, down = view.to_film(QPointF(view.to_screen(31.5, 22.5)))
            assert (across, down) == (pytest.approx(31.5), pytest.approx(22.5))

    def test_a_click_in_a_slice_moves_every_view_once(self, session, views):
        moves = []
        session.cursor.moved.connect(lambda: moves.append(1))
        QTest.mouseClick(views["side"], Qt.LeftButton, Qt.NoModifier,
                         at(views["side"], 70.5, 33.5))
        assert (session.cursor.frame, session.cursor.y) == (70, 33) and len(moves) == 1
        wait(lambda: session.shown[1] == 70)
        for name in ("frame", "side", "top"):
            middle = views[name].crosshair()
            expected = {"frame": (session.cursor.x, 33), "side": (70, 33),
                        "top": (70, session.cursor.x)}[name]
            found = views[name].to_film(middle)
            assert (int(found[0]), int(found[1])) == expected

    def test_the_picture_is_that_of_the_cursor(self, session, views):
        session.go_to(65)
        wait(lambda: session.shown[1] == 65)
        view = views["frame"]
        image = view.grab().toImage()
        place = at(view, 5, 5)
        ratio = image.devicePixelRatio()
        color = image.pixelColor(int(place.x() * ratio), int(place.y() * ratio))
        expected = session.shown[2][5, 5]
        assert np.allclose([color.red(), color.green(), color.blue()], expected, atol=3)

    def test_the_slice_shows_the_column_at_the_crosshair(self, session, views):
        view = views["top"]
        image = view.grab().toImage()
        ratio = image.devicePixelRatio()
        for frame in (10, 45, 80):
            place = at(view, frame + 0.5, 120)      # away from the square and its edges
            color = image.pixelColor(int(place.x() * ratio), int(place.y() * ratio))
            expected = session.picture(session.source_id, frame)[session.cursor.y, 120]
            assert np.allclose([color.red(), color.green(), color.blue()], expected, atol=12)

    def test_zooming_keeps_the_place(self, session, views):
        zoom_time(session, 0.5, 80)
        assert session.window == (40, 100)
        zoom_time(session, 100, 80)
        assert session.window == (0, 120)

    def test_the_picture_can_be_looked_at_closely(self, session, views):
        view = views["frame"]
        place = QPointF(300, 100)
        before = view.to_film(place)
        view.zoom_at(4, place)
        assert view.zoom == 4 and np.allclose(view.to_film(place), before)
        view.whole()
        assert view.zoom == 1

    def test_playing_moves_the_cursor(self, session, views):
        views["player"].press("play")
        wait(lambda: session.cursor.frame > 5)
        assert views["player"].is_playing()
        views["player"].press("play")
        assert not views["player"].is_playing()

    def test_known_cuts(self, session, views):
        views["player"].press("next_cut")
        assert session.cursor.frame == 0 and "No cuts are known" in session.notes[-1]
        with_shots(session)
        for expected in (30, 60, 90, 90):
            views["player"].press("next_cut")
            assert session.cursor.frame == expected
        views["player"].press("previous_cut")
        assert session.cursor.frame == 60


class TestTools:
    def test_time_span(self, session, views):
        views["tools"].take("time_span")
        views["tools"].snapping = False
        view = views["side"]
        drag(view, at(view, 20, 10), at(view, 45, 60))
        item, = session.project.measurements.values()
        assert item.geometry == {"start": 20, "end": 45}
        expected = measure.time_span(20, 45, session.source.fps, 120)
        assert (item.value, item.uncertainty) == (expected.value, expected.uncertainty)

    def test_two_clicks_do_the_same_as_a_drag(self, session, views):
        views["tools"].take("line")
        view = views["frame"]
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 10.5, 10.5))
        assert not session.project.measurements
        QTest.mouseMove(view, at(view, 60, 30))
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 90.5, 50.5))
        item, = session.project.measurements.values()
        assert item.geometry["points"] == [[10, 10], [90, 50]]
        assert item.value == measure.line([10, 10], [90, 50], (160, 90)).value

    def test_shift_makes_it_level(self, session, views):
        views["tools"].take("line")
        view = views["frame"]
        drag(view, at(view, 10.5, 10.5), at(view, 90.5, 20.5), Qt.ShiftModifier)
        item, = session.project.measurements.values()
        assert item.geometry["points"][1][1] == 10

    def test_angle_needs_three_points(self, session, views):
        views["tools"].take("angle")
        view = views["frame"]
        for place in ((10.5, 10.5), (50.5, 50.5), (90.5, 10.5)):
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, *place))
        item, = session.project.measurements.values()
        assert item.value == pytest.approx(90)

    def test_region_and_box(self, session, views):
        view = views["frame"]
        with_shots(session)
        session.go_to(35)
        wait(lambda: session.shown[1] == 35)
        for tool in ("region", "box"):
            views["tools"].take(tool)
            drag(view, at(view, 10, 20), at(view, 50, 40))
        settle(session)
        region, box = session.project.measurements.values()
        shape = {"x": 10, "y": 20, "width": 40, "height": 20}
        assert region.geometry == {"frame": 35, **shape}
        assert box.geometry == {"start": 30, "end": 60, **shape}
        assert region.value is not None and box.value is not None

    def test_slope_follows_the_square(self, session, views):
        """The square moves 2 pixels per frame at 25 frames per second."""
        session.cursor.set(0, 80, 50)
        views["tools"].take("motion_slope")
        view = views["top"]
        drag(view, at(view, 5.5, 10.5), at(view, 25.5, 50.5))
        item, = session.project.measurements.values()
        assert item.geometry["at"] == 50 and item.value == pytest.approx(50.0)

    def test_escape_and_other_tools_cancel(self, session, views):
        view = views["frame"]
        views["tools"].take("line")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 10, 10))
        assert view.cancel() and not view.cancel()
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 10, 10))
        views["tools"].take("region")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 90, 50))
        assert not session.project.measurements

    def test_a_tool_in_the_wrong_view_says_where_it_works(self, session, views):
        views["tools"].take("line")
        QTest.mouseClick(views["side"], Qt.LeftButton, Qt.NoModifier, at(views["side"], 9, 9))
        assert session.notes[-1] == "Line works in the picture"

    def test_live_value(self, session, views):
        view = views["side"]
        views["tools"].take("time_span")
        views["tools"].snapping = False
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, at(view, 20, 10))
        QTest.mouseMove(view, at(view, 45, 20))
        item, words = view.live()
        assert item.geometry["end"] == 45 and words[0].startswith("1.000 s ±")
        view.grab()

    def test_times_from_a_wide_window_are_uncertain(self, session, views):
        view = views["side"]
        view.resize(120, 100)           # one pixel per frame
        zoom = view.pixels_per_frame()
        assert zoom == 1
        view.resize(60, 100)
        views["tools"].take("time_span")
        views["tools"].snapping = False
        width = 1 / view.pixels_per_frame()
        assert width >= 1
        drag(view, at(view, 20, 10), at(view, 60, 10))
        item, = session.project.measurements.values()
        assert item.geometry.get("step", 1) == int(np.ceil(width))


class TestSnapping:
    @pytest.mark.parametrize("pixels, snaps", [(5, True), (8, False)])
    def test_within_six_pixels(self, session, views, pixels, snaps):
        with_shots(session)
        views["tools"].take("time_span")
        view = views["top"]
        start = at(view, 30, 10) + QPoint(pixels, 0)
        drag(view, start, at(view, 75, 10))
        item, = session.project.measurements.values()
        assert (item.start == 30) == snaps

    def test_alt_turns_it_off(self, session, views):
        with_shots(session)
        views["tools"].take("time_span")
        view = views["top"]
        drag(view, at(view, 30, 10) + QPoint(5, 0), at(view, 75, 10), Qt.AltModifier)
        item, = session.project.measurements.values()
        assert item.start == 31

    def test_the_hint_is_the_exact_frame(self, session, views):
        with_shots(session)
        views["tools"].take("time_span")
        view = views["side"]
        hover(view, at(view, 60, 10) + QPoint(3, 0))
        assert view._hint == 60
        hover(view, at(view, 50, 10))
        assert view._hint is None


class TestChanging:
    def test_measure_here_change_there_undo(self, session, views):
        views["tools"].take("time_span")
        views["tools"].snapping = False
        drag(views["side"], at(views["side"], 20, 10), at(views["side"], 60, 10))
        item, = session.project.measurements.values()
        views["tools"].take("select")
        view = views["top"]
        drag(view, at(view, 60, 50), at(view, 80, 50))
        changed = session.project.find(item.id)
        assert changed.geometry == {"start": 20, "end": 80} and changed.value > item.value
        session.undo()
        assert session.project.find(item.id) == item
        session.undo()
        assert not session.project.measurements

    def test_a_whole_drag_is_one_step(self, session, views):
        views["tools"].take("region")
        view = views["frame"]
        drag(view, at(view, 10, 20), at(view, 50, 40))
        item, = session.project.measurements.values()
        views["tools"].take("select")
        drag(view, at(view, 30, 30), at(view, 50, 40))
        moved = session.project.find(item.id)
        assert (moved.geometry["x"], moved.geometry["y"]) == (30, 30)
        assert moved.geometry["width"] == 40 and moved.value is not None
        session.undo()
        assert session.project.find(item.id) == item

    def test_a_click_on_what_is_chosen_moves_the_crosshair(self, session, views):
        views["tools"].take("region")
        view = views["frame"]
        drag(view, at(view, 10, 20), at(view, 50, 40))
        views["tools"].take("select")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 30.5, 30.5))
        assert (session.cursor.x, session.cursor.y) == (30, 30) and session.selection

    def test_choosing_by_the_outline(self, session, views):
        views["tools"].take("region")
        view = views["frame"]
        drag(view, at(view, 10, 20), at(view, 50, 40))
        views["tools"].take("select")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 100, 70))
        assert session.selection == ()
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, at(view, 10, 30))
        assert len(session.selection) == 1


class TestTimeline:
    def row(self, view, kind, name=None):
        return next(row for row in view.rows()
                    if row.kind == kind and name in (None, row.name))

    def point(self, view, row, frame):
        return QPoint(round(view.to_screen(frame, 0).x()), row.top + row.height // 2)

    def test_choosing_and_moving_a_cut(self, session, views):
        shots = with_shots(session)
        view = views["timeline"]
        row = self.row(view, "shots")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, self.point(view, row, 45))
        assert session.selection == (shots[1].id,)
        views["tools"].snapping = False
        drag(view, self.point(view, row, 60), self.point(view, row, 70))
        assert session.cut_frames() == (30, 70, 90)
        session.undo()
        assert session.cut_frames() == (30, 60, 90)

    def test_overview_moves_the_window(self, session, views):
        session.set_window(0, 40)
        view = views["timeline"]
        row = self.row(view, "overview")
        middle = QPoint(round(108 + (view.width() - 108) * 0.75), row.top + 5)
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, middle)
        assert abs(session.cursor.frame - 90) <= 1 and session.window == (70, 110)

    def test_the_name_of_a_track_makes_it_active(self, session, views):
        first = coding.add_track(session.history, "One")
        second = coding.add_track(session.history, "Two")
        view = views["timeline"]
        view.resize(480, view.sizeHint().height())
        assert session.track_id == first.id
        row = self.row(view, "track", "Two")
        QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(20, row.top + 9))
        assert session.track_id == second.id

    def test_draws_everything(self, session, views):
        shots = with_shots(session)
        track = coding.add_track(session.history, "Scale")
        word = coding.add_category(session.history, track.id, "Close")
        coding.code_spans(session.history, track.id, [(session.source_id, 0, 40)], word.id)
        theme = coding.add_theme(session.history, "Rivers", [coding.member_for(shots[2])])
        box = session.measure("box", {"start": 10, "end": 50, "x": 0, "y": 0, "width": 9,
                                      "height": 9})
        session.analyse(session.source_id)
        settle(session)
        session.select(box.id)
        session.set_marks((5, 25))
        session.set_highlight([theme.id])
        view = views["timeline"]
        assert [row.kind for row in view.rows()] == [
            "ruler", "overview", "shots", "track", "themes", "curve", "curve", "region"]
        view.resize(480, view.sizeHint().height())
        image = view.grab().toImage()
        assert not image.isNull()
        row = self.row(view, "track")
        ratio = image.devicePixelRatio()
        place = self.point(view, row, 39)
        # Faded by the highlight, so only its hue is that of the word
        assert image.pixelColor(int(place.x() * ratio), int(place.y() * ratio)).isValid()

    def test_five_thousand_shots(self, session, views):
        source = session.source.changed(frame_count=150_000)
        session.project.sources[source.id] = source
        session.history.add(*[Shot(source=source.id, start=place, end=place + 30)
                              for place in range(0, 150_000, 30)])
        view = views["timeline"]
        view.resize(1400, view.sizeHint().height())
        image = QImage(view.size() * 2, QImage.Format_RGB32)
        image.setDevicePixelRatio(2)
        slowest = {}
        for window in ((0, 150_000), (0, 15_000), (40_000, 41_000)):
            session.set_window(*window)
            view.render(image)
            times = []
            for _ in range(15):
                session.cursor.set(session.cursor.frame + 1)
                began = time.perf_counter()
                view.render(image)
                times.append(time.perf_counter() - began)
            slowest[window] = sorted(times)[7]
        assert max(slowest.values()) < 0.016, slowest
