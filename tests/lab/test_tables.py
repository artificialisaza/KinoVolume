import numpy as np
import pytest

from lab import LabError, tables
from lab.model import Annotation, Category, Group, Member, Shot, SourceRef, Track
from tests.lab.projects import FILM, OTHER, project_with, two_films

NTSC = 24000 / 1001


def test_a_theme_across_two_speeds():
    table = tables.themes(two_films())
    first, second = table.records()
    assert (first["film_title"], first["duration_s"]) == ("Film Ä", 12.4)
    assert (second["film_title"], second["start_frame"]) == ("Film B", 240)
    assert second["start_s"] == pytest.approx(240 / NTSC, rel=1e-15) == 10.01
    assert second["duration_s"] == 10.01
    assert second["share_of_film_percent"] == 5
    assert {first["theme"], second["theme"]} == {"river"}


def test_observations_have_a_row_per_value():
    records = tables.observations(two_films()).records()
    assert [(r["item_id"], r["measure"]) for r in records] == [
        ("a1", None), ("m1", "motion_slope"), ("m1", "motion_slope.per_frame"), ("a2", None),
        ("a3", None)]
    assert (records[0]["track"], records[0]["category"]) == ("scale", "Long")
    assert (records[1]["value"], records[1]["unit"]) == (75.0, "px/s")
    assert records[4]["category"] is None
    assert records[4]["start_timecode"] == "00:00:01:00"


def test_columns_are_in_a_fixed_order():
    project = two_films()
    for table, columns in ((tables.observations(project), tables.OBSERVATIONS),
                           (tables.shots(project), tables.SHOTS),
                           (tables.themes(project), tables.THEMES),
                           (tables.films(project), tables.FILMS)):
        assert table.columns == columns and len(set(columns)) == len(columns)
        assert {"source_id", "film_title"} <= set(columns)
        assert all(len(row) == len(columns) for row in table.rows)


def test_shots_with_features():
    light = np.full(1000, np.nan)
    light[0:155], light[155:310] = 0.2, 0.6
    table = tables.shots(two_films(), {"A": {"brightness": light}})
    assert table.columns[-1] == "brightness"
    assert table.column("brightness") == [pytest.approx(0.4), None, None]
    assert table.column("number") == [1, 2, 1]
    assert table.column("duration_s")[2] == pytest.approx(100.1)


def test_csv_gives_the_same_numbers_back(tmp_path):
    project = two_films()
    for make in (tables.observations, tables.shots, tables.themes, tables.films):
        table = make(project)
        path = str(tmp_path / f"{table.name}.csv")
        tables.write_csv(table, path)
        assert open(path, "rb").read(3) == b"\xef\xbb\xbf"
        back = tables.read_csv(path)
        assert back.columns == table.columns and back.name == table.name
        for row, other in zip(table.rows, back.rows, strict=True):
            for value, text in zip(row, other):
                if isinstance(value, float):
                    assert float(text) == value
                elif value in (None, ""):
                    assert text is None
                elif isinstance(value, bool):
                    assert text == ("yes" if value else "no")
                else:
                    assert text == str(value)


def test_formulas_are_made_harmless(tmp_path):
    values = ["=1+1", "+3", "-4", "@x", "'=1", "''-1", "it's", "'quoted'", "a, “b”\nc"]
    table = tables.Table("t", ("label", "theme", "unit"), [[v, v, v] for v in values])
    text = tables.to_csv(table)
    assert text.splitlines()[1] == "'=1+1,'=1+1,=1+1"       # only in words of the user
    path = str(tmp_path / "t.csv")
    tables.write_csv(table, path)
    assert tables.read_csv(path).rows == table.rows


@pytest.mark.parametrize("text, encoding", [
    ("a;b\n1;Größe\n", "utf-8"), ("a\tb\r\n1\tGröße\r\n\r\n", "cp1252"), ("a,b\n1,Größe", "utf-8")])
def test_reading_tables_of_others(tmp_path, text, encoding):
    path = tmp_path / "x.csv"
    path.write_bytes(text.encode(encoding))
    assert tables.read_csv(str(path)).records() == [{"a": "1", "b": "Größe"}]


def _coded():
    """The example of LAB_DESIGN.md, with a second shot half of which is coded."""
    return project_with(
        SourceRef(id="A", **FILM), SourceRef(id="B", **OTHER),
        Category(id="close", name="close"), Category(id="long", name="long"),
        Category(id="far", name="yes"),
        Track(id="scale", name="scale", categories=("close", "long")),
        Track(id="sound", name="sound", categories=("far",)),
        Shot(id="1", source="A", start=0, end=310), Shot(id="2", source="A", start=310, end=390),
        Shot(id="3", source="B", start=0, end=100),
        Annotation(source="A", track="scale", category="long", start=0, end=310),
        Annotation(source="A", track="scale", category="close", start=310, end=350),
        Annotation(source="A", track="scale", category="close", start=330, end=350),
        Annotation(source="A", track="sound", category="far", start=0, end=62),
        Group(name="river", members=(Member("shot", "A", "1", 0, 310),)))


def test_matrix():
    light = np.linspace(0, 1, 1000)
    table = tables.matrix(_coded(), features={"A": {"brightness": light}})
    assert table.columns[6:] == (
        "brightness", "scale=close", "scale=long", "sound=yes", "theme=river")
    first, second, third = (row[6:] for row in table.rows)
    assert first == [pytest.approx(light[:310].mean()), 0, 1, 0.2, 1]
    assert second == [pytest.approx(light[310:390].mean()), 0.5, 0, None, 0]
    assert third == [None] * 5                                # another film, not coded at all


def test_matrix_with_yes_and_no():
    table = tables.matrix(_coded(), yes_no=True, sources={"A"})
    assert [row[6:] for row in table.rows] == [
        [False, True, True, True], [True, False, None, False]]


def test_matrix_by_section_and_by_time():
    project = _coded()
    assert len(tables.matrix(project, "scale").rows) == 3
    steps = tables.matrix(project, 10, sources={"B"})
    assert sum(steps.column("duration_s")) == pytest.approx(4800 / NTSC)
    assert steps.column("start_s")[7] == pytest.approx(70, abs=1 / NTSC)   # no drift
    with pytest.raises(LabError):
        tables.matrix(project, "nonsense")


def test_themes_with_the_same_name_keep_their_own_column():
    project = _coded()
    other = Group(name="river", members=(Member("shot", "A", "2", 310, 390),))
    project.groups[other.id] = other
    table = tables.matrix(project, sources={"A"})
    assert table.column("theme=river") == [1, 0] and table.column("theme=river (2)") == [0, 1]


def test_timeseries():
    light = np.arange(1000, dtype=float)
    light[10:20] = np.nan
    light[25] = np.nan
    table = tables.timeseries(two_films(), {"A": {"light": light}}, step=10)
    assert len(table.rows) == 100
    assert table.column("light")[:3] == [4.5, None, pytest.approx((245 - 25) / 9)]
    assert table.column("time_s")[1] == 0.4
