"""Pictures and videos of the 3D view."""

import os
from dataclasses import replace

import cv2
import numpy as np
import pytest
from PySide6.QtGui import QImage

from lab import coding
from lab.model import Annotation, Measurement
from lab.sections import Window, read_sides
from tests.conftest import wait
from tests.lab_ui.conftest import SIZE, with_shots
from ui.lab import figure
from ui.lab.boxes import VIEWS, Block, Look
from ui.lab.figure import Move, View
from ui.lab.figure_dialog import FigureDialog
from ui.lab.film_view import Tools
from ui.lab.slices import SliceService
from ui.lab.volume_drawing import EVERYTHING, Scene, bar_seconds, bar_text
from ui.lab.volume_view import VolumeView
from ui.preview.video_recorder import CLEAR_FRAMES, FRAMES

WHITE, CLEAR = "White", "Transparent, for light paper"
VIEW = 400, 300


@pytest.fixture
def path(session):
    return session.file_of(session.source_id)


def view_of(session, look=None, ground=WHITE, legend=False, **more):
    scene = Scene(session.project, session.source_id, (0, 120), (30, 80, 45), **more)
    return View(scene, look or Look(*VIEWS["Angle"]), VIEW, figure.GROUNDS[ground], legend)


def pixels(image):
    return figure.pixels_of(image, True)


def bar_ends(image, drawing, times):
    """Where the dark line of the bar begins and ends, measured in the picture itself."""
    corner = drawing.area.left(), drawing.area.top()
    first, last = ((place - corner) * times for place in drawing.bar)
    along = (last - first) / np.linalg.norm(last - first)
    places = np.arange(-20, np.linalg.norm(last - first) + 20, 0.05)
    rows = np.round(first + along * places[:, None] - 0.5).astype(int)
    dark = pixels(image)[rows[:, 1], rows[:, 0], :3].mean(axis=1) < 140
    here = places[dark]
    return here[0], here[-1]


class TestScaleBar:
    @pytest.mark.parametrize("times", [1, 2, 4])
    @pytest.mark.parametrize("look", [
        Look(35, 24), Look(90, 0), Look(90, 90), Look(-60, 40), Look(140, -20),
        Look(35, 24, 0.8, (15.0, -20.0))])
    def test_it_is_as_long_as_the_time_map_says(self, session, path, look, times):
        """The plan asks for one pixel at most."""
        view = view_of(session, look, bar=True)
        block = view.scene.block(look, *VIEW)
        fps = float(session.source.fps)
        length = bar_seconds(view.scene)
        first, last = block.places([(0, 0, 0), (length * fps, 0, 0)]) * times
        image, drawing = figure.draw_still(view, times, None)
        start, end = bar_ends(image, drawing, times)
        assert start == pytest.approx(0, abs=1)
        assert end - start == pytest.approx(np.linalg.norm(last - first), abs=1)

    def test_the_length_is_round_and_not_too_long(self, session):
        view = view_of(session)
        assert bar_seconds(view.scene) == 1                     # of 4.8 s
        assert bar_seconds(replace(view.scene, span=(0, 5))) is None
        assert [bar_text(length) for length in (0.5, 2, 60, 1800)] == [
            "0.5 s", "2 s", "1 min", "30 min"]

    def test_there_is_none_if_time_runs_towards_the_viewer(self, session):
        _, drawing = figure.draw_still(
            view_of(session, Look(*VIEWS["Front (x, y)"]), bar=True), 1, None)
        assert drawing.bar is None

    def test_no_name_is_written_over_it(self, session):
        track = next(iter(session.project.tracks.values()), None) or coding.add_track(
            session.history, "scale")
        session.history.add(*[Annotation(source=session.source_id, track=track.id, start=start,
                                         end=start + 20, label=f"Section {start}")
                              for start in range(0, 120, 20)], text="Sections")
        with_bar = figure.draw_still(view_of(session, Look(90, 0), bar=True), 1, None)[1]
        assert with_bar.bar[0][1] > with_bar.block.places([(0, 0, with_bar.down(1))])[0][1] + 10


