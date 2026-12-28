import pytest

from lab import LabError
from lab.history import History
from lab.model import LabProject, SourceRef
from lab.shot_lists import Columns, guess_columns, import_shots, read_edl, read_table, shots_in
from lab.shots import agreement
from lab.tables import Table, read_csv, shots, write_csv
from tests.lab.projects import FILM, OTHER, two_films

A = SourceRef(id="A", **FILM)
B = SourceRef(id="B", **OTHER)


def table(columns, *rows):
    return Table("list", tuple(columns), [list(row) for row in rows])


def spans(result):
    return [(shot.start, shot.end) for shot in result.shots]


@pytest.mark.parametrize("columns", [
    None, Columns("start_s", "end_s"), Columns("start_timecode", "end_timecode", unit="timecode"),
    Columns("start_frame", unit="frames"), Columns(length="duration_s")])
@pytest.mark.parametrize("film", ["A", "B"])
def test_exported_shots_come_back(tmp_path, film, columns):
    """Both at 25 and at 23.976 fps, whichever columns are used."""
    project = two_films()
    if film == "B":     # three shots with awkward lengths
        project = LabProject(sources={"B": B})
        from lab.model import Shot
        for start, end in ((0, 1001), (1001, 1002), (1002, 4800)):
            shot = Shot(source="B", start=start, end=end, note="ñ", tags=("x", "y"))
            project.shots[shot.id] = shot
    exported = shots(project)
    exported.rows = [row for row in exported.rows if row[1] == film]
    path = str(tmp_path / "shots.csv")
    write_csv(exported, path)
    result = read_table(path, project.sources[film], columns)
    expected = [(shot.start, shot.end) for shot in project.in_source("shots", film)]
    if columns and columns.start == "start_frame" and film == "A":
        expected[-1] = (310, 1000)      # without an end, up to the end of the film
    assert spans(result) == expected
    assert result.problems == ()
    assert [shot.note for shot in result.shots] == [
        shot.note for shot in project.in_source("shots", film)]


class TestColumns:
    def test_guessing(self, tmp_path):
        assert guess_columns(table(["Shot", "Start Frame", "End Frame"], ["1", "0", "9"])) == (
            Columns("Start Frame", "End Frame", unit="frames"))
        assert guess_columns(table(["In", "Out"], ["01:00:00:00", "01:00:02:00"])).unit == (
            "timecode")
        assert guess_columns(table(["SL"], ["4.5"])) == Columns(length="SL")
        assert guess_columns(table(["Length"], ["48"])).unit == "frames"
        assert guess_columns(table(["Name"], ["x"])) == Columns()

    def test_frames_from_one_and_the_last_included(self):
        rows = table(["a", "b"], ["1", "50"], ["51", "80"])
        assert spans(shots_in(rows, A, Columns("a", "b", unit="frames", first="1",
                                               end_included=True))) == [(0, 50), (50, 80)]

    def test_a_tape_that_begins_at_one_hour(self):
        rows = table(["a", "b"], ["01:00:00:00", "01:00:02:00"], ["01:00:02:00", "01:00:03:05"])
        assert spans(shots_in(rows, A, Columns("a", "b", unit="timecode", first="01:00:00:00"))
                     ) == [(0, 50), (50, 80)]

    def test_lengths_do_not_drift(self):
        rows = table(["l"], *[["1.01"]] * 30)       # 25.25 frames each
        assert spans(shots_in(rows, A, Columns(length="l")))[-1][1] == round(30 * 25.25)

    def test_tenths_minutes_and_commas(self):
        assert spans(shots_in(table(["l"], ["20"], ["12"]), A, Columns(length="l", unit="tenths"))
                     ) == [(0, 50), (50, 80)]
        assert spans(shots_in(table(["s"], ["0"], ["0:02"], ["0:03,2"]), A, Columns("s"))) == [
            (0, 50), (50, 80), (80, 1000)]

    def test_problems_are_told_and_the_rest_is_read(self):
        result = shots_in(table(["s", "e"], ["0", "50"], ["40", "80"], ["x", "90"], ["95", "90"],
                                ["900", "2000"], ["3000", "3100"], [None, "5"]),
                          A, Columns("s", "e", unit="frames"))
        assert spans(result) == [(0, 50), (50, 80), (900, 1000)]
        text = " ".join(result.problems)
        for part in ("Row 3: it begins", "Row 4: “x”", "Row 5: it has no", "Row 6: it goes on",
                     "Row 7: it lies", "Row 8: the time is missing"):
            assert part in text

    def test_after_a_length_that_is_missing_nothing_is_right(self):
        result = shots_in(table(["l"], ["2"], [None], ["2"]), A, Columns(length="l"))
        assert spans(result) == [(0, 50)] and len(result.problems) == 1

    def test_wrong_choices(self):
        rows = table(["a"], ["1"])
        for columns, reason in ((Columns(), "Choose"), (Columns("b"), "no column"),
                                (Columns("a", unit="miles"), "unit")):
            with pytest.raises(LabError, match=reason):
                shots_in(rows, A, columns)


EDL = """TITLE: Film
FCM: NON-DROP FRAME

001  AX       V     C        00:00:10:00 00:00:14:00 01:00:00:00 01:00:04:00
* FROM CLIP NAME: DOOR.MOV
002  AX       A     C        00:00:10:00 00:00:14:00 01:00:00:00 01:00:04:00
003  TAPE2    V     C        00:00:20:00 00:00:20:00 01:00:04:00 01:00:04:00
003  TAPE3    V     D    025 00:01:00:00 00:01:02:12 01:00:04:00 01:00:06:12
004  BL       V     C        00:00:00:00 00:00:01:00 01:00:06:12 01:00:07:12
005  AX       AA/V  C        00:00:30:00 00:00:35:00 01:00:07:12 01:00:12:12
"""


class TestEdl:
    def test_cuts(self, tmp_path):
        path = tmp_path / "cut.edl"
        path.write_text(EDL)
        result = read_edl(str(path), A)
        assert spans(result) == [(0, 100), (100, 162), (187, 312)]
        assert result.shots[0].label == "DOOR.MOV"
        assert result.shots[1].tags == ("dissolve",)
        assert result.problems == ()
        late = read_edl(str(path), A, first="00:59:59:00")
        assert spans(late)[0] == (25, 125)

    def test_not_a_list(self, tmp_path):
        path = tmp_path / "x.edl"
        path.write_text("hello")
        with pytest.raises(LabError, match="no cuts"):
            read_edl(str(path), A)


def test_import_replaces_in_one_step(tmp_path):
    history = History(two_films())
    old = history.project.in_source("shots", "A")
    path = str(tmp_path / "s.csv")
    write_csv(table(["start", "end"], ["0", "10"], ["10", "20"]), path)
    history.set_project("analysis_settings", {"detection": {"A": {"found": [310], "settled": []}}})
    result = read_table(path, A, Columns("start", "end", unit="frames"))
    assert read_csv(path).columns == ("start", "end")
    import_shots(history, "A", result.shots)
    assert spans(result) == [(0, 10), (10, 20)]
    assert len(history.project.in_source("shots", "A")) == 2
    assert len(history.project.in_source("shots", "B")) == 1
    assert agreement(history.project, "A") is None
    history.undo()
    assert history.project.in_source("shots", "A") == old
    with pytest.raises(LabError):
        import_shots(history, "A", ())
