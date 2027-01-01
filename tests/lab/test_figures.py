import json
import os

import cv2
import numpy as np
import pytest

from lab import charts, figures, store
from lab.model import Annotation, Category, Group, Member, Shot, SourceRef, Track
from lab.sound import TONES, Sound
from tests.lab.projects import FILM, OTHER, project_with
from tests.lab.test_store import GOLDEN

NAMES = ("brightness", "lightness", "green_red", "blue_yellow", "motion")


def features(project):
    """Values that differ from shot to shot, for each film."""
    result = {}
    for source in project.sources.values():
        frames = np.arange(source.frame_count)
        result[source.id] = {name: 10.0 + 5 * index + np.sin(frames / 50)
                             for index, name in enumerate(NAMES)}
    return result


def coded():
    """Five shots of 1, 2, 3, 4 and 6 s, a sixth in another film, and words in two tracks."""
    cuts = (0, 25, 75, 150, 250, 400)
    return project_with(
        SourceRef(id="A", **FILM), SourceRef(id="B", **OTHER),
        *(Shot(id=str(number), source="A", start=start, end=end)
          for number, (start, end) in enumerate(zip(cuts, cuts[1:]), 1)),
        Shot(id="6", source="B", start=0, end=240), Shot(id="7", source="B", start=240, end=480),
        Category(id="near", name="near", color="#e06040"), Category(id="far", name="far"),
        Category(id="sea", name="sea"),
        Track(id="scale", name="scale", categories=("near", "far")),
        Track(id="place", name="place", categories=("sea",)),
        Annotation(id="a1", source="A", track="scale", category="near", start=0, end=100),
        Annotation(id="a2", source="A", track="scale", category="far", start=100, end=200),
        Annotation(id="a3", source="A", track="place", category="sea", start=75, end=200),
        Annotation(id="a4", source="A", track="place", category="sea", start=150, end=200),
        Group(id="one", name="one", code="A", members=(Member("span", "A", "", 0, 160),)),
        Group(id="two", name="two", code="B", members=(
            Member("shot", "A", "5", 250, 400), Member("span", "B", "", 0, 480))))


def draw(project, kind, with_features=True, **values):
    spec = charts.new_spec(kind, **values)
    known = features(project) if with_features else {}
    heard = sounds(project) if with_features else None
    drawn = figures.figure(spec, charts.tables_for(project, known, spec, heard))
    figures.pixels(drawn, 700)
    return drawn


