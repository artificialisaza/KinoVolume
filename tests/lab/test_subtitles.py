"""Subtitle files as people have them, and what they do in a project."""

from fractions import Fraction

import pytest

from lab import LabError, charts, coding, imports, subtitles, tables, topics
from lab.history import History
from lab.model import Annotation, SourceRef
from tests.lab.projects import FILM, OTHER, project_with

SRT = """1
00:00:01,000 --> 00:00:02,500
<i>Good evening.</i>
Is anybody here?

2
00:00:04,000 --> 00:00:05,000
- Größe &amp; more
"""


def read(tmp_path, text, name="film.srt", encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return [(float(line.start), float(line.end), line.text) for line in subtitles.read(str(path))]


SAID = [(1, 2.5, "Good evening. Is anybody here?"), (4, 5, "- Größe & more")]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
@pytest.mark.parametrize("ends", ["\n", "\r\n", "\r"])
def test_subrip(tmp_path, encoding, ends):
    assert read(tmp_path, SRT.replace("\n", ends), encoding=encoding) == SAID


def test_webvtt(tmp_path):
    text = ("WEBVTT - a title\n\nSTYLE\n::cue { color: red }\n\nNOTE 00:00 --> 00:09 a remark\n\n"
            "first\n00:01.000 --> 00:02.500 align:start position:0%\n<v Ann>Good <b>evening</b>\n\n"
            "01:00:00.250 --> 01:00:01.000\n<c.loud>Late</c>\n")
    assert read(tmp_path, text, "film.vtt") == [(1, 2.5, "Ann: Good evening"),
                                                (3600.25, 3601, "Late")]


def test_without_the_empty_lines_and_out_of_order(tmp_path):
    text = ("1\n00:00:04,000 --> 00:00:05,000\nLater\n2\n00:00:01,000 --> 00:00:02,000\nFirst\n"
            "00:00:07,5 --> 00:00:08\n1984\n\n3\n00:00:09,000 --> 00:00:09,000\nNo time\n\n"
            "4\n00:00:10,000 --> 00:00:11,000\n\n")
    assert read(tmp_path, text) == [(1, 2, "First"), (4, 5, "Later"), (7.5, 8, "1984")]


def test_files_without_any(tmp_path):
    with pytest.raises(LabError, match="film.srt has no subtitles"):
        read(tmp_path, "Just a text\n")
    with pytest.raises(LabError, match="can't be opened"):
        subtitles.read(str(tmp_path / "no.srt"))


# -- in frames --------------------------------------------------------------------------


FILMS = SourceRef(id="A", **FILM), SourceRef(id="B", **OTHER)


def lines(*found):
    return [subtitles.Line(Fraction(start), Fraction(end), text) for start, end, text in found]


def test_the_frames_of_a_film():
    found, problems = subtitles.sections(lines((1, 2.5, "a"), (4, 5, "b")), FILMS[0])
    assert found == [(25, 62, "a"), (100, 125, "b")]
    assert problems == []


def test_moved_and_for_another_speed():
    said = lines((10, 12, "a"), (30, 31, "b"))
    found, _ = subtitles.sections(said, FILMS[0], shift=-1.2)
    assert [start for start, *_ in found] == [220, 720]
    # A copy with 24 instead of 25: everything comes a little earlier here
    found, _ = subtitles.sections(said, FILMS[0], made_for=24)
    assert [start for start, *_ in found] == [240, 720]


def test_what_overlaps_or_is_outside():
    said = lines((1, 4, "a"), (3, 5, "b"), (6, 7, "c"), (6, 8, "d"), (39, 60, "e"), (90, 91, "f"))
    found, problems = subtitles.sections(said, FILMS[0])
    assert found == [(25, 75, "a"), (75, 125, "b"), (150, 200, "c / d"), (975, 1000, "e")]
    assert len(problems) == 2
    assert "0:00:03, 0:00:06" in problems[0] and "outside the film" in problems[1]
    found, problems = subtitles.sections(said, FILMS[0], shift=-5)
    assert found == [(25, 75, "c / d"), (850, 1000, "e")]


# -- in the project ---------------------------------------------------------------------


@pytest.fixture
def history():
    return History(project_with(*FILMS))


def bring(history, said, source="A", name="Subtitles"):
    plan = imports.plan_subtitles(history.project, source, said, name)
    assert imports.apply(history, plan) == []
    return plan


def test_they_are_a_track_of_texts(history):
    bring(history, [(25, 63, "a"), (100, 125, "b")])
    (track,) = history.project.tracks.values()
    assert (track.name, track.kind, track.tags) == ("Subtitles", "text", (coding.SUBTITLES,))
    assert [item.label for item in history.project.in_source("annotations", "A")] == ["a", "b"]
    assert history.undo() == "Import subtitles"
    assert not history.project.tracks


def test_another_film_shares_the_track_and_another_language_does_not(history):
    bring(history, [(25, 63, "a")])
    bring(history, [(24, 48, "b")], source="B")
    assert len(history.project.tracks) == 1
    assert bring(history, [(25, 63, "a")]).same == 1
    bring(history, [(25, 63, "uno")])
    assert [track.name for track in history.project.tracks.values()] == ["Subtitles",
                                                                         "Subtitles 2"]


@pytest.mark.parametrize("said, name, words", [([], "Subtitles", "inside the film"),
                                               ([(1, 2, "a")], "  ", "needs a name")])
def test_what_cant_be_done(history, said, name, words):
    with pytest.raises(LabError, match=words):
        imports.plan_subtitles(history.project, "A", said, name)


def test_what_is_said_at_a_frame(history):
    bring(history, [(25, 63, "a"), (100, 125, "b")])
    (track,) = history.project.tracks.values()
    said = [coding.said_at(history.project, "A", frame, ()) for frame in (24, 25, 62, 63, 100)]
    assert said == [[], ["a"], ["a"], [], ["b"]]
    assert not coding.said_at(history.project, "A", 30, (track.id,))        # its track is hidden
    assert not coding.said_at(history.project, "B", 30, ())


def test_every_line_is_not_a_topic(history):
    """Charts of words would have a bar for each sentence of the film."""
    bring(history, [(25, 63, "a"), (100, 125, "b")])
    assert topics.topics(history.project, charts.new_spec("amounts")["of"]) == []
    history.add(Annotation(source="A", track=coding.add_track(history, "Mine").id, label="Mine",
                           start=0, end=9))
    assert [topic.name for topic in topics.topics(
        history.project, charts.new_spec("amounts")["of"])] == ["Mine"]
    assert "a" in tables.observations(history.project).column("label")