class TestReadingTheFilm:
    def test_the_sides_are_those_of_the_film(self, session, path):
        view = view_of(session)
        with figure.SharpPictures(path, view, [view.look], 8) as sharp:
            assert sharp.window == Window(0, 120)
            image, covers = sharp.get("y", 45)
            assert (image.width(), image.height()) == (120, SIZE[0])
            assert (covers.x(), covers.width()) == (0, 120)
            front, _ = sharp.get("t", 30)
            assert (front.width(), front.height()) == SIZE

    def test_a_frame_that_cannot_be_read_repeats_the_one_before(self):
        shades = {0: 10, 1: 20, 3: 40}
        found = read_sides(
            lambda frame: np.full((4, 6, 3), shades[frame], np.uint8) if frame in shades
            else None, Window(0, 4), (6, 4), [2], [1])
        assert found["x", 2][0, :, 0].tolist() == [10, 20, 20, 40]
        assert found["y", 1].shape == (6, 4, 3)

    def test_a_turn_around_a_solid_block_has_all_sides(self, session, path):
        view = view_of(session, solid=True)
        move = Move(figure.TURN, False, 1.0, 24)
        with figure.SharpPictures(path, view, move.looks(view), 1) as sharp:
            for number in range(move.count):
                image, drawing = figure.draw(move.at(view, number), VIEW, 1, sharp)
                assert len(drawing.planes) == 3

    def test_the_picture_is_where_the_screen_has_it(self, session, path):
        view = view_of(session, Look(*VIEWS["Front (x, y)"]), shows=frozenset())
        with figure.SharpPictures(path, view, [view.look], 2) as sharp:
            image, drawing = figure.draw_still(view, 2, sharp)
        frame = session.picture(session.source_id, 30)
        for x, y in ((40, 20), (120, 70), (20, 80)):
            place = (drawing.block.place(30.5, x + 0.5, y + 0.5) - drawing.area.topLeft()) * 2
            here = pixels(image)[int(place.y()), int(place.x()), :3].astype(int)
            assert np.abs(here - frame[y, x]).max() < 12


