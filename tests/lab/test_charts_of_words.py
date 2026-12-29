"""Bars, connected films and values of words; and how charts can look."""

import numpy as np
import pytest
from matplotlib.colors import to_hex

from lab import charts, figures, tables, topics
from lab.model import Annotation, Category, Group, Member, Shot, SourceRef, Track
from tests.lab.projects import FILM, OTHER, project_with
from tests.lab.test_figures import coded, draw, features, words


def compared():
    """Doors and windows in two films of 40 and 200 s; film B has two doors, film A three."""
    return project_with(
        SourceRef(id="A", **FILM), SourceRef(id="B", **{**OTHER, "fps": 24}),
        Category(id="door", name="door", color="#e06040"), Category(id="window", name="window"),
        Track(id="T", name="motifs", categories=("door", "window")),
        *(Annotation(id=f"a{place}", source="A", track="T", category="door", start=start,
                     end=start + 50) for place, start in enumerate((0, 200, 400), 1)),
        Annotation(id="a4", source="A", track="T", category="window", start=425, end=475),
        Annotation(id="b1", source="B", track="T", category="door", start=240, end=480),
        Annotation(id="b2", source="B", track="T", category="door", start=960, end=1440),
        Shot(id="s1", source="B", start=0, end=240, label="Door "),
        Group(id="G", name="door", code="D", members=(Member("span", "A", "", 0, 500),)))


def ends(drawn, upright=False):
    """How long each bar is, in the order they were drawn."""
    return [round(float(mark.box[3 if upright else 1]), 3) for mark in drawn.marks]


def test_the_table_has_a_row_for_each_section_of_each_name():
    table = tables.topics(compared())
    rows = [(row["topic"], row["source_id"], row["item_id"], row["duration_s"])
            for row in table.records()]
    assert rows[0] == ("door", "A", None, 20)           # the group, before the words
    assert ("door", "B", "s1", 10) in rows              # a label that is written alike
    assert len(rows) == 8


def test_how_often_and_how_long():
    project = compared()
    # doors of A, of B; windows of A.  B has none, which is no mark but the number 0
    assert ends(draw(project, "amounts", of="T")) == [3, 2, 1]
    assert ends(draw(project, "amounts", of="T", measure="time")) == [6, 30, 2]
    assert ends(draw(project, "amounts", of="T", measure="share")) == [15, 15, 5]
    assert ends(draw(project, "amounts", of="T", measure="rate")) == [4.5, 0.6, 1.5]
    assert ends(draw(project, "amounts", of="T", measure="mean")) == [2, 15, 2]
    assert ends(draw(project, "amounts", of="T", bars="all")) == [5, 1]
    assert ends(draw(project, "amounts", of="T", bars="all", measure="share")) == [15, 0.833]
    assert ends(draw(project, "amounts", of="T", upright=True), True) == [3, 2, 1]


def test_what_overlaps_counts_twice_but_lasts_once():
    assert ends(draw(coded(), "amounts", of="place", sources=["A"])) == [2]
    assert ends(draw(coded(), "amounts", of="place", sources=["A"], measure="time")) == [5]


def test_parts_of_a_whole():
    drawn = draw(compared(), "amounts", of="T", bars="filled", measure="time")
    assert ends(drawn) == [75, 100, 100]
    drawn = draw(compared(), "amounts", of="T", bars="stacked", measure="time")
    assert ends(drawn) == [6, 8, 30]
    beside = draw(compared(), "amounts", of="T", bars="stacked", measure="mean")
    assert ends(beside) == [2, 2, 15] and "can't be put on each other" in words(beside)


def test_the_rest_is_kept_in_parts_of_a_whole():
    names = ("w1", "w2", "w3", "w4", "w5")
    project = project_with(
        SourceRef(id="A", **FILM), *(Category(id=name, name=name) for name in names),
        Track(id="T", name="T", categories=names),
        *(Annotation(id=f"a{place + 1}", source="A", track="T", category=name, start=100 * place,
                     end=100 * place + 10 * (place + 1)) for place, name in enumerate(names)))
    drawn = draw(project, "amounts", bars="filled", measure="time", most=3, order="most")
    assert ends(drawn) == [33.333, 60, 80, 100]         # 50, 40, 30 of 150, and 20 + 10
    assert "Others" in words(drawn) and drawn.marks[3].items == ("a2", "a1")
    assert "3 of 5 words" in words(drawn)


