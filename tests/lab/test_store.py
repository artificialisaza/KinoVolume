import json
import os
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

from lab import LabError, store
from lab.model import LabProject
from tests.lab.projects import two_films

GOLDEN = {version: Path(__file__).with_name(f"golden_v{version}.kvlab") for version in (1, 2)}


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "Rivers.kvlab")


def test_round_trip(path):
    project = two_films()
    store.save(project, path)
    assert store.load(path) == project
    assert store.to_document(store.load(path)) == store.to_document(project)
    assert not [name for name in os.listdir(os.path.dirname(path)) if "partial" in name]


def test_the_file_is_plain(path, tmp_path):
    project = two_films()
    project.volumes["V"] = project.volumes["V"].changed(
        result_folder=str(tmp_path / "results" / "v"))
    store.save(project, path)
    text = Path(path).read_text(encoding="utf-8")
    document = json.loads(text)
    assert (document["format"], document["version"]) == ("kinovolume-lab", 2)
    assert "Größe" in text                       # readable, not \u00f6
    assert document["sources"][1]["fps"] == [24000, 1001]
    assert document["sources"][0]["title"] == "Film Ä"
    assert document["volumes"][0]["result_folder"] == "results/v"
    assert str(tmp_path) not in text
    shutil.move(path, tmp_path / "moved.kvlab")
    assert store.load(tmp_path / "moved.kvlab").volumes["V"].result_folder == str(
        tmp_path / "results" / "v")


@pytest.mark.parametrize("version", GOLDEN)
def test_the_golden_files_always_open(version):
    project = store.load(GOLDEN[version])
    assert project.title == "Rivers" and project.researcher == "Ä. Name"
    assert project.sources["B"].fps == Fraction(24000, 1001)
    assert project.annotations["a1"].note == "Größe, “x”"
    assert project.measurements["m1"].more["per_frame"] == [3.0, "px/frame", 0.06]
    assert [m.type for m in project.groups["river"].members] == ["shot", "span"]
    assert project.charts["c1"].spec["trend"] == 3
    assert project.extra == {"from_the_future": {"a": 1}}
    counts = {name: len(getattr(project, name)) for name in store.COLLECTIONS}
    assert counts == {"sources": 2, "volumes": 1, "categories": 2, "tracks": 2,
                      "annotations": 2 + version,
                      "measurements": 1, "shots": 3, "groups": 1, "charts": 1}
    # Version 1 didn't know who made a section: it was always a person
    found = {name: (item.origin, item.confidence) for name, item in project.annotations.items()}
    assert found.pop("a4", None) == (None if version == 1 else ("auto", 0.62))
    assert set(found.values()) == {("manual", 1.0)}


def test_unknown_fields_survive(path):
    store.save(two_films(), path)
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    document["mood"] = "calm"
    document["shots"][0]["scale"] = {"close": 0.4}
    Path(path).write_text(json.dumps(document), encoding="utf-8")
    project = store.load(path)
    project.shots["s1"] = project.shots["s1"].changed(note="new")
    store.save(project, path)
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    assert document["mood"] == "calm"
    assert document["shots"][0]["scale"] == {"close": 0.4}
    assert document["shots"][0]["note"] == "new"


@pytest.mark.parametrize("broken", ["json.dump", "os.fsync", "os.replace", "shutil.copy2"])
def test_a_crash_while_saving_leaves_the_old_file(path, monkeypatch, broken):
    project = two_films()
    store.save(project, path)
    before = Path(path).read_bytes()

    def fail(*_args, **_kwargs):
        raise OSError("No space left on device")
    monkeypatch.setattr(broken, fail)
    project.title = "Other"
    with pytest.raises(LabError, match="can't be saved"):
        store.save(project, path)
    monkeypatch.undo()
    assert Path(path).read_bytes() == before
    assert not os.path.exists(path + ".partial")


