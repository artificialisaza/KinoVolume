"""One picture for a section: what goes in, what comes out, and the order of many."""

import numpy as np
import pytest

from lab import pictures
from lab.model import LabProject, SourceRef
from lab.pictures import (
    AVERAGE, BRIGHTEST, DIFFERENCE, FIRST, LAST, MIDDLE, MOVEMENT, MOVEMENT_STEADY)

GREY = np.full((48, 64, 3), 100, np.uint8)


def film(*pictures_):
    return lambda frame: pictures_[frame]


def walking(frames=40, step=2):
    """A white square that goes to the right over a grey ground."""
    result = []
    for index in range(frames):
        picture = GREY.copy()
        picture[20:30, 2 + step * index % 50:12 + step * index % 50] = 255
        result.append(picture)
    return film(*result)


class TestWhichFrames:
    def test_the_stills(self):
        for kind, frame in ((FIRST, 10), (MIDDLE, 14), (LAST, 19)):
            assert pictures.Making(kind, 10, 20, 25).frames == [frame]
        assert pictures.Making(MIDDLE, 7, 8, 25).frames == [7]

    def test_an_average_takes_them_at_equal_distances(self):
        assert pictures.Making(AVERAGE, 5, 15, 25).frames == list(range(5, 15))
        frames = pictures.Making(AVERAGE, 0, 1000, 25, most=10).frames
        assert frames == list(range(50, 1000, 100))

    def test_a_section_of_one_frame(self):
        for kind in pictures.KINDS:
            assert pictures.make(film(GREY), kind, 0, 1, 25) is not None

    def test_nothing_is_no_section(self):
        with pytest.raises(ValueError):
            pictures.Making(AVERAGE, 5, 5, 25)

    @pytest.mark.parametrize("fps, apart", [(24, 2), (25, 2), (60, 5), (10, 1)])
    def test_movement_compares_a_twelfth_of_a_second(self, fps, apart):
        making = pictures.Making(MOVEMENT, 0, 400, fps, most=10)
        assert {later - first for later, firsts in making._partners.items()
                for first in firsts} == {apart}
        assert making.frames == sorted(set(making.frames))
        assert len(making.frames) <= 11

    def test_no_pair_crosses_a_cut(self):
        making = pictures.Making(MOVEMENT, 0, 40, 25, cuts=[0, 20], most=1000)
        pairs = [(first, later) for later, firsts in making._partners.items() for first in firsts]
        assert (17, 19) in pairs and (20, 22) in pairs
        assert not any(first < 20 <= later for first, later in pairs)


class TestThePictures:
    def test_the_average(self):
        read = film(GREY, GREY + 10, GREY + 20)
        made = pictures.make(read, AVERAGE, 0, 3, 25)
        assert (made.picture == 110).all() and made.looked_at == 3

    def test_the_brightest(self):
        left, right = GREY.copy(), GREY.copy()
        left[:, :5], right[:, -5:] = 250, 240
        made = pictures.make(film(left, right), BRIGHTEST, 0, 2, 25).picture
        assert (made[:, :5] == 250).all() and (made[:, -5:] == 240).all() and made[0, 30, 0] == 100

    def test_the_difference_has_no_sign(self):
        first, last = GREY.copy(), GREY.copy()
        first[0], last[1] = 200, 200
        made = pictures.make(film(first, GREY, last), DIFFERENCE, 0, 3, 25).picture
        assert (made[:2] == 100).all() and not made[2:].any()

    def test_the_difference_of_one_frame_is_black(self):
        assert not pictures.make(film(GREY), DIFFERENCE, 0, 1, 25).picture.any()

    def test_frames_that_cant_be_read_are_left_out(self):
        assert (pictures.make(film(GREY, None, GREY), AVERAGE, 0, 3, 25).picture == 100).all()
        for kind in pictures.KINDS:
            assert pictures.make(film(None, None), kind, 0, 2, 25) is None
        assert pictures.make(film(GREY, None), DIFFERENCE, 0, 2, 25) is None

    def test_smaller_when_wanted(self):
        assert pictures.make(film(GREY), MIDDLE, 0, 1, 25, width=32).picture.shape == (24, 32, 3)