def test_the_order_and_the_first_few():
    project = compared()
    assert ends(draw(project, "amounts", of="T", order="least")) == [1, 3, 2]
    assert ends(draw(project, "amounts", of="T", order="name")) == [3, 2, 1]
    assert ends(draw(project, "amounts", of="T", without=["door"])) == [1]


def test_only_a_part_of_the_film():
    drawn = draw(compared(), "amounts", of="T", sources=["A"], span=[225, 450], measure="time")
    assert ends(drawn) == [3, 1]                    # half of two doors is 1 s each: 25 + 50
    assert "cut off by the ends" in words(drawn)
    drawn = draw(compared(), "amounts", of="T", sources=["A"], span=[225, 450], measure="mean")
    assert ends(drawn)[0] == 2


def test_a_group_that_is_called_like_a_word():
    drawn = draw(compared(), "amounts", sources=["A"])
    assert list(drawn.colors) == ["door", "door (2)", "window"]


def test_many_words_are_not_drawn_over_each_other():
    many = [Category(id=f"w{n}", name=f"word {n}") for n in range(60)]
    project = project_with(SourceRef(id="A", **FILM), *many,
                           Track(id="T", name="T", categories=tuple(word.id for word in many)),
                           *(Annotation(id=f"a{n}", source="A", track="T", category=f"w{n}",
                                        start=n, end=n + 5) for n in range(60)))
    small, large = (draw(project, "amounts", size=size) for size in ("wide", "poster"))
    assert len(small.marks) < 60 and "don't fit" in words(small)
    tall = draw(project, "amounts", size="own", cm=[16, 60])
    assert len(tall.marks) == 60 and "don't fit" not in words(tall)
    assert len(large.marks) >= len(small.marks)


# -- films connected ----------------------------------------------------------------


def _bands(drawn):
    from matplotlib.patches import PathPatch
    return [patch for patch in drawn.findobj(PathPatch) if patch.get_alpha() == 0.28]


def test_films_are_connected_as_on_the_page():
    project = compared()
    topic = topics.topics(project, "T")[0]
    drawn = draw(project, "connected", of="T")
    assert len(_bands(drawn)) == len(topics.links(topic)) == 2
    assert len(_bands(draw(project, "connected", of="T", how="every"))) == 6
    assert not _bands(draw(project, "connected", of="T", how="none"))
    assert [mark.items for mark in drawn.marks] == [("a1",), ("a2",), ("a3",), ("b1",), ("b2",),
                                                    ("a4",)]


def test_the_second_is_still_the_second_in_a_part_of_the_film():
    project = compared()
    project.groups["H"] = Group(id="H", name="later", members=(
        Member("span", "A", "", 200, 1000), Member("span", "B", "", 0, 4800)))
    drawn = draw(project, "connected", of="T", group="H")
    band, = _bands(drawn)                       # a2 with b2; a1 isn't here, so b1 has none
    xs = band.get_path().vertices[:, 0]
    assert xs[0] == pytest.approx(8) and xs[3] == pytest.approx(40)


def test_what_overlaps_gets_lanes():
    found = figures._lanes_of(figures._topics(*_chart(compared(), "connected", of="T"))[0])
    assert found == {"door": 0, "window": 1}
    drawn = draw(compared(), "connected", of="T")
    door, window = drawn.marks[2].box, drawn.marks[5].box
    assert door[3] < window[2]


def _chart(project, kind, **values):
    spec = charts.new_spec(kind, **values)
    return figures._Chart(spec, charts.tables_for(project, {}, spec)), list(project.sources)


# -- values ---------------------------------------------------------------------------


def test_a_dot_for_each_section_film_beside_film():
    drawn = draw(compared(), "values", of="T")
    assert [round(mark.box[2], 3) for mark in drawn.marks] == [2, 2, 2, 10, 20, 2]
    assert "15" in words(drawn)                 # the median of B
    drawn = draw(compared(), "values", of="T", y="brightness")
    mean = np.mean(10 + np.sin(np.arange(50) / 50))
    assert drawn.marks[0].box[2] == pytest.approx(mean)


def test_values_need_an_analysis_unless_they_are_lengths():
    assert draw(compared(), "values", False, of="T").marks
    assert "isn't known yet" in words(draw(compared(), "values", False, of="T", y="motion"))