class TestWhatIsShown:
    def test_a_transparent_picture_is_empty_around_the_block(self, session, path, tmp_path):
        name = figure.save_still(path, tmp_path, "Figure", view_of(session, ground=CLEAR), 2)
        image = cv2.imread(name, cv2.IMREAD_UNCHANGED)
        height, width = image.shape[:2]
        assert image[0, 0, 3] == 0 and image[height // 2, width // 2, 3] == 255

    def test_a_second_one_gets_a_number_and_the_file_says_what_it_shows(
            self, session, path, tmp_path):
        view = view_of(session)
        names = [os.path.basename(figure.save_still(path, tmp_path, "Figure", view, 1))
                 for _ in range(2)]
        assert names == ["Figure.png", "Figure 2.png"]
        image = QImage(str(tmp_path / "Figure.png"))
        assert "frames 0 to 119" in image.text("Description")
        assert str(tmp_path) not in image.text("Description")
        assert image.dotsPerMeterX() == round(96 / 0.0254)

    def test_the_legend_names_the_colours_that_are_in_it(self, session):
        session.history.add(*coding_items(session), text="Words")
        view = view_of(session, legend=True)
        assert view.legend_entries() == [("#e06040", "Close")]
        assert view_of(session).legend_entries() == []
        plain = figure.draw_still(view_of(session), 1, None)[0]
        image = figure.draw_still(view, 1, None)[0]
        assert image.height() > plain.height()
        strip = pixels(image)[plain.height():, :, :3].reshape(-1, 3)
        assert (np.abs(strip.astype(int) - (0xe0, 0x60, 0x40)).max(axis=1) < 3).any()

    def test_only_what_is_chosen(self, session):
        items = [Measurement(source=session.source_id, kind="point",
                             geometry={"frame": frame, "x": 10, "y": 10}) for frame in (20, 60)]
        session.history.add(*items, text="Points")

        def drawn(**more):
            drawing = figure.draw_still(view_of(session, **more), 1, None)[1]
            return [item for item, _ in drawing.targets]
        assert drawn() == [items[0].id, items[1].id]
        assert drawn(only=frozenset([items[1].id])) == [items[1].id]
        assert drawn(shows=EVERYTHING - {"measurements"}) == []


def coding_items(session):
    from lab.model import Category, Track
    return (Category(id="close", name="Close", color="#e06040"),
            Category(id="wide", name="Wide", color="#4080e0"),
            Track(id="size", name="size", categories=("close", "wide")),
            Annotation(source=session.source_id, track="size", category="close",
                       start=10, end=50))


class TestMoves:
    def test_the_frame_goes_through_all_of_the_stretch(self, session):
        view, move = view_of(session), Move(length=2, fps=60)
        frames = [move.at(view, number).scene.place[0] for number in range(move.count)]
        assert frames == list(range(120))

    def test_a_turn_can_be_played_in_a_loop(self, session):
        view, move = view_of(session), Move(figure.TURN, length=1, fps=24)
        looks = move.looks(view)
        steps = np.diff([look.yaw for look in looks] + [looks[0].yaw + 360])
        assert np.allclose(steps, 15)

    @pytest.mark.parametrize("name", VIEWS)
    def test_the_camera_arrives_at_a_view(self, session, name):
        view = view_of(session, Look(170, 10, 3.0, (40.0, 5.0)))
        move = Move(f"Goes to “{name}”", length=1, fps=10)
        assert move.camera in figure.CAMERA_MOVES
        looks = move.looks(view)
        assert looks[0] == view.look
        last = looks[-1]
        assert ((last.yaw - VIEWS[name][0]) % 360, last.pitch) == pytest.approx(
            (0, VIEWS[name][1]))
        assert last.zoom == pytest.approx(1) and last.shift == (0, 0)

    @pytest.mark.parametrize("size", [(1920, 1080), (1080, 1080), (1080, 1920)])
    def test_a_view_fits_into_every_video(self, session, size):
        session.history.add(*coding_items(session), text="Words")
        view = view_of(session, legend=True)
        move = Move(figure.TURN, length=2, fps=25)
        fitted, times, entries = figure.fitted(view, move, size)
        assert fitted.sheet.width() * times == pytest.approx(size[0])
        strip = figure.legend_height(entries, fitted.sheet.width())
        assert strip > 0
        assert (fitted.sheet.height() + strip) * times == pytest.approx(size[1])
        for number in range(move.count):
            assert fitted.sheet.contains(move.at(view, number).outline().box)

    def test_the_sheet_has_room_for_the_bar_but_not_for_nothing(self, session):
        view = view_of(session, bar=True)
        still, pixels, _ = figure.still(view, 1)
        assert still.sheet.contains(view.outline().box)
        assert still.sheet.width() - view.outline().box.width() == pytest.approx(40)
        near = replace(view, look=Look(35, 24, 8.0), whole=False)   # the block is all around
        assert figure.still(near, 2)[1] == (800, 600)


class TestTheWholeVolume:
    """A picture was once cut at three sides, because the view was from near."""

    NEAR = Look(35, 24, 6.0, (140.0, -60.0))

    @pytest.fixture
    def crowded(self, session):
        track = coding.add_track(session.history, "people")
        session.history.add(
            *[Annotation(source=session.source_id, track=track.id, start=start, end=start + 9,
                         label=f"Person {start}") for start in range(0, 110, 10)],
            *[Measurement(source=session.source_id, kind="time_span",
                          geometry={"start": start, "end": start + 50}) for start in range(0, 60, 5)],
            text="Many marks")
        return session

    @staticmethod
    def edges(view):
        block = view.block()
        return [block.place(*place) for line in block.edges() for place in line]

    def test_nothing_is_cut_in_a_picture(self, crowded):
        view, pixels, _ = figure.still(view_of(crowded, self.NEAR, bar=True, roomy=True), 2)
        assert view.sheet.contains(view.outline().box)
        assert all(view.sheet.contains(place) for place in self.edges(view))
        assert (view.look.yaw, view.look.pitch) == (35, 24)
        assert max(pixels) < 4000                       # and not eight times as large

    def test_nor_in_a_video(self, crowded):
        view, move = view_of(crowded, self.NEAR), Move(figure.TURN, length=1, fps=12)
        fitted, _, _ = figure.fitted(view, move, (640, 360))
        for number in range(move.count):
            turned = move.at(fitted, number)
            assert all(fitted.sheet.contains(place) for place in self.edges(turned))
            assert fitted.sheet.contains(turned.outline().box)

    def test_a_view_that_fits_stays_as_it_is(self, session):
        view = view_of(session, Look(35, 24, 0.8, (15.0, -20.0)))
        assert view.settled() is view

    def test_overlapping_spans_get_their_own_rows(self, crowded):
        drawing = view_of(crowded, shows=frozenset(["measurements"])).outline()
        assert drawing.rows == 10                       # 50 long, 5 apart
        spans, = (entries for entries in drawing._entries() if entries)
        for row in drawing._apart(spans):
            assert all(first[2] <= second[1] for first, second in zip(row, row[1:]))

    def test_unnamed_marks_say_how_long_they_are_or_nothing(self, session):
        session.history.add(
            Measurement(source=session.source_id, kind="time_span",
                        geometry={"start": 0, "end": 50}),
            Measurement(source=session.source_id, kind="point",
                        geometry={"frame": 20, "x": 10, "y": 10}), text="Marks")
        span, point = session.project.measurements.values()

        def names(roomy):
            drawing = view_of(session, roomy=roomy).outline()
            return drawing._name_of(span), drawing._name_of(point)
        assert names(True) == ("2 s", "")
        assert names(False) == ("Time span", "Point")

    @pytest.mark.parametrize("shape", [16 / 9, 1.0, 4 / 5])
    def test_a_picture_can_have_a_shape(self, crowded, shape):
        view = replace(view_of(crowded, legend=True), shape=shape, title="Night of the dead")
        view, (width, height), _ = figure.still(view, 2)
        assert width / height == pytest.approx(shape, abs=0.01)
        assert view.sheet.contains(view.outline().box)

    def test_a_title_stands_above_the_volume(self, session):
        plain, plain_drawing = figure.draw_still(view_of(session), 1, None)
        titled, drawing = figure.draw_still(replace(view_of(session), title="A title"), 1, None)
        more = titled.height() - plain.height()
        assert more > 20 and drawing.area == plain_drawing.area
        assert (pixels(titled)[:more, :, :3] < 100).any()
        assert (pixels(titled)[more:] == pixels(plain)).all()


class TestVideo:
    def test_the_pictures_follow_the_film(self, session, path, tmp_path):
        """From the front the video simply shows the film."""
        view = view_of(session, Look(*VIEWS["Front (x, y)"]), shows=frozenset())
        seen = []
        name = figure.save_video(path, tmp_path, "Video", view, Move(length=1.2, fps=10),
                                 (320, 240), FRAMES, lambda *step: seen.append(step))
        files = sorted(os.listdir(name))
        assert len(files) == 12 and seen[-1] == (120 + 11, 120 + 12)
        for file, frame in ((files[0], 0), (files[-1], 119)):
            picture = cv2.imread(os.path.join(name, file))[:, :, ::-1]
            expected = session.picture(session.source_id, frame)[10, 150]
            fitted, times, _ = figure.fitted(view, Move(length=1.2, fps=10), (320, 240))
            place = (fitted.block().place(0, 150, 10) - fitted.sheet.topLeft()) * times
            here = picture[int(place.y()), int(place.x())].astype(int)
            assert np.abs(here - expected).max() < 14

    def test_it_can_be_transparent(self, session, path, tmp_path):
        name = figure.save_video(path, tmp_path, "Video", view_of(session, ground=CLEAR),
                                 Move(length=0.5, fps=4), (200, 100), CLEAR_FRAMES)
        picture = cv2.imread(os.path.join(name, "frame_000000.png"), cv2.IMREAD_UNCHANGED)
        assert picture.shape == (100, 200, 4) and picture[0, 0, 3] == 0

    def test_an_mp4_has_every_picture(self, session, path, tmp_path):
        name = figure.save_video(path, tmp_path, "Video", view_of(session, bar=True),
                                 Move(figure.SWING, length=1, fps=10), (321, 241))
        film = cv2.VideoCapture(name)
        assert name.endswith(".mp4") and film.get(cv2.CAP_PROP_FRAME_COUNT) == 10
        assert film.get(cv2.CAP_PROP_FRAME_WIDTH) == 320
        film.release()

    @pytest.mark.parametrize("stop", [5, 125])
    def test_cancelling_leaves_nothing(self, session, path, tmp_path, stop):
        def progress(done, _total):
            if done >= stop:
                raise InterruptedError
        (tmp_path / "out").mkdir()
        with pytest.raises(InterruptedError):
            figure.save_video(path, tmp_path / "out", "Video", view_of(session),
                              Move(length=2, fps=10), (320, 240), progress=progress)
        assert os.listdir(tmp_path / "out") == []


class TestDialog:
    @pytest.fixture
    def dialog(self, session, path):
        with_shots(session)
        service = SliceService()
        service.show(path, SIZE, session.window, 80, 45)
        view = VolumeView(session, Tools(), service)
        view.resize(*VIEW)
        wait(lambda: service.volume is not None and not service.is_reading())
        made = FigureDialog(session, view.canvas, service)
        made._draw()
        yield made
        made.close()
        view.close()
        assert service.close()

    def test_a_picture_is_saved_in_the_background(self, session, dialog, tmp_path):
        saved = []
        dialog.saved = lambda title, paths: saved.append((title, paths))
        assert dialog.times.currentData() == 4
        dialog.save(str(tmp_path))
        wait(lambda: saved)
        (title, [path]), = saved
        assert title == "Picture" and os.path.basename(path) == "first 3D.png"
        assert QImage(path).width() == figure.still(dialog.view(), 4)[1][0]
        assert QImage(path).width() > 1500

    def test_a_video_is_saved_in_the_background(self, session, dialog, tmp_path):
        saved = []
        dialog.saved = lambda title, paths: saved.append((title, paths))
        dialog.kinds.setCurrentIndex(1)
        dialog.kind.setCurrentIndex(dialog.kind.findData(FRAMES))
        dialog.length.setValue(0.5)
        dialog.rate.setCurrentIndex(0)
        dialog.save(str(tmp_path))
        wait(lambda: saved, 30)
        assert len(os.listdir(saved[0][1][0])) == 12

    def test_a_video_in_which_nothing_moves_is_not_offered(self, dialog):
        dialog.kinds.setCurrentIndex(1)
        dialog._draw()
        save = dialog.buttons.button(dialog.buttons.StandardButton.Save)
        assert save.isEnabled()
        dialog.scan.setChecked(False)
        dialog._draw()
        assert not save.isEnabled() and "Nothing moves" in dialog.about.text()

    def test_the_backgrounds_match_the_kind_of_file(self, dialog):
        for kind, clear in ((CLEAR_FRAMES, True), (FRAMES, False)):
            dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
            assert (figure.GROUNDS[dialog.video_ground.currentData()].color is None) == clear

    def test_large_letters_need_no_larger_file(self, dialog):
        def width():
            return figure.still(dialog.view(), dialog.scale())[1][0]
        normal, sheet = width(), dialog.view().size[0]
        dialog.letters.setCurrentText("Large")
        assert dialog.view().size[0] == round(sheet / 1.35)
        assert width() == pytest.approx(normal, rel=0.08)

    def test_marks_are_hidden_in_the_picture_and_not_in_the_view(self, session, dialog):
        dialog.marks.boxes["cuts"].setChecked(False)
        dialog.marks.hide_all()
        assert "cuts" not in dialog.view().scene.shows
        assert dialog._scene.hidden == frozenset() and "cuts" in dialog._scene.shows

    def test_it_keeps_what_was_there_when_it_opened(self, session, dialog):
        before = dialog.view().scene
        session.history.add(*coding_items(session), text="Words")
        session.go_to(99)
        assert dialog.view().scene == before


def test_the_box_is_as_long_as_its_size_says():
    block = Block(Look(90, 0), (0, 0), 100, (1.6, 1.0, 2.0), (160, 90), (0, 100))
    assert [block.length(axis) for axis in "txy"] == [200, 160, 100]
