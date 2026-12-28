import numpy as np
import pytest

from lab import compare, stats
from lab.model import Group, Member, Shot, SourceRef
from tests.lab.projects import FILM, OTHER, project_with, two_films


@pytest.fixture
def project():
    """Shots of 1, 3 and 2 seconds at 25 fps, and 4 s at 50 fps."""
    members = [Member("shot", "A", name, 0, 1) for name in ("s0", "s1", "s2")]
    return project_with(
        SourceRef(id="A", **FILM), SourceRef(id="B", **{**OTHER, "fps": 50}),
        Shot(id="s0", source="A", start=0, end=25), Shot(id="s1", source="A", start=25, end=100),
        Shot(id="s2", source="A", start=100, end=150), Shot(id="s3", source="B", start=0, end=200),
        Group(id="g", name="One", code="A", members=tuple(members)),
        Group(id="h", name="Two", code="B", members=(Member("shot", "B", "s3", 0, 1),)))


def of(project, name, **values):
    return compare.numbers(project, compare.spans_of(project, project.groups[name]), **values)


def test_same_values_as_the_statistics(project):
    first = of(project, "g")
    assert first.stats == stats.describe([1, 3, 2])
    assert (first.sections, first.films, first.time) == (3, 1, 6)
    assert first.share == pytest.approx(100 * 150 / 1000)


def test_difference_and_ratio(project):
    rows = {row.name: row for row in compare.rows(of(project, "g"), of(project, "h"))}
    asl = rows["ASL (mean length)"]
    assert (asl.first, asl.second, asl.difference, asl.ratio) == (2, 4, 2, 2)
    change = stats.difference(of(project, "g").stats, of(project, "h").stats)
    assert asl.difference == change.asl
    alone = {row.name: row for row in compare.rows(of(project, "g"))}
    assert alone["ASL (mean length)"].second is None and alone["Films"].ratio is None


def test_overlapping_sections_count_their_time_once(project):
    result = compare.numbers(project, [("A", 0, 50), ("A", 25, 75)])
    assert result.time == 3 and result.stats.total == 4


def test_means_weigh_by_time_across_films(project):
    features = {"A": {"brightness": np.full(1000, 0.2)}, "B": {"brightness": np.full(4800, 0.8)}}
    spans = [("A", 0, 25), ("B", 0, 150)]           # one second and three
    assert compare.numbers(project, spans, features).means["brightness"] == pytest.approx(0.65)
    features["A"]["brightness"][:] = np.nan
    assert compare.numbers(project, spans, features).means["brightness"] == pytest.approx(0.8)
    assert compare.numbers(project, spans).means["brightness"] is None


def test_no_ratio_for_colours_around_zero(project):
    features = {name: {"green_red": np.full(5000, value)} for name, value in (("A", 1.), ("B", -2.))}
    row = compare.rows(of(project, "g", features=features), of(project, "h", features=features))[-1]
    assert (row.difference, row.ratio) == (-3, None)


def test_per_film():
    project = two_films()
    result = compare.per_film(project, project.groups["river"])
    assert [(source.id, numbers.sections) for source, numbers in result] == [("A", 1), ("B", 1)]


def test_alignments(project):
    spans = [("A", 25, 75), ("B", 100, 300)]        # 2 s from 1 s, 4 s from 2 s
    placed, length, unit = compare.aligned(project, spans, "start")
    assert [(p.start, p.end) for p in placed] == [(0, 0.5), (0, 1)] and (length, unit) == (4, "s")
    placed, length, _ = compare.aligned(project, spans, "time")
    assert length == 96 and placed[1].start == pytest.approx(2 / 96)
    placed, length, unit = compare.aligned(project, spans, "length")
    assert [(p.start, p.end) for p in placed] == [(0, 1), (0, 1)] and unit == "%"
    assert compare.aligned(project, [], "start")[0] == []


def test_equal_scale_is_seconds_not_frames(project):
    spans = [("A", 0, 50), ("B", 0, 200)]           # 2 s and 4 s
    (_, _, two), (_, _, four) = compare.box_sizes(project, spans)
    assert four == 2 * two
    assert len({depth for _, _, depth in compare.box_sizes(project, spans, "size")}) == 1