# -- how charts look ------------------------------------------------------------------


@pytest.mark.parametrize("kind", charts.KINDS)
@pytest.mark.parametrize("style", [
    {"legend": "right", "letters": 1.4}, {"legend": "below", "palette": "warm", "lines": 2.0},
    {"legend": "none", "grid": False, "below": False, "headed": False},
    {"ground": "none", "look": "dark"}, {"ground": "#203040", "size": "own", "cm": [12, 20]},
    {"look": "grey", "x_title": "Own across", "y_title": "Own up", "note": "Own note"}])
def test_every_chart_can_look_different(kind, style):
    drawn = draw(coded(), kind, **style)
    text = words(drawn)
    assert drawn.marks or kind == "together"
    if "note" in style:
        assert "Own note" in text and "Own across" in text and "Own up" in text
    if style.get("below") is False:
        assert "n =" not in text.split("ASL")[0] or kind in ("groups", "values", "rhythm")
        assert charts.KINDS[kind].title not in text
    if style.get("size") == "own":
        assert drawn.get_size_inches() * 2.54 == pytest.approx([12, 20])
    if "ground" in style:
        alpha = figures.pixels(drawn, 300)[0, 0, 3]
        assert alpha == (0 if style["ground"] == "none" else 255)


def test_a_colour_of_its_own():
    drawn = draw(compared(), "amounts", of="T", bars="topics")
    assert drawn.colors["door"] == "#e06040"
    drawn = draw(compared(), "amounts", of="T", bars="topics", colors={"door": "#123456"})
    assert drawn.colors["door"] == "#123456"
    assert drawn.axes[0].collections[0].get_facecolor()[0][:3] == pytest.approx(
        [0x12 / 255, 0x34 / 255, 0x56 / 255])
    grey = draw(compared(), "amounts", of="T", bars="topics", colors={"door": "#123456"},
                look="grey")
    assert len({grey.colors["door"][place:place + 2] for place in (1, 3, 5)}) == 1


def test_a_palette_is_stronger_than_the_colours_of_the_project():
    drawn = draw(compared(), "amounts", of="T", bars="topics", palette="warm")
    assert drawn.colors["door"] == charts.PALETTES["warm"][1][0]


def test_colours_that_run_out_change():
    chart, _ = _chart(compared(), "amounts")
    found = [to_hex(chart.color_of(index)) for index in range(32)]
    assert len(set(found)) == 32


def test_the_ends_of_the_axis():
    drawn = draw(compared(), "amounts", of="T", limits=[0, 2])
    assert drawn.axes[0].get_xlim() == (0, 2) and "1 reaching beyond" in words(drawn)
    drawn = draw(compared(), "values", of="T", limits=[None, 50])
    assert drawn.axes[0].get_ylim()[1] == 50 and "beyond" not in words(drawn)
    drawn = draw(coded(), "shot_lengths", log=True, limits=[-3, 100])
    assert drawn.axes[0].get_ylim()[1] == 100       # a logarithm of -3 doesn't exist


def test_nonsense_in_a_style_becomes_the_usual():
    spec = charts.complete({"kind": "amounts", "letters": "big", "lines": float("nan"),
                            "cm": [5], "ground": "red", "colors": ["x"], "palette": "x",
                            "limits": [3, 1], "without": "door", "font": None, "legend": 4})
    usual = charts.new_spec("amounts")
    assert {name: spec[name] for name in charts.COMMON} == {
        name: usual[name] for name in charts.COMMON}
    first = charts.new_spec("amounts")
    first["colors"]["x"] = "#000000"
    assert charts.new_spec("amounts")["colors"] == {}       # the defaults aren't shared


def test_an_unknown_font_is_replaced():
    assert draw(compared(), "amounts", font="No such font").marks


def test_a_chart_kept_before_styles_existed_looks_the_same():
    old = {"kind": "shot_lengths", "version": 1, "title": "", "look": "color", "size": "wide",
           "sources": [], "span": None, "group": ""}
    known = features(coded())
    one, two = (figures.pixels(figures.figure(spec, charts.tables_for(coded(), known, spec)), 500)
                for spec in (old, charts.new_spec("shot_lengths")))
    assert np.array_equal(one, two)
