import copy
import random

import pytest

from lab import LabError
from lab.history import LIMIT, History
from lab.model import Annotation, Category, Group, Measurement, Member, Shot
from lab.store import to_document
from tests.lab.projects import two_films


def _state(project):
    """Everything, with the order of the items."""
    return to_document(project)


@pytest.mark.parametrize("seed", range(5))
def test_a_hundred_random_edits_can_be_undone(seed):
    chance = random.Random(seed)
    project = two_films()
    original, history = copy.deepcopy(_state(project)), History(project)
    states = [original]
    while len(history._done) < 100:
        steps = len(history._done)
        kind = chance.choice(["add", "add", "change", "delete", "group", "project"])
        shots = list(project.shots.values())
        if kind == "add" or not shots:
            start = chance.randrange(900)
            history.add(Shot(source="A", start=start, end=start + chance.randrange(1, 90)))
        elif kind == "change":
            shot = chance.choice(shots)
            history.change(shot.id, start=chance.randrange(shot.end), note=str(chance.random()))
        elif kind == "delete":
            others = [*shots, *project.annotations.values(), *project.categories.values()]
            history.delete(chance.choice(others).id)
        elif kind == "project":
            history.set_project("title", str(chance.random()))
        else:
            with history.group("Split"):
                shot = chance.choice(shots)
                history.change(shot.id, note=str(chance.random()))
                history.add(Shot(source="A", start=1, end=5), Shot(source="A", start=5, end=9))
                history.delete(shot.id)
        if len(history._done) > steps:
            states.append(copy.deepcopy(_state(project)))
    for state in reversed(states[:-1]):
        assert history.undo() is not None
        assert _state(project) == state
    assert history.undo() is None and _state(project) == original
    while history.redo():
        pass
    assert _state(project) == states[-1]
    project.check_all()


def test_a_wrong_change_changes_nothing():
    project = two_films()
    before, history = copy.deepcopy(_state(project)), History(project)
    with pytest.raises(LabError), history.group("Two things"):
        history.change("s1", note="x")
        history.change("s2", end=5000)
    assert _state(project) == before and history.undo_text() == ""
    with pytest.raises(LabError):
        history.add(project.shots["s1"])
    with pytest.raises(LabError):
        history.change("gone", note="x")
    assert _state(project) == before


def test_deleting_takes_along_what_depends_on_it():
    project = two_films()
    history = History(project)
    history.delete("s1")
    assert [m.source for m in project.groups["river"].members] == ["B"]
    history.delete("close")
    assert project.annotations["a2"].category == ""
    assert project.tracks["scale"].categories == ("long",)
    history.delete("scale")
    assert list(project.annotations) == ["a3"] and not project.categories
    history.delete("A")
    assert list(project.sources) == ["B"] and not project.measurements and not project.volumes
    project.check_all()
    for _ in range(4):
        history.undo()
    assert _state(project) == _state(two_films())


def test_a_held_key_is_one_step():
    project = two_films()
    history = History(project)
    for end in range(391, 400):
        history.change("s2", join=("end", "s2"), end=end)
    history.change("s2", end=500)
    history.undo()
    assert project.shots["s2"].end == 399
    history.undo()
    assert project.shots["s2"].end == 390 and not history.undo_text()


def test_nothing_changed_is_no_step():
    history = History(two_films())
    history.change("s2", end=390)
    with history.group("Nothing"):
        pass
    assert history.undo_text() == ""


def test_whether_the_file_is_up_to_date():
    history = History(two_films())
    assert not history.has_changes()
    history.change("s1", note="1")
    assert history.has_changes()
    history.mark_saved()
    history.change("s1", join="k", note="2")
    assert history.has_changes()
    history.undo()
    assert not history.has_changes()
    history.undo()
    assert history.has_changes()
    history.change("s1", note="3")      # the saved state is gone for good
    history.undo()
    assert history.has_changes()


def test_a_saved_state_isnt_joined_with_later_changes():
    history = History(two_films())
    history.change("s1", join="k", note="1")
    history.mark_saved()
    history.change("s1", join="k", note="2")
    assert history.has_changes()


def test_steps_are_limited():
    history = History(two_films())
    for number in range(LIMIT + 3):
        history.change("s1", note=str(number))
    while history.undo():
        pass
    assert history.project.shots["s1"].note == "2" and history.has_changes()


def test_listeners_hear_of_every_step():
    history, heard = History(two_films()), []
    history.listeners.append(lambda: heard.append(history.undo_text()))
    history.add(Category(name="x"), text="Add category")
    history.undo()
    history.redo()
    assert heard == ["Add category", "", "Add category"]


def test_items_that_refer_to_each_other_in_one_step():
    project = two_films()
    history = History(project)
    shot = Shot(source="A", start=400, end=500)
    history.add(shot, Group(name="New", members=(Member("shot", "A", shot.id, 400, 500),)),
                Annotation(source="B", track="notes", start=0, end=4),
                Measurement(source="B", kind="time_span", geometry={"start": 0, "end": 9}))
    history.undo()
    assert _state(project) == _state(two_films())


def test_a_field_named_key_can_be_changed():
    """The key of a word isn't the one that joins steps."""
    history = History(two_films())
    history.change("close", key="7")
    assert history.project.categories["close"].key == "7"


def test_a_part_that_fails_leaves_the_rest_of_its_group():
    history = History(two_films())
    before = copy.deepcopy(_state(history.project))
    with history.group("All"):
        history.change("s1", note="kept")
        with pytest.raises(LabError):
            with history.group("Part"):
                history.change("s1", note="lost")
                history.change("s1", end=-1)
    assert history.project.shots["s1"].note == "kept"
    history.undo()
    assert _state(history.project) == before
