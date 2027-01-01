"""The matrix by hand: four shots and five columns, with blanks and an overlap."""

import math
import random

import numpy as np
import pytest

from lab import LabError, tables
from lab.measure import covered, common
from lab.model import Annotation, Category, Group, Member, Shot, SourceRef, Track
from tests.lab.projects import project_with

COLUMNS = ("brightness", "scale=near", "scale=far", "place=sea", "theme=one")


def film(name="A"):
    return SourceRef(id=name, name=f"{name}.mp4", fingerprint=name, fps=10, frame_count=100,
                     width=100, height=100)


def example():
    """Shots of 20, 10, 40 and 30 frames.

    "near" 0–15 and 10–30 overlap for five frames, "far" 40–60; nobody coded the last shot
    in "scale", nor the first two in "place".  The group holds 5–10 and 65–100.
    """
    return project_with(
        film(),
        *(Shot(id=f"s{start}", source="A", start=start, end=end)
          for start, end in ((0, 20), (20, 30), (30, 70), (70, 100))),
        Category(id="near", name="near"), Category(id="far", name="far"),
        Category(id="sea", name="sea"),
        Track(id="scale", name="scale", categories=("near", "far")),
        Track(id="place", name="place", categories=("sea",)),
        *(Annotation(id=f"a{start}", source="A", track=track, category=word, start=start, end=end)
          for track, word, start, end in (
              ("scale", "near", 0, 15), ("scale", "near", 10, 30), ("scale", "far", 40, 60),
              ("place", "sea", 50, 90))),
        Group(id="one", name="one", code="A", members=(
            Member("span", "A", "", 5, 10), Member("span", "A", "", 65, 100))))


def light():
    """10 and 30 in turn in the first shot, nothing in the second, then 4 and 1."""
    values = np.full(100, np.nan)
    values[0:20:2], values[1:20:2] = 10, 30
    values[30:70] = 4
    values[70:100] = 1
    values[75] = 31                     # one bright frame: 2 on average
    return {"A": {"brightness": values}}


def cells(table, names=COLUMNS):
    places = [table.columns.index(name) for name in names]
    return [[row[place] for place in places] for row in table.rows]


def test_each_cell_as_calculated_by_hand():
    assert cells(tables.matrix(example(), features=light())) == [
        [20.0, 1.0, 0.0, None, 0.25],
        [None, 1.0, 0.0, None, 0.0],
        [4.0, 0.0, 0.5, 0.5, 0.125],
        [2.0, None, None, pytest.approx(2 / 3), 1.0]]


@pytest.mark.parametrize("combine, first, last", [
    ("mean", 20, 2), ("median", 20, 1), ("lowest", 10, 1), ("highest", 30, 31),
    ("variation", 10, math.sqrt(29))])
def test_ways_to_combine_the_values_of_a_unit(combine, first, last):
    column = tables.matrix(example(), features=light(), combine=combine).column("brightness")
    assert column == [pytest.approx(first), None, pytest.approx(4 if combine != "variation" else 0),
                      pytest.approx(last)]
    with pytest.raises(LabError):
        tables.matrix(example(), features=light(), combine="nonsense")


def test_an_overlap_is_split_by_time():
    """Two words at the same time: each has the share that it covers."""
    project = example()
    extra = Annotation(id="more", source="A", track="scale", category="far", start=0, end=5)
    project.annotations["more"] = extra
    row = cells(tables.matrix(project), ("scale=near", "scale=far"))[0]
    assert row == [1.0, 0.25]


def test_scales_leave_blanks_blank():
    table = tables.matrix(example(), features=light())
    for scale, wanted in (("0-1", [1, None, 1 / 9, 0]),
                          ("z", [(20 - 26 / 3) / math.sqrt(584 / 9), None,
                                 (4 - 26 / 3) / math.sqrt(584 / 9),
                                 (2 - 26 / 3) / math.sqrt(584 / 9)])):
        result = tables.scaled(table, scale)
        name = f"brightness ({scale})"
        assert name in result.columns and "brightness" not in result.columns
        assert result.column(name) == [value if value is None else pytest.approx(value)
                                       for value in wanted]
        assert result.column("number") == [1, 2, 3, 4]      # where a row is has no scale
        assert result.column("unit_id") == table.column("unit_id")
    assert tables.scaled(table, "none") is table
    assert tables.scaled(tables.matrix(example(), sources=()), "z").rows == []


def test_shares_are_those_of_the_plain_calculation():
    """Many random sections and units against the simple way with intervals."""
    chance = random.Random(3)

    def spans(count):
        starts = [chance.randrange(95) for _ in range(count)]
        return [(start, start + chance.randint(1, 5 if count > 3 else 60)) for start in starts]
    for count in (0, 1, 2, 7, 30):
        for _ in range(40):
            known = spans(count)
            units = spans(6)
            wanted = [covered(common(known, [unit])) / covered([unit]) for unit in units]
            assert tables._shares(known, np.array(units)).tolist() == wanted


def test_a_long_film_doesnt_take_long():
    import time
    from dataclasses import replace
    cuts = range(0, 90001, 30)
    project = project_with(
        replace(film(), frame_count=90000),
        *(Shot(id=f"s{a}", source="A", start=a, end=b) for a, b in zip(cuts, cuts[1:])),
        *(Category(id=f"c{i}", name=f"c{i}") for i in range(8)),
        Track(id="t", name="t", categories=tuple(f"c{i}" for i in range(8))),
        *(Annotation(id=f"a{a}", source="A", track="t", category=f"c{a % 8}", start=a, end=a + 40)
          for a in range(0, 89000, 50)))
    begun = time.process_time()
    assert len(tables.matrix(project).rows) == 3000
    assert time.process_time() - begun < 1.0
