"""Topics: groups, words and labels with the same name in several films."""

from fractions import Fraction

import pytest

from lab import coding, topics
from lab.history import History
from lab.model import Annotation, LabProject, Measurement, Shot, SourceRef


@pytest.fixture
def films():
    project = LabProject()
    history = History(project)
    first = SourceRef(name="a.mp4", fps=Fraction(25), frame_count=1000, width=160, height=90)
    second = SourceRef(name="b.mp4", fps=Fraction(10), frame_count=500, width=160, height=90)
    history.add(first, second, text="films")
    return history, first, second


def by_name(found):
    return {topic.name: topic for topic in found}


def test_words_and_labels_written_alike_are_one_topic(films):
    history, first, second = films
    track = coding.add_track(history, "Things")
    door = coding.add_category(history, track.id, "Door")
    history.add(
        Annotation(source=first.id, track=track.id, category=door.id, start=0, end=100),
        Measurement(source=second.id, kind="time_span", label=" door ",
                    geometry={"start": 10, "end": 30}),
        Shot(source=second.id, start=30, end=60, label="Doors"), text="x")
    found = by_name(topics.topics(history.project))
    assert set(found) == {"Door", "Doors"}          # only alike, never merely similar
    assert found["Door"].sources() == [first.id, second.id]
    assert found["Door"].color == door.color
    assert [topic.name for topic in topics.topics(history.project, track.id)] == ["Door"]
    assert "Doors" in by_name(topics.topics(history.project, topics.LABELS))


def test_what_overlaps_is_counted_once(films):
    history, first, second = films
    track = coding.add_track(history, "Things")
    door = coding.add_category(history, track.id, "Door")
    history.add(*[Measurement(source=first.id, kind="time_span", label="Door",
                              geometry={"start": start, "end": end})
                  for start, end in ((0, 100), (50, 150), (200, 250))], text="x")
    topic, = topics.topics(history.project)
    totals = topics.totals(history.project, topic, first.id)
    assert (totals.count, totals.time, totals.share) == (3, 8.0, 0.2)
    assert totals.mean == pytest.approx(10 / 3)
    nothing = topics.totals(history.project, topic, second.id)
    assert (nothing.count, nothing.time, nothing.mean) == (0, 0.0, None)
    assert door.id not in {entry.id for entry in topics.topics(history.project)}


def test_links_in_order_and_every_one(films):
    history, first, second = films
    history.add(*[Shot(source=source.id, start=start, end=start + 10, label="Sea")
                  for source, starts in ((first, (0, 100, 200)), (second, (50, 90)))
                  for start in starts], text="x")
    topic, = topics.topics(history.project)
    pairs = [(a.start, b.start) for a, b in topics.links(topic)]
    assert pairs == [(0, 50), (100, 90)]
    assert len(topics.links(topic, topics.EVERY)) == 6


def test_covered():
    assert topics.covered([]) == 0
    assert topics.covered([(10, 20), (0, 5), (18, 30), (19, 21)]) == 25
