"""Tables back into a project."""

import os
from dataclasses import replace

import pytest

from lab import LabError, imports, shot_lists, store, tables
from lab.history import History
from lab.model import COLLECTIONS, Annotation, Shot
from tests.lab.projects import FILM, OTHER, project_with, two_films
from lab.model import SourceRef

TABLES = {"codebook": tables.codebook, "observations": tables.observations,
          "shots": tables.shots, "themes": tables.themes}


def films_only(title="Film Ä"):
    return project_with(SourceRef(id="A", director="Somebody", year=1902,
                                  **{**FILM, "label": title}), SourceRef(id="B", **OTHER))


def written(project, folder, ending=".csv", names=TABLES):
    result = []
    for name in names:
        path = os.path.join(folder, name + ending)
        tables.write(TABLES[name](project), path)
        result.append(tables.read(path))
    return result


def edited(table, row, **values):
    """*row*: its number, or the id in its first column."""
    if isinstance(row, str):
        row = [entry[0] for entry in table.rows].index(row)
    table = tables.Table(table.name, table.columns, [list(entry) for entry in table.rows])
    for name, value in values.items():
        table.rows[row][table.columns.index(name)] = value
    return table


@pytest.mark.parametrize("ending", [".csv", ".tsv", ".json"])
def test_what_was_exported_and_deleted_comes_back_the_same(tmp_path, ending):
    before = two_films()
    project = films_only()
    plan = imports.plan(project, reversed(written(before, tmp_path, ending)))
    assert not plan.problems and not plan.conflicts and not plan.films
    history = History(project)
    assert imports.apply(history, plan) == []
    for name in COLLECTIONS:
        if name not in ("volumes", "charts"):
            assert getattr(project, name) == getattr(before, name), name
            assert list(getattr(project, name)) == list(getattr(before, name)), name
    project.check_all()
    assert history.undo() == "Import table"
    assert not project.annotations and not project.shots and not project.tracks


def test_nothing_happens_if_nothing_differs(tmp_path):
    project = two_films()
    plan = imports.plan(project, written(project, tmp_path))
    assert plan.is_empty() and plan.same and not plan.problems
    history = History(project)
    imports.apply(history, plan)
    assert not history.has_changes()


def test_a_conflict_is_kept_or_taken(tmp_path):
    project = two_films()
    observations = edited(written(project, tmp_path)[1], "a2", label="Hand", start_frame="320",
                          start_s=None)
    plan = imports.plan(project, [observations])
    (conflict,) = plan.conflicts
    assert conflict.id == "a2" and [name for name, *_ in conflict.differences] == [
        "beginning", "label"]
    assert conflict.differences[1] == ("label", "nothing", "Hand")
    history = History(project)
    imports.apply(history, plan)
    assert project.annotations["a2"].start == 310
    imports.apply(history, plan, take=["a2"])
    assert (project.annotations["a2"].start, project.annotations["a2"].label) == (320, "Hand")
    assert project.annotations["a2"].category == "close"


def test_a_measurement_keeps_all_its_values(tmp_path):
    project = two_films()
    table = written(project, tmp_path)[1]
    rows = [row for row in table.rows if row[1] == "motion_slope"]
    assert len(rows) == 2
    other = edited(table, table.rows.index(rows[1]), value="4.5")
    (conflict,) = imports.plan(project, [other]).conflicts
    assert conflict.id == "m1" and conflict.differences[0][0] == "other values"


def test_a_spreadsheet_that_drops_digits_isnt_a_conflict(tmp_path):
    project = two_films()
    item = replace(project.measurements["m1"], value=1 / 3)
    project.measurements["m1"] = item
    table = written(project, tmp_path)[1]
    row = next(index for index, entry in enumerate(table.rows) if entry[0] == "m1")
    plan = imports.plan(project, [edited(table, row, value="0.333333333333333")])
    assert not plan.conflicts
    plan = imports.plan(project, [edited(table, row, value="0,333333333333333")])
    assert not plan.conflicts


def test_rows_that_were_added_in_a_spreadsheet(tmp_path):
    project = two_films()
    table = written(project, tmp_path)[1]
    copied = edited(table, "a2", start_frame="400", end_frame="420", start_s=None, end_s=None)
    table.rows.append(next(row for row in copied.rows if row[0] == "a2"))
    blank = dict.fromkeys(table.columns)
    table.rows.append(list({**blank, "type": "annotation", "film_title": "Film B",
                            "source_id": None, "track": "scale", "category": "medium",
                            "start_timecode": "00:00:10:00", "end_s": "12,5"}.values()))
    plan = imports.plan(project, [table])
    assert plan.counts() == {"Annotation": 2, "Category": 1} and not plan.conflicts
    assert "becomes a new section" in plan.problems[0]
    history = History(project)
    assert imports.apply(history, plan) == []
    new = [item for item in project.annotations.values() if item.id not in ("a1", "a2", "a3")]
    assert [(item.source, item.start, item.end) for item in new] == [
        ("A", 400, 420), ("B", 240, 300)]
    assert [project.categories[entry].name for entry in project.tracks["scale"].categories] == [
        "Close", "Long", "medium"]
    again = imports.plan(project, [tables.Table(table.name, table.columns, table.rows[-1:])])
    assert again.is_empty() and again.same == 1     # importing twice doesn't double anything


