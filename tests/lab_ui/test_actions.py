import pytest

from lab import coding
from tests.lab_ui.conftest import with_shots
from ui.lab import actions


@pytest.fixture
def words(session):
    track = coding.add_track(session.history, "Scale")
    session.track_id = track.id
    return [coding.add_category(session.history, track.id, name) for name in ("Close", "Wide")]


def test_deleting_a_shot_takes_its_cut_away(session):
    shots = with_shots(session)
    session.select(shots[1].id, shots[3].id)
    actions.delete_chosen(session)
    assert [(shot.start, shot.end) for shot in session.project.in_source(
        "shots", session.source_id)] == [(0, 60), (60, 120)]
    session.undo()
    assert len(session.project.shots) == 4


def test_a_key_codes_what_is_chosen_or_marked_or_the_shot_here(session, words):
    shots = with_shots(session)
    session.select(shots[0].id, shots[2].id)
    assert actions.key_of_track(session, "1") and not actions.key_of_track(session, "7")
    session.select()
    session.go_to(40)
    actions.key_of_track(session, "2")
    session.set_marks((95, 110))
    actions.key_of_track(session, "2")
    found = session.project.in_source("annotations", session.source_id)
    assert [(item.start, item.end, item.category) for item in found] == [
        (0, 30, words[0].id), (30, 60, words[1].id), (60, 90, words[0].id),
        (95, 110, words[1].id)]


def test_a_key_changes_the_word_of_a_chosen_section(session, words):
    with_shots(session)
    actions.code(session, words[0].id)
    section = next(iter(session.project.annotations.values()))
    session.select(section.id)
    actions.code(session, words[1].id)
    assert len(session.project.annotations) == 1
    assert session.project.annotations[section.id].category == words[1].id


def test_nothing_to_code_is_said(session, words):
    actions.code(session, words[0].id)
    assert "Choose a shot" in session.notes[-1] and not session.project.annotations


def test_a_theme_key_puts_in_and_takes_out(session):
    shots = with_shots(session)
    group = actions.new_theme(session)
    session.select(shots[1].id)
    assert actions.key_of_theme(session, "a") and not actions.key_of_theme(session, "Z")
    # the new theme began with the shot under the cursor
    assert [member.ref for member in session.project.groups[group.id].members] == [
        shots[0].id, shots[1].id]
    actions.key_of_theme(session, "A")
    assert [member.ref for member in session.project.groups[group.id].members] == [shots[0].id]


def test_shots_between_the_marks(session):
    shots = with_shots(session)
    session.set_marks((30, 100))
    actions.choose_marked(session)
    assert session.selection == (shots[1].id, shots[2].id)
    assert "1 cut off" in session.notes[-1]


def test_two_halves(session):
    shots = with_shots(session)
    first, second = actions.halves(session)
    assert [member.ref for member in first.members] == [shot.id for shot in shots[:2]]
    assert [member.ref for member in second.members] == [shot.id for shot in shots[2:]]
    session.undo()
    assert not session.project.groups


def test_arrows_move_the_crosshair_or_what_is_chosen(session):
    session.go_to(10, 20, 30)
    actions.nudge(session, 1, 0, "side", "a")
    actions.nudge(session, 1, -1, "frame", "a")
    assert (session.cursor.frame, session.cursor.x, session.cursor.y) == (11, 21, 29)
    item = session.measure("point", {"frame": 5, "x": 7, "y": 8})
    for _ in range(3):
        actions.nudge(session, 1, 0, "frame", "b")
    assert session.project.measurements[item.id].geometry["x"] == 10
    session.undo()
    assert session.project.measurements[item.id].geometry["x"] == 7
