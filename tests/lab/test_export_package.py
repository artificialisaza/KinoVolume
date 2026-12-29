"""The research package."""

import csv
import json
import os
from dataclasses import replace

import numpy as np
import pytest

from lab import charts, imports, package, store, tables
from lab.features import AnalysisSettings, FeatureCache, Features
from lab.model import Chart
from tests.lab.projects import two_films


def full_project():
    project = two_films()
    project.charts = {}
    for number, kind in enumerate(charts.KINDS):
        chart = Chart(id=f"c{number}", spec=charts.new_spec(kind), created="x", modified="x",
                      label="Tempo: Größe / x" if number == 0 else "")
        project.charts[chart.id] = chart
    project.annotations["a1"] = replace(project.annotations["a1"], note="Größe, “x”, niño")
    return project


def analysed(project):
    result = {}
    for source in project.sources.values():
        features = Features(source.frame_count, AnalysisSettings())
        features.done[:] = True
        for number, values in enumerate(features.values.values()):
            values[:] = 0.2 + 0.1 * np.sin(np.arange(source.frame_count) / 50 + number)
        result[source.id] = features
    return result


def write(project, folder, features=None, **values):
    features = analysed(project) if features is None else features
    series = {name: entry.series(()) for name, entry in features.items()}
    return package.write_package(project, features, str(folder), series=series, **values)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return write(full_project(), tmp_path_factory.mktemp("made"))


def content(path):
    with open(path, "rb") as file:
        return file.read()


def test_what_is_in_it(made):
    assert os.path.basename(made) == "Rivers package"
    assert sorted(os.listdir(made)) == [
        "README.txt", "Rivers analysis", "Rivers.kvlab", "charts", "codebook.csv",
        "method notes.txt", "tables", "versions.json"]
    assert sorted(os.listdir(os.path.join(made, "tables"))) == [
        "films.csv", "groups.csv", "matrix.csv", "observations.csv", "shots.csv",
        "timeseries.csv", "topics.csv"]
    names = os.listdir(os.path.join(made, "charts"))
    assert len(names) == 4 * len(charts.KINDS)
    assert "01 Tempo Größe x.svg" in names


def test_text_stays_text(made):
    folder = os.path.join(made, "charts")
    for name in os.listdir(folder):
        if name.endswith(".svg"):
            assert b"<text" in content(os.path.join(folder, name)), name


def test_no_places_on_this_computer(made):
    assert package.personal_paths(made) == []
    for folder, _, names in os.walk(made):
        for name in names:
            words = content(os.path.join(folder, name))
            for path in (b"/Users/", b"/tmp/", b"C:\\", os.path.expanduser("~").encode()):
                assert path not in words, name
            assert not name.endswith((".mp4", ".mov"))


def test_places_in_notes_are_found(tmp_path):
    project = two_films()
    project.annotations["a1"] = replace(project.annotations["a1"],
                                        note="from /Users/somebody/film and C:\\films\\x")
    found = package.personal_paths(write(project, tmp_path, formats=()))
    assert ("tables/observations.csv", "/Users/somebody") in found
    assert {name for name, _ in found} == {"tables/observations.csv", "Rivers.kvlab"}


def test_every_column_is_explained(made):
    with open(os.path.join(made, "README.txt"), encoding="utf-8") as file:
        words = file.read().splitlines()
    explained = {line.split(":")[0] for line in words}
    for folder in (made, os.path.join(made, "tables")):
        for name in os.listdir(folder):
            if name.endswith(".csv"):
                with open(os.path.join(folder, name), encoding="utf-8-sig", newline="") as file:
                    columns = next(csv.reader(file))
                assert [column for column in columns
                        if "=" not in column and column not in explained] == [], name


def test_numbers_and_accents(made):
    with open(os.path.join(made, "tables", "observations.csv"), "rb") as file:
        assert file.read(3) == b"\xef\xbb\xbf"          # without it Excel spoils accents
    rows = tables.read(os.path.join(made, "tables", "observations.csv")).records()
    assert rows[0]["note"] == "Größe, “x”, niño" and rows[0]["film_title"] == "Film Ä"
    count = len(tables.read(os.path.join(made, "tables", "timeseries.csv")).rows)
    assert count == 1000 + 4800                         # every frame, also the last ones


def test_versions_and_settings(made):
    with open(os.path.join(made, "versions.json"), encoding="utf-8") as file:
        about = json.load(file)
    assert about["version"] and about["libraries"]["numpy"] == np.__version__
    assert about["analysis"]["Film Ä"]["frames_analysed"] == 1000
    assert about["ways_of_measuring"] == ["motion_slope/1"]
    assert about["matrix"] == {"one_row_for": "shot", "values_are": "mean"}


def test_the_package_opens_and_gives_the_same_files(made, tmp_path):
    path = os.path.join(made, "Rivers.kvlab")
    project = store.load(path)
    # On another computer: only what lies beside the project
    cache = FeatureCache(path)
    assert not os.path.exists(cache.folders[0])
    features = {source.id: cache.best(source) for source in project.sources.values()}
    again = write(project, tmp_path, features)
    for folder in ("charts", "tables"):
        for name in os.listdir(os.path.join(made, folder)):
            assert (content(os.path.join(made, folder, name))
                    == content(os.path.join(again, folder, name))), name


def test_its_tables_can_be_imported(made):
    project = full_project()
    folder = os.path.join(made, "tables")
    listed = [tables.read(os.path.join(made, "codebook.csv")), *(
        tables.read(os.path.join(folder, name + ".csv"))
        for name in ("observations", "shots", "groups"))]
    plan = imports.plan(project, listed)
    assert plan.is_empty() and not plan.problems


def test_nothing_is_overwritten(tmp_path):
    project = two_films()
    first, second = (write(project, tmp_path, formats=()) for _ in range(2))
    assert os.path.basename(second) == "Rivers package 2" and first != second


def test_cancelling_leaves_nothing(tmp_path):
    def stop(done, total):
        assert 0 <= done < total
        if done == 5:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        write(two_films(), tmp_path / "here", progress=stop)
    assert os.listdir(tmp_path / "here") == []


def test_the_project_itself_stays_as_it_is(tmp_path):
    project = two_films()
    write(project, tmp_path, formats=())
    assert project.volumes["V"].result_folder == "/tmp/results/v" and project == two_films()


def test_an_empty_project(tmp_path):
    from lab.model import LabProject
    made = write(LabProject(), tmp_path)
    assert os.path.basename(made) == "Lab project package"
    assert store.load(os.path.join(made, "Lab project.kvlab"))


@pytest.mark.parametrize("title, name", [
    ("Río: a/b?", "Río a b"), ("...", "Untitled"), ("x" * 99, "x" * 60), ("  a\nb. ", "a b")])
def test_names_of_files(title, name):
    assert package.file_name(title) == name
