"""Sections that a program found, and what people do with them."""

import pytest

from lab import charts, coding, figures, imports, tables
from lab.history import History
from lab.model import Annotation, Category, Group, Member, SourceRef, Track
from tests.lab.projects import FILM, project_with


@pytest.fixture
def history():
    return History(project_with(
        SourceRef(id="A", **FILM),
        Category(id="speech", name="Speech", color="#56b4e9", key="1"),
        Category(id="noise", name="Noise", color="#999999", key="2"),
        Track(id="T", name="Sound", categories=("speech", "noise"))))


def put(history, *found):
    return coding.put_found(history, "T", "A", [(start, end, "speech", sure)
                                                for start, end, sure in found])


def sections(history):
    return [(item.start, item.end, item.origin, item.confidence)
            for item in history.project.in_source("annotations", "A")]


def one(history, start):
    return next(item for item in history.project.annotations.values() if item.start == start)


def test_they_are_marked(history):
    assert put(history, (10, 20, 0.5), (40, 60, 0.91234)) == 2
    assert sections(history) == [(10, 20, "auto", 0.5), (40, 60, "auto", 0.912)]


def test_a_new_search_replaces_them(history):
    put(history, (10, 20, 0.5), (40, 60, 0.9))
    same = one(history, 40).id
    assert put(history, (12, 20, 0.4), (40, 60, 0.8)) == 2
    assert sections(history) == [(12, 20, "auto", 0.4), (40, 60, "auto", 0.8)]
    assert one(history, 40).id == same
    history.undo()
    assert sections(history) == [(10, 20, "auto", 0.5), (40, 60, "auto", 0.9)]


def test_what_people_made_or_touched_stays(history):
    put(history, (10, 20, 0.5), (40, 60, 0.9), (70, 80, 0.9), (90, 95, 0.9), (100, 110, 0.9))
    history.add(Annotation(source="A", track="T", category="noise", start=200, end=300))
    coding.confirm(history, [one(history, 10).id])
    history.change(one(history, 40).id, start=45)               # corrected: it is theirs now
    history.change(one(history, 70).id, note="A whisper")
    ref = one(history, 90)
    history.add(Group(name="river", members=(Member("annotation", "A", ref.id, 90, 95),)))
    put(history, (0, 400, 0.6))
    assert sections(history) == [
        (0, 10, "auto", 0.6), (10, 20, "manual", 1.0), (20, 45, "auto", 0.6),
        (45, 60, "manual", 1.0), (60, 70, "auto", 0.6), (70, 80, "auto", 0.9),
        (80, 90, "auto", 0.6), (90, 95, "auto", 0.9), (95, 200, "auto", 0.6),
        (200, 300, "manual", 1.0), (300, 400, "auto", 0.6)]


@pytest.mark.parametrize("values", [{"end": 30}, {"start": 12}, {"category": "noise"},
                                    {"label": "He sings"}])
def test_a_correction_makes_them_ones_own(history, values):
    put(history, (10, 20, 0.5))
    history.change(one(history, 10).id, **values)
    item = next(iter(history.project.annotations.values()))
    assert (item.origin, item.confidence) == ("manual", 1.0)
    history.undo()
    assert sections(history) == [(10, 20, "auto", 0.5)]


def test_a_note_doesnt(history):
    put(history, (10, 20, 0.5))
    history.change(one(history, 10).id, note="Is it?", tags=("ask",))
    assert one(history, 10).origin == "auto"


def test_the_same_word_on_the_same_stretch_confirms(history):
    put(history, (10, 20, 0.5))
    coding.code_spans(history, "T", [("A", 10, 20)], "speech")
    assert sections(history) == [(10, 20, "manual", 1.0)]


def test_a_part_that_is_left_over_is_still_unconfirmed(history):
    put(history, (10, 50, 0.5))
    coding.code_spans(history, "T", [("A", 20, 30)], "noise")
    assert sections(history) == [(10, 20, "auto", 0.5), (20, 30, "manual", 1.0),
                                 (30, 50, "auto", 0.5)]


def test_which_ones_are_left_to_check(history):
    put(history, (10, 20, 0.5), (40, 60, 0.9), (70, 80, 0.9))
    first, second, third = (one(history, start) for start in (10, 40, 70))
    assert coding.to_check(history.project, second) == [third.id, first.id]
    coding.confirm(history, [third.id])
    assert coding.to_check(history.project, second) == [first.id]


def test_tables_say_so_and_come_back_the_same(history, tmp_path):
    put(history, (10, 20, 0.5))
    history.add(Annotation(source="A", track="T", category="noise", start=200, end=300))
    table = tables.observations(history.project)
    assert table.column("origin") == ["auto", "manual"]
    assert table.column("confidence") == [0.5, 1.0]
    path = str(tmp_path / "observations.csv")
    tables.write_csv(table, path)
    found = imports.plan(History(project_with(SourceRef(id="A", **FILM))).project,
                         [tables.read(path)])
    made = [item for item in found.new if isinstance(item, Annotation)]
    assert [(item.origin, item.confidence) for item in made] == [("auto", 0.5), ("manual", 1.0)]


@pytest.mark.parametrize("kind", ["categories", "amounts", "together"])
def test_charts_say_how_many_nobody_checked(history, kind):
    def notes():
        spec = charts.new_spec(kind)
        return "\n".join(text.get_text() for text in figures.figure(spec, charts.tables_for(
            history.project, {}, spec)).texts)
    history.add(Category(id="night", name="Night", color="#334455"),
                Track(id="U", name="Time of day", categories=("night",)),
                Annotation(source="A", track="U", category="night", start=0, end=500))
    put(history, (10, 20, 0.5), (40, 60, 0.9))
    assert "2 sections were found automatically" in notes()
    coding.confirm(history, list(history.project.annotations))
    assert "automatically" not in notes()
