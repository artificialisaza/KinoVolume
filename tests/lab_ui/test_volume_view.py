import time

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from lab import coding, compare
from lab.model import Annotation, Measurement
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab.boxes import Block, BoxCamera
from ui.lab.film_view import Tools
from ui.lab.slices import SliceService
from ui.lab.volume_view import VolumeView


@pytest.fixture
def view(session):
    service = SliceService()
    service.show(session.file_of(session.source_id), (160, 90), session.window, 80, 45)
    widget = VolumeView(session, Tools(), service)
    widget.resize(500, 420)
    widget.show()
    wait(lambda: service.volume is not None and not service.is_reading())
    widget.grab()
    yield widget
    widget.close()
    assert service.close()


def click(view, place, modifiers=Qt.NoModifier):
    QTest.mouseClick(view.canvas, Qt.LeftButton, modifiers, place.toPoint())


class TestBlock:
    @pytest.mark.parametrize("yaw, pitch", [(35, 24), (-120, 60), (80, -10), (170, 5)])
    def test_a_place_is_found_again(self, yaw, pitch):
        camera = BoxCamera()
        camera.yaw, camera.pitch = yaw, pitch
        block = Block(camera, (200, 150), 100, (1.6, 1.0, 2.0), (160, 90), (10, 130))
        for axis, place in (("t", (40, 12, 70)), ("x", (99, 30, 8)), ("y", (120, 150, 60))):
            found = block.locate(axis, place["txy".index(axis)], block.place(*place))
            assert found == pytest.approx(place, abs=1e-6)

    def test_the_front_shows_the_picture_as_it_is(self):
        """From the front: column 0 on the left and row 0 at the top."""
        camera = BoxCamera()
        camera.view("Front (x, y)")
        block = Block(camera, (200, 150), 100, (1.6, 1.0, 2.0), (160, 90), (0, 100))
        assert np.allclose(block.places([(0, 0, 0), (0, 160, 90)]), [(120, 100), (280, 200)])

    def test_time_runs_to_the_right_from_the_side_and_the_top(self):
        for name in ("Side (time, y)", "Top (time, x)"):
            camera = BoxCamera()
            camera.view(name)
            block = Block(camera, (0, 0), 100, (1.6, 1.0, 2.0), (160, 90), (0, 100))
            first, last = block.places([(0, 0, 0), (100, 0, 0)])
            assert np.allclose(last - first, (200, 0)), name

    def test_at_equal_scale_10_seconds_are_twice_as_long_as_5(self, session, film_files):
        other = session.add_film(film_files[1])
        first = next(iter(session.project.sources))
        spans = [(first, 0, 50), (other, 0, 40)]                # 2 s at 25 fps, 4 s at 10
        sizes = compare.box_sizes(session.project, spans)
        camera = BoxCamera()
        lengths = []
        for (source, start, end), size in zip(spans, sizes):
            film = session.project.sources[source]
            block = Block(camera, (0, 0), 100, size, (film.width, film.height), (start, end))
            ends = block.places([(start, 0, 0), (end, 0, 0)])
            lengths.append(np.linalg.norm(ends[1] - ends[0]))
        assert lengths[1] == pytest.approx(2 * lengths[0])


class TestVolumeView:
    @pytest.mark.parametrize("name", ["Front (x, y)", "Side (time, y)", "Top (time, x)", "Angle"])
    def test_a_click_goes_to_the_place_that_is_seen(self, session, view, name):
        canvas = view.canvas
        canvas.camera.view(name)
        view.grab()
        want = {"Front (x, y)": (0, 30, 60), "Side (time, y)": (90, 0, 20),
                "Top (time, x)": (90, 25, 0), "Angle": (100, 80, 10)}[name]
        axis = {"F": "t", "S": "x", "T": "y", "A": "x"}[name[0]]
        cursor = {"t": session.cursor.frame, "x": session.cursor.x, "y": session.cursor.y}
        place = [value + 0.5 for value in want]
        place["txy".index(axis)] = cursor[axis] + 0.5
        block = canvas.block()
        click(view, block.place(*place))
        found = (session.cursor.frame, session.cursor.x, session.cursor.y)
        for index, value in enumerate(want):
            if "txy"[index] != axis:
                assert abs(found[index] - value) <= 1

    def test_a_click_takes_an_item_and_shift_adds(self, session, view):
        first = session.measure("point", {"frame": 20, "x": 30, "y": 30})
        second = session.measure("point", {"frame": 90, "x": 130, "y": 60})
        session.select()
        view.grab()
        places = {item: QPointF(*points[0]) for item, points in view.canvas._targets}
        click(view, places[first.id])
        click(view, places[second.id], Qt.ShiftModifier)
        assert session.selection == (first.id, second.id)
        click(view, places[first.id], Qt.ShiftModifier)
        assert session.selection == (second.id,)

    def test_a_drag_turns_and_chooses_nothing(self, session, view):
        before = view.canvas.camera.yaw, session.cursor.frame
        middle = view.canvas.rect().center()
        QTest.mousePress(view.canvas, Qt.LeftButton, Qt.NoModifier, middle)
        QTest.mouseMove(view.canvas, middle * 1.2)
        QTest.mouseRelease(view.canvas, Qt.LeftButton, Qt.NoModifier, middle * 1.2)
        assert view.canvas.camera.yaw != before[0] and session.cursor.frame == before[1]

    def test_what_isnt_in_the_shown_theme_is_dark(self, session, view):
        shots = with_shots(session)
        group = coding.add_theme(session.history, "", [coding.member_for(shots[2])])
        view.canvas.camera.view("Side (time, y)")

        def brightness(frame):
            image = view.canvas.grab().toImage()
            place = view.canvas.block().place(frame, session.cursor.x, 12) * \
                image.devicePixelRatio()
            return image.pixelColor(place.toPoint()).lightness()
        before = brightness(45), brightness(75)
        session.set_highlight({group.id})
        assert brightness(45) < before[0] / 2
        assert brightness(75) == pytest.approx(before[1], abs=8)

    def test_200_sections_turn_smoothly(self, session, view):
        track = coding.add_track(session.history, "T")
        others = [coding.add_track(session.history, f"T{number}") for number in range(3)]
        session.history.add(*[Annotation(source=session.source_id, track=entry.id, start=start,
                                         end=start + 2, label="x")
                              for entry in (track, *others[:2]) for start in range(0, 100, 2)],
                            *[Measurement(source=session.source_id, kind="point",
                                          geometry={"frame": index, "x": index, "y": 40})
                              for index in range(50)], text="Many")
        view.grab()
        times = []
        for _ in range(12):
            view.canvas.camera.orbit(5, 1)
            began = time.perf_counter()
            view.canvas.grab()
            times.append(time.perf_counter() - began)
        assert sorted(times)[6] < 0.033

    def test_its_state_comes_back(self, session, view):
        view.solid.setChecked(True)
        view.depth.setValue(420)
        view.canvas.camera.orbit(20, 5)
        state = view.state()
        view.solid.setChecked(False)
        view.canvas.camera.view("Front (x, y)")
        view.restore(state)
        assert view.state() == state and view.canvas.solid
        view.restore({})
        assert not view.canvas.solid