def sounds(project):
    """Every film as a tone that rises through all semitones."""
    found = {}
    for source in project.sources.values():
        found[source.id] = sound = Sound(source.frame_count)
        frames = np.arange(source.frame_count)
        sound.tones[frames, frames * TONES // source.frame_count] = 200
        sound.values["loudness"][:] = np.linspace(-50, -10, source.frame_count)
    return found


def words(drawn):
    from matplotlib.text import Text
    return " ".join(text.get_text().replace("\n", " ") for text in drawn.findobj(Text))


@pytest.mark.parametrize("look", charts.LOOKS)
@pytest.mark.parametrize("kind", charts.KINDS)
def test_every_chart_of_the_golden_project(kind, look):
    project = store.load(str(GOLDEN[store.VERSION]))
    drawn = draw(project, kind, look=look)
    picture = figures.pixels(drawn, 500)
    assert picture.shape[1] == 500 and picture[..., :3].std() > 5
    assert "n = " in words(drawn) or not drawn.marks
    if kind not in ("together", "groups"):      # what these need, it doesn't have
        assert drawn.marks, words(drawn)


@pytest.mark.parametrize("kind", charts.KINDS)
def test_without_data_the_chart_explains(kind):
    for project in (project_with(), project_with(SourceRef(id="A", **FILM))):
        drawn = draw(project, kind, with_features=False)
        assert drawn.marks == [] and not drawn.axes
        assert any(word in words(drawn).lower() for word in ("need", "analyse", "no film"))


def test_specs_of_other_versions_and_with_nonsense():
    project = coded()
    tables = charts.tables_for(project, features(project))
    for spec in ({}, None, {"kind": "hologram"}, {"kind": "lengths", "version": 99}):
        assert "another version" in words(figures.figure(spec, tables))
    odd = {"kind": "shot_lengths", "window": 8, "degree": "x", "look": 3, "size": None,
           "span": [5, 1], "sources": "A", "later": 1}
    assert len(figures.figure(odd, tables).marks) == 7
    assert charts.complete(odd)["later"] == 1 and charts.complete(odd)["window"] == 9


def test_specs_are_plain_json():
    for kind in charts.KINDS:
        spec = charts.new_spec(kind)
        assert json.loads(json.dumps(spec)) == spec == charts.complete(spec)


def test_bars_are_shots():
    drawn = draw(coded(), "shot_lengths", sources=["A"])
    assert [mark.items for mark in drawn.marks] == [(str(n),) for n in range(1, 6)]
    assert [mark.box[3] for mark in drawn.marks] == [1, 2, 3, 4, 6]
    assert drawn.marks[4].box[:2] == (10, 16)
    assert "ASL 3.20 s, MSL 3.00 s" in words(drawn)
    assert "n = 5 shots" in words(drawn) and "0:00:00 to 0:00:40" in words(drawn)


def test_a_click_finds_what_is_drawn_there():
    drawn = draw(coded(), "shot_lengths", sources=["A"])
    for mark, (left, top, right, bottom) in zip(drawn.marks, figures.places(drawn)):
        assert 0 < left < right < 1 and 0 < top < bottom < 1
        assert figures.mark_at(drawn, (left + right) / 2, (top + bottom) / 2) == mark
        assert figures.mark_at(drawn, (left + right) / 2, bottom - 0.3) == mark     # above it too
    assert figures.mark_at(drawn, 0.5, 0.999) is None
    drawn = draw(coded(), "scatter", sources=["A"], y="brightness")
    for mark, (left, top, _, _) in zip(drawn.marks, figures.places(drawn)):
        assert figures.mark_at(drawn, left + 0.004, top) == mark
    drawn = draw(coded(), "categories", sources=["A"])
    assert {mark.items[0] for mark in drawn.marks} == {"a1", "a2"}
    for mark, (left, top, right, bottom) in zip(drawn.marks, figures.places(drawn)):
        assert figures.mark_at(drawn, (left + right) / 2, (top + bottom) / 2) == mark


def test_a_section_and_what_it_cuts_off():
    drawn = draw(coded(), "shot_lengths", sources=["A"], span=[25, 200])
    assert [mark.items for mark in drawn.marks] == [("2",), ("3",)]
    assert "1 shot that the section cuts off not counted" in words(drawn)
    drawn = draw(coded(), "lengths", group="two")
    assert {item for mark in drawn.marks for item in mark.items} == {"5", "6", "7"}
    assert "in the group “two”" in words(drawn)


def test_partial_shots_are_not_counted():
    project = coded()
    project.analysis_settings["shots"] = {}
    from lab import shots
    from lab.history import History
    shots._write_record(History(project), "A", ranges=[[25, 400]])
    drawn = draw(project, "shot_lengths", sources=["A"])
    assert "not counted: the film wasn't analysed" in words(drawn)
    assert ("2",) not in [mark.items for mark in drawn.marks]


def test_bars_of_the_histogram_hold_every_shot_once():
    drawn = draw(coded(), "lengths", sources=["A"], bins=10)
    held = [item for mark in drawn.marks if not mark.is_dot for item in mark.items]
    assert sorted(held) == ["1", "2", "3", "4", "5"]
    logged = draw(coded(), "lengths", sources=["A"], bins=10, log=True)
    assert sorted(item for mark in logged.marks for item in mark.items) == sorted(held)


def test_groups_are_compared_by_whole_shots_or_sections():
    drawn = draw(coded(), "groups")
    text = words(drawn)
    assert "n = 3" in text and "n = 3, 2 films" in text      # 1 to 3 in "one"; 5, 6, 7 in "two"
    assert "2.00" in text and "10.0" in text                 # medians of 1, 2, 3 and 6, 10, 10
    drawn = draw(coded(), "groups", of="sections")
    assert [round(mark.box[2], 2) for mark in drawn.marks] == [6.4, 6, 20.02]
    assert "isn't known for these" in words(draw(coded(), "groups", False, y="motion"))


def test_a_curve_has_gaps_where_nothing_is_known():
    project = coded()
    known = {"A": {"brightness": np.full(1000, 0.5)}}
    known["A"]["brightness"][300:500] = np.nan
    spec = charts.new_spec("feature")
    drawn = figures.figure(spec, charts.tables_for(project, known, spec))
    curve = max(drawn.axes[0].lines, key=lambda line: len(line.get_xdata())).get_ydata()
    assert len(drawn.axes) == 1                               # nothing about the other film
    assert np.isnan(curve).mean() == pytest.approx(0.2, abs=0.01)
    assert np.nanmin(curve) == np.nanmax(curve) == 0.5


def test_colors_are_those_of_opencv():
    colors = np.array([[[20, 60, 200], [255, 255, 255], [0, 0, 0], [180, 90, 30],
                        [30, 160, 70]]], np.float32) / 255
    converted = figures.lab_to_rgb(cv2.cvtColor(colors, cv2.COLOR_RGB2LAB)[0])
    assert converted == pytest.approx(colors[0], abs=0.01)


def test_totals_count_time_once():
    text = words(draw(coded(), "categories", track="place", sources=["A"]))
    assert "5.00 s, 12 %" in text or "5.00 s, 13 %" in text        # 125 of 1000 frames
    text = words(draw(coded(), "categories", track="groups", sources=["A"]))
    assert "A  one" in text and "6.40 s, 16 %" in text


def test_words_that_occur_together():
    drawn = draw(coded(), "together", value="seconds")
    shown = [[text for text in words(drawn).split()]]
    cells = {text.get_position(): text.get_text() for text in drawn.axes[0].texts}
    # near 0-100, far 100-200, sea 75-200: 25 frames and 100 frames together
    assert (cells[2, 0], cells[0, 2]) == ("1.0", "1.0"), shown
    assert (cells[2, 1], cells[1, 0], cells[2, 2]) == ("4.0", "0", "5.00 s")
    drawn = draw(coded(), "together")
    cells = {text.get_position(): text.get_text() for text in drawn.axes[0].texts}
    assert (cells[2, 0], cells[2, 1], cells[0, 2], cells[1, 2]) == ("25", "100", "20", "80")


def test_rank_correlation():
    assert figures.rank_correlation([1, 2, 3, 4], [1, 10, 100, 1000]) == pytest.approx(1)
    assert figures.rank_correlation([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)
    assert figures.rank_correlation([1, 2, 2, 4], [1, 3, 2, 4]) == pytest.approx(0.9487, abs=1e-4)
    assert figures.rank_correlation([1, 1, 1], [1, 2, 3]) is None


def test_rhythm_of_films_and_of_sections():
    drawn = draw(coded(), "rhythm", parts=4)
    assert "n = 5, ASL 3.20 s" in words(drawn) and "n = 2, ASL 10.0 s" in words(drawn)
    drawn = draw(coded(), "rhythm", of="groups", parts=4, relative=True)
    assert "two, b" not in words(drawn) and "one" in words(drawn)


def test_the_same_chart_gives_the_same_files(tmp_path):
    for ending in ("svg", "pdf", "png"):
        files = []
        for number in range(2):
            path = tmp_path / f"{number}.{ending}"
            figures.save(draw(coded(), "shot_lengths", title="Größe & 東京"), str(path))
            files.append(path.read_bytes())
        assert files[0] == files[1]
    text = (tmp_path / "0.svg").read_text(encoding="utf-8")
    assert "<text" in text and "Größe &amp; 東京" in text and "Date" not in text
    assert b"/Type /Font" in (tmp_path / "0.pdf").read_bytes()
    assert os.listdir(tmp_path) and not list(tmp_path.glob("*.partial"))


@pytest.mark.parametrize("size", charts.SIZES)
def test_sizes(tmp_path, size):
    path = str(tmp_path / "x.png")
    figures.save(draw(coded(), "lengths", size=size), path, 100)
    height, width = cv2.imread(path).shape[:2]
    assert (width, height) == tuple(int(side * 100) for side in charts.SIZES[size][:2])


def test_many_shots_draw_in_time():
    import time
    cuts = range(0, 100_001, 20)
    film = dict(FILM, frame_count=100_000)
    project = project_with(SourceRef(id="A", **film), *(
        Shot(source="A", start=start, end=start + 20) for start in cuts[:-1]))
    spec = charts.new_spec("shot_lengths")
    begun = time.process_time()
    drawn = figures.figure(spec, charts.tables_for(project, {}, spec))
    figures.pixels(drawn, 1000)
    assert len(drawn.marks) == 5000
    assert time.process_time() - begun < 3
    figures.places(drawn)
    begun = time.process_time()
    assert figures.mark_at(drawn, 0.5, 0.5) is not None
    assert time.process_time() - begun < 0.1