def test_a_word_that_was_renamed_here(tmp_path):
    project = two_films()
    table = written(project, tmp_path)[1]
    History(project).change("close", name="Close-up")
    plan = imports.plan(project, [table])
    assert plan.is_empty() and "“Close-up” was used" in plan.problems[0]


def test_films_are_found_by_id_then_title_then_choice(tmp_path):
    listed = written(two_films(), tmp_path)
    project = project_with(SourceRef(id="X", **FILM), SourceRef(id="Y", **{**OTHER, "label": "?"}))
    plan = imports.plan(project, listed)
    assert plan.films == {"B": ("Film B", 3)}
    assert {item.source for item in plan.new if hasattr(item, "source")} == {"X"}
    plan = imports.plan(project, listed, {"B": "Y"})
    assert not plan.films
    imports.apply(History(project), plan)
    assert project.shots["s3"].source == "Y" and project.groups["river"].members[1].source == "Y"
    assert not imports.plan(project_with(SourceRef(id="X", **FILM)), listed, {"B": ""}).films
    project.check_all()


def test_rows_that_cant_be_right_are_told(tmp_path):
    project = films_only()
    table = written(two_films(), tmp_path)[1]
    table = edited(edited(table, 0, end_frame="5000", end_s=None), "a2", start_frame="x")
    plan = imports.plan(project, [table])
    assert "observations, row 2: it goes to frame 5000" in plan.problems[0]
    assert "observations, row 5: “x” isn't a number" in plan.problems[1]
    assert plan.counts()["Annotation"] == 1
    table = edited(written(two_films(), tmp_path)[1], 0, start_frame="100")
    plan = imports.plan(project, [table])
    assert "The frame was used" in plan.problems[0]


def test_the_shots_of_a_film_are_taken_as_a_whole(tmp_path):
    project = two_films()
    listed = written(project, tmp_path)[2]
    history = History(project)
    history.change("s1", end=300)
    history.change("s2", start=300)
    history.add(Shot(id="s9", source="A", start=390, end=500))
    plan = imports.plan(project, [listed])
    (conflict,) = plan.conflicts
    assert conflict.id == "A" and conflict.differences == (
        ("number of shots", "3", "2"), ("not in the other", "1", "0"),
        ("with differences", "2", "2"))
    imports.apply(history, plan)
    assert len(project.in_source("shots", "A")) == 3
    imports.apply(history, plan, take=["A"])
    assert [(shot.id, shot.start, shot.end) for shot in project.in_source("shots", "A")] == [
        ("s1", 0, 310), ("s2", 310, 390)]
    assert project.groups["river"].members[0].ref == "s1"           # still in its group
    history.undo()
    assert len(project.shots) == 4


def test_shots_that_overlap_are_told(tmp_path):
    table = edited(written(two_films(), tmp_path)[2], 1, start_frame="300", start_s=None)
    plan = imports.plan(films_only(), [table])
    assert "row 3: it begins before the shot before has ended" in plan.problems[0].replace(
        "before it has", "before has")
    assert plan.counts() == {"Shot": 2}


def test_members_wait_for_shots_that_are_taken(tmp_path):
    before = two_films()
    listed = written(before, tmp_path)
    project = films_only()
    History(project).add(Shot(id="mine", source="A", start=0, end=100))
    plan = imports.plan(project, listed)
    history = History(project)
    problems = imports.apply(history, plan)
    assert "their shots weren't taken" in problems[0]
    assert [member.source for member in project.groups["river"].members] == ["B"]
    history.undo()
    assert imports.apply(history, plan, take=["A"]) == []
    assert {member.ref for member in project.groups["river"].members} == {"", "s1"}
    project.check_all()


def test_a_list_of_another_program_keeps_shots_that_are_the_same():
    project = two_films()
    History(project).change("s1", note="A river")
    rows = tables.Table("list", ("Start", "End"), [["0", "310"], ["310", "350"], ["350", "390"]])
    found = shot_lists.shots_in(rows, project.sources["A"],
                                shot_lists.Columns("Start", "End", unit="frames"))
    plan = imports.plan_shots(project, "A", found.shots, found.problems)
    imports.apply(History(project), plan, take=["A"])
    shots = project.in_source("shots", "A")
    assert [shot.start for shot in shots] == [0, 310, 350]
    assert shots[0].id == "s1" and shots[0].note == "A river"


def test_a_table_that_isnt_ours():
    table = tables.Table("prices", ("a", "b"), [["1", "2"]])
    assert imports.kind_of(table) == ""
    with pytest.raises(LabError, match="prices"):
        imports.plan(two_films(), [table])


def test_ids_of_something_else_are_replaced(tmp_path):
    project = films_only()
    table = edited(written(two_films(), tmp_path)[1], 0, item_id="A")   # that is the film
    plan = imports.plan(project, [table])
    assert "A" not in [item.id for item in plan.new if isinstance(item, Annotation)]
    imports.apply(History(project), plan)
    assert len(project.annotations) == 3


def test_projects_reopen_after_an_import(tmp_path):
    project = films_only()
    imports.apply(History(project), imports.plan(project, written(two_films(), tmp_path)))
    path = str(tmp_path / "again.kvlab")
    store.save(project, path)
    assert store.load(path).annotations == project.annotations
