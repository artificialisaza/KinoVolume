from dataclasses import FrozenInstanceError, replace

import pytest

from lab import LabError
from lab.model import (
    Annotation, Category, Group, LabProject, Measurement, Member, Shot, SourceRef, Track,
    VolumeRef)
from tests.lab.projects import FILM, project_with, two_films


def test_every_item_has_an_id_and_times():
    first, second = SourceRef(**FILM), SourceRef(**FILM)
    assert first.id != second.id
    assert first.created == first.modified != ""
    with pytest.raises(FrozenInstanceError):
        first.width = 5
    later = first.changed(note="x")
    assert (later.id, later.created, later.note) == (first.id, first.created, "x")


@pytest.mark.parametrize("make, words", [
    (lambda: Shot(source="A", start=10, end=10), "before it has begun"),
    (lambda: Shot(source="A", start=-1, end=10), "before the film"),
    (lambda: Shot(source="A", start=1.5, end=10), "whole numbers"),
    (lambda: Shot(source="A", start=0, end=1, confidence=2), "between 0 and 1"),
    (lambda: Annotation(source="A", track="t", start=9, end=3, label="Sky"), "Sky"),
    (lambda: Category(name=" "), "needs a name"),
    (lambda: Category(name="x", color="red"), "isn't a colour"),
    (lambda: Track(name="x", kind="other"), "isn't a kind"),
    (lambda: SourceRef(**{**FILM, "frame_count": 0}), "no frames"),
    (lambda: SourceRef(**{**FILM, "fps": 0}), "frame rate"),
    (lambda: VolumeRef(source="A", start=0, end=9, skip=0), "skip"),
    (lambda: Measurement(source="A", kind="length", geometry={}), "isn't a kind"),
    (lambda: Measurement(source="A", kind="point", geometry={"frame": 0, "x": 1}), "y is missing"),
    (lambda: Measurement(source="A", kind="line", geometry={"frame": 0, "points": [[0, 0]]}),
     "needs 2 points"),
    (lambda: Measurement(source="A", kind="motion_slope", geometry={
        "axis": "x", "at": 0, "points": [[5, 0], [5, 9]]}), "different moments"),
    (lambda: Member("shot", "A"), "refers to nothing"),
    (lambda: Group(name="x", code="LONG"), "three characters"),
])
def test_impossible_values_are_refused(make, words):
    with pytest.raises(LabError, match=words):
        make()


def _measure(kind, **geometry):
    return Measurement(source="A", kind=kind, geometry=geometry)


@pytest.mark.parametrize("item, words", [
    (Shot(source="A", start=0, end=1001), "1000"),
    (Shot(source="C", start=0, end=1), "film isn't in the project"),
    (_measure("region", frame=0, x=600, y=0, width=41, height=5), "outside the picture"),
    (_measure("point", frame=0, x=-1, y=0), "outside the picture"),
    (_measure("motion_slope", axis="y", at=5, points=[[0, 5], [9, 361]]), "outside the picture"),
    (Annotation(source="A", track="other", start=0, end=1), "track"),
    (Annotation(source="A", track="notes", category="close", start=0, end=1), "category"),
    (VolumeRef(source="A", start=0, end=9, crop=(600, 0, 100, 10)), "crop"),
    (Group(name="g", members=(Member("shot", "B", "s1"),)), "another film"),
    (Group(name="g", members=(Member("shot", "A", "gone"),)), "missing"),
    (Track(name="Other", categories=("close",)), "another track"),
])
def test_items_must_fit_the_project(item, words):
    with pytest.raises(LabError, match=words):
        two_films().check(item)


def test_a_film_cant_become_shorter_than_its_data():
    project = two_films()
    with pytest.raises(LabError, match="after its last frame"):
        project.check(replace(project.sources["A"], frame_count=300))


def test_time_of_measurements():
    slope = two_films().measurements["m1"]
    assert (slope.start, slope.end) == (10, 111)
    assert slope.corners() == [(30, 100), (330, 100)]
    point = _measure("point", frame=7, x=1, y=2)
    assert (point.start, point.end) == (7, 8)
    span = _measure("time_span", start=7, end=20)
    assert (span.start, span.end, span.corners()) == (7, 20, [])


def test_a_volume_knows_its_frames():
    volume = VolumeRef(source="A", start=100, end=106, skip=2)
    assert [volume.time_map().frame_at(i) for i in range(3)] == [100, 102, 104]
    assert VolumeRef(source="A", start=100, end=107, skip=2).time_map().layers == 4


def test_the_same_id_twice():
    project = project_with(SourceRef(id="A", **FILM))
    project.shots["A"] = Shot(id="A", source="A", start=0, end=5)
    with pytest.raises(LabError, match="same id"):
        project.check_all()


def test_a_member_follows_its_item():
    project = two_films()
    member = project.groups["river"].members[0]
    project.shots["s1"] = replace(project.shots["s1"], end=300)
    assert project.span_of(member) == (0, 300)
    assert LabProject().find("x") is None