class TestMovement:
    def test_it_is_where_something_moves(self):
        made = pictures.make(walking(), MOVEMENT, 0, 40, 25)
        assert made.heat[25, 5:50].min() > 0.02 and made.heat[:12].max() < 0.01
        assert made.strongest() > 0.05

    def test_nothing_moves(self):
        made = pictures.make(film(*[GREY] * 20), MOVEMENT, 0, 20, 25)
        assert made.strongest() == 0 and made.looked_at == 18
        assert made.painted().shape == GREY.shape

    def test_a_cut_isnt_movement_even_if_nobody_marked_it(self):
        dark, light = np.zeros_like(GREY), np.full_like(GREY, 255)
        made = pictures.make(film(*[dark] * 10, *[light] * 10), MOVEMENT, 0, 20, 25)
        assert made.strongest() == 0

    def test_flicker_isnt_movement(self):
        frames = [np.uint8(GREY * (1.0 if index % 4 < 2 else 1.08)) for index in range(20)]
        assert pictures.make(film(*frames), MOVEMENT, 0, 20, 25).strongest() < 0.01

    def test_a_moving_camera_is_taken_out(self):
        rng = np.random.default_rng(3)
        ground = np.kron(rng.integers(0, 255, (30, 60, 3), np.uint8), np.ones((8, 8, 1), np.uint8))
        read = film(*(ground[:160, 3 * index:3 * index + 240] for index in range(20)))
        moving = pictures.make(read, MOVEMENT, 0, 20, 25)
        steady = pictures.make(read, MOVEMENT_STEADY, 0, 20, 25)
        assert steady.looked_at > 0
        assert steady.heat[20:-20, 20:-20].mean() < 0.2 * moving.heat[20:-20, 20:-20].mean()


class TestTheScale:
    def test_round_ends(self):
        assert [round(pictures.scale_end([value]), 4) for value in (0.013, 0.05, 0.051, 0.3, 0.9)] \
            == [0.02, 0.05, 0.1, 0.5, 1.0]
        assert pictures.scale_end([]) == pictures.scale_end([0.0]) == 0.01

    def test_one_dissolve_doesnt_take_the_colour_from_the_others(self):
        assert pictures.scale_end([0.02] * 9 + [0.6]) == pytest.approx(0.02)

    def test_the_colours_get_lighter_and_little_movement_shows_the_still(self):
        colors = pictures.scale_colors(20).astype(int).sum(axis=1)
        assert (np.diff(colors[3:]) > 0).all()
        still = np.zeros((4, 4, 3), np.uint8)
        still[:2] = 200
        painted = pictures.heated(still, np.zeros((4, 4), np.float32), 0.1)
        assert (painted[:2] == 90).all() and not painted[2:].any()
        full = pictures.heated(still, np.full((4, 4), 0.3, np.float32), 0.1)
        assert (full == full[0, 0]).all()       # beyond the end: the last colour


class TestTheOrder:
    @pytest.fixture
    def project(self):
        project = LabProject()
        for name in ("b", "a"):
            source = SourceRef(id=name, name=name, fps=25, frame_count=100, width=64, height=48)
            project.sources[name] = source
        return project

    SPANS = [("a", 50, 100), ("b", 25, 50), ("b", 0, 25)]

    def ordered(self, project, measure, falling=False, series=None, names=()):
        found = pictures.values(project, self.SPANS, series or {}, measure, names)
        return pictures.in_order(found, falling)

    def test_time_goes_film_by_film(self, project):
        assert self.ordered(project, pictures.TIME) == [2, 1, 0]
        assert self.ordered(project, pictures.TIME, True) == [0, 1, 2]

    def test_length(self, project):
        assert self.ordered(project, pictures.LENGTH, True) == [0, 1, 2]
        assert pictures.values(project, self.SPANS, {}, pictures.LENGTH) == [2.0, 1.0, 1.0]

    def test_words_and_those_without_last(self, project):
        for falling in (False, True):
            assert self.ordered(project, pictures.NAME, falling, names=("", "sea", "Car"))[-1] == 0
        assert self.ordered(project, pictures.NAME, names=("", "sea", "Car")) == [2, 1, 0]

    def test_a_measure_is_the_mean_of_the_table(self, project):
        light = np.full(100, np.nan)
        light[:25], light[25:40] = 0.2, 0.6
        series = {"b": {"brightness": light}}
        found = pictures.values(project, self.SPANS, series, "brightness")
        assert found == [None, pytest.approx(0.6), pytest.approx(0.2)]
        assert self.ordered(project, "brightness", series=series) == [2, 1, 0]

    def test_hue(self, project):
        a, b = np.zeros(100), np.zeros(100)
        a[:25], b[25:50] = 20, 30
        series = {"b": {"green_red": a, "blue_yellow": b},
                  "a": {"green_red": np.ones(100), "blue_yellow": np.ones(100)}}
        assert pictures.values(project, self.SPANS, series, pictures.HUE) == [None, 90.0, 0.0]

    def test_which_measures_there_are(self):
        assert list(pictures.measures({"brightness"})) == ["time", "length", "name", "brightness"]
        assert "hue" in pictures.measures({"green_red", "blue_yellow"})
