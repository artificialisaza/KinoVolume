import math

import numpy as np
import pytest

from lab import LabError
from lab.model import LabProject, Shot, SourceRef
from lab.stats import (
    describe, difference, equal_parts, lengths, moving_average, select, trend)
from tests.lab.projects import FILM, OTHER, project_with


def shots_of(*frames, source="A", start=0):
    result = []
    for length in frames:
        result.append(Shot(source=source, start=start, end=start + length))
        start += length
    return result


class TestDescribe:
    def test_six_shots_by_hand(self):
        """2, 4, 4, 6, 8, 12 seconds: sum 36, mean 6."""
        result = describe([4, 2, 12, 6, 4, 8])
        assert (result.count, result.total, result.asl, result.msl) == (6, 36, 6, 5)
        # (-4)² + (-2)² + (-2)² + 0 + 2² + 6² = 16 + 4 + 4 + 0 + 4 + 36 = 64
        assert result.sd == pytest.approx(math.sqrt(64 / 6))
        assert (result.shortest, result.longest, result.spread) == (2, 12, 10)
        assert (result.quartile_1, result.quartile_3) == (4, 7.5)
        assert result.variation == pytest.approx(math.sqrt(64 / 6) / 6)
        assert result.per_minute == 10

    def test_one_and_none(self):
        assert (describe([5]).sd, describe([5]).asl) == (0, 5)
        empty = describe([])
        assert (empty.count, empty.total, empty.asl, empty.per_minute) == (0, 0, None, None)

    def test_no_length(self):
        with pytest.raises(LabError):
            describe([1, 0])


class TestSelect:
    def test_shots_that_are_cut_off_are_left_out(self):
        project = project_with(SourceRef(id="A", **FILM), *shots_of(100, 200, 300, 400))
        chosen = select(project, "A", 50, 700)
        assert [shot.start for shot in chosen.shots] == [100, 300]
        assert [shot.start for shot in chosen.left_out] == [0, 600]
        assert len(select(project, "A", 50, 700, with_partial=True).shots) == 4
        assert len(select(project, "A").shots) == 4
        assert select(project, "A", 100, 300).left_out == ()

    def test_seconds_across_films(self):
        project = project_with(SourceRef(id="A", **FILM), SourceRef(id="B", **OTHER))
        items = [*shots_of(50), *shots_of(48, source="B")]
        assert lengths(project, items) == pytest.approx([2.0, 2.002])

    def test_difference(self):
        change = difference(describe([4, 4]), describe([1, 3]))
        assert (change.asl, change.asl_percent, change.msl) == (-2, -50, -2)
        assert difference(describe([]), describe([1])) is None


class TestRhythm:
    def test_moving_average(self):
        assert moving_average([1, 2, 6, 4], 3).tolist() == pytest.approx([1.5, 3, 4, 5])
        assert moving_average([1, 2], 1).tolist() == [1, 2]
        with pytest.raises(LabError):
            moving_average([1, 2], 2)

    def test_trend(self):
        places = np.linspace(0, 6000, 50)
        values = 3 + 0.002 * places - 1e-7 * places ** 2
        curve = trend(places, values, 2)
        assert curve.fit == pytest.approx(1)
        assert curve([3000]) == pytest.approx([3 + 6 - 0.9])
        assert trend([0, 1, 2], [4, 4, 4], 1).fit == 1

    def test_too_few_shots(self):
        with pytest.raises(LabError, match="at least 4"):
            trend([1, 2, 3], [1, 2, 3], 3)


class TestEqualParts:
    def test_fractions_of_shots(self):
        """Shots of 4 and 2 s in two halves of 3 s: 3/4 shot, and 1/4 + 1."""
        first, second = equal_parts(shots_of(100, 50), 2, 25, 0, 150)
        assert (first.shots, first.asl) == (0.75, 4)
        assert (second.shots, second.asl) == (1.25, pytest.approx(3 / 1.25))
        assert (first.end, second.end) == (3, 6)

    def test_the_length_of_the_film_makes_no_difference(self):
        pattern = (60, 30, 90, 45, 45, 120, 30, 80)
        short = equal_parts(shots_of(*pattern), 7, 25, 0, sum(pattern))
        long = equal_parts(shots_of(*(3 * n for n in pattern)), 7, 25, 0, 3 * sum(pattern))
        assert [part.shots for part in short] == pytest.approx([part.shots for part in long])
        assert [3 * part.asl for part in short] == pytest.approx([part.asl for part in long])
        assert sum(part.shots for part in short) == pytest.approx(len(pattern))

    def test_nothing_known(self):
        parts = equal_parts(shots_of(50), 2, 25, 0, 100)
        assert (parts[1].shots, parts[1].asl) == (0, None)
        with pytest.raises(LabError):
            equal_parts([], 0, 25, 0, 100)


def test_a_project_without_shots():
    project = LabProject()
    project.sources["A"] = SourceRef(id="A", **FILM)
    assert describe(lengths(project, select(project, "A").shots)).count == 0