def test_something_that_cant_be_saved(path):
    project = two_films()
    store.save(project, path)
    project.view_state = {"x": float("nan")}
    with pytest.raises(LabError):
        store.save(project, path)
    assert store.load(path).title == "Rivers"


def test_the_last_three_versions_are_kept(path):
    project = two_films()
    for number in range(6):
        project.title = str(number)
        store.save(project, path)
    titles = [store.load(store.backup_path(path, n)).title for n in (1, 2, 3)]
    assert titles == ["4", "3", "2"]
    assert not os.path.exists(store.backup_path(path, 4))


def test_a_newer_file_is_refused(path):
    store.save(LabProject(), path)
    text = Path(path).read_text().replace('"version": 2', '"version": 7')
    Path(path).write_text(text)
    with pytest.raises(LabError, match="newer KinoVolume.*7"):
        store.load(path)
    assert Path(path).read_text() == text


def test_an_older_file_goes_through_every_step(path, monkeypatch):
    store.save(two_films(), path)
    text = Path(path).read_text(encoding="utf-8").replace('"version": 2', '"version": 1')
    Path(path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(store, "VERSION", 3)
    monkeypatch.setitem(store.MIGRATIONS, 1, lambda d: {**d, "title": d["title"] + " 2"})
    monkeypatch.setitem(store.MIGRATIONS, 2, lambda d: {**d, "title": d["title"] + " 3"})
    assert store.load(path).title == "Rivers 2 3"


@pytest.mark.parametrize("text, words", [
    ("{", "damaged"), ("[]", "isn't a KinoVolume"), ('{"format": "x"}', "isn't a KinoVolume"),
    ('{"format": "kinovolume-lab"}', "which version"),
    ('{"format": "kinovolume-lab", "version": 1, "shots": 5}', "aren't a list"),
    ('{"format": "kinovolume-lab", "version": 1, "shots": [{"id": "x"}]}', "in its shots"),
    ('{"format": "kinovolume-lab", "version": 1, "shots": [3]}', "in its shots"),
])
def test_damaged_files_are_explained(path, text, words):
    Path(path).write_text(text)
    with pytest.raises(LabError, match=words):
        store.load(path)


def test_a_missing_file():
    with pytest.raises(LabError, match="can't be opened"):
        store.load("/nowhere/x.kvlab")


class _Clock:
    now = 0.0

    def __call__(self):
        return self.now


def test_autosave(path):
    project, clock = two_films(), _Clock()
    store.save(project, path)
    os.utime(path, (1, 1))
    autosave = store.Autosave(60, clock)
    clock.now = 100
    assert not autosave.tick(project, path)      # nothing changed
    project.title = "Later"
    autosave.changed()
    clock.now = 159
    assert not autosave.tick(project, path)
    clock.now = 160
    assert autosave.tick(project, path) and not autosave.tick(project, path)
    assert store.load(path).title == "Rivers"    # the project itself is untouched
    [found] = store.recoverable(path)
    assert store.load(found).title == "Later"
    assert store.load(found).volumes["V"].result_folder == "/tmp/results/v"
    autosave.clear(project, path)
    assert store.recoverable(path) == []


def test_autosave_of_a_project_without_a_file(path):
    project, autosave = two_films(), store.Autosave(0)
    autosave.changed()
    assert autosave.tick(project)
    [found] = store.recoverable()
    assert found.startswith(store.autosave_folder()) and store.load(found) == project
    store.save(project, path)
    autosave.clear(project, path)
    assert store.recoverable() == []


def test_an_old_autosave_isnt_offered(path):
    project = two_films()
    store.Autosave().write(project, path)
    os.utime(store.autosave_path(project, path), (1, 1))
    store.save(project, path)
    assert store.recoverable(path) == []


def test_autosave_that_fails_says_so(monkeypatch, path):
    autosave = store.Autosave(0)
    monkeypatch.setattr("os.fsync", lambda _fd: (_ for _ in ()).throw(OSError("full")))
    assert not autosave.write(two_films(), path)
    assert "full" in autosave.error
