"""From the scores of the model to sections; the scores here are made up."""

import numpy as np
import pytest

from lab import coding, speech_music
from lab.history import History
from lab.model import SourceRef
from tests.lab.projects import FILM, project_with

FILMS = SourceRef(id="A", **FILM)                       # 1000 frames, 25 a second: 40 s
COUNT = round(40 / speech_music.STEP)


def scores(speech=(), music=()):
    """``(first, end, score)`` for each kind; the rest is quiet."""
    made = np.zeros((COUNT, 2), np.float32)
    for column, runs in enumerate((speech, music)):
        for first, end, value in runs:
            made[first:end, column] = value
    return made


def speech(found):
    return [(start, end) for start, end, _ in found["speech"]]


def test_the_best_of_the_classes_of_each_kind():
    said = np.zeros((2, 521), np.float32)
    said[0, 3], said[0, 0], said[1, 140] = 0.7, 0.2, 0.4        # narration, speech; a guitar
    said[1, 500] = 0.9                                          # something else
    assert speech_music.columns(said).tolist() == [pytest.approx([0.7, 0]),
                                                   pytest.approx([0, 0.4])]


def test_a_stretch_has_its_time_and_certainty():
    (start, end, sure), = speech_music.stretches(scores([(10, 20, 0.8)]), FILMS)["speech"]
    # Each score hears 0.96 s; the first counts from the middle of what it hears
    assert start == pytest.approx((10 * 0.48 + 0.24) * 25, abs=1)
    assert end == pytest.approx((20 * 0.48 + 0.24) * 25, abs=1)
    assert sure == pytest.approx(0.8)


def test_from_the_first_to_the_last_frame():
    found = speech_music.stretches(scores([(0, COUNT, 0.6)]), FILMS)
    assert speech(found) == [(0, 1000)] and found["music"] == []


def test_short_pauses_are_passed_over_and_short_sounds_left_out():
    found = speech_music.stretches(scores([(5, 10, 0.8), (12, 20, 0.8), (30, 31, 0.9),
                                           (40, 50, 0.8)]), FILMS)
    assert len(speech(found)) == 2


def test_it_begins_high_and_lasts_until_half():
    faint = scores([(10, 14, 0.2), (14, 16, 0.4), (16, 20, 0.2), (30, 40, 0.2)])
    (stretch,) = speech(speech_music.stretches(faint, FILMS))
    assert stretch[1] - stretch[0] == pytest.approx(10 * 0.48 * 25, abs=1)


def test_the_three_sensitivities():
    said = scores([(10, 20, 0.6), (30, 40, 0.4), (50, 60, 0.2)])
    assert [len(speech(speech_music.stretches(said, FILMS, name)))
            for name in ("few", "normal", "many")] == [1, 2, 3]


# -- in the project ---------------------------------------------------------------------


@pytest.fixture
def history():
    return History(project_with(FILMS))


def test_two_tracks_that_can_overlap(history):
    made = speech_music.put(history, "A", scores([(10, 20, 0.6)], [(0, COUNT, 0.5)]))
    assert made == {"speech": 1, "music": 1}
    assert [track.name for track in history.project.tracks.values()] == ["Speech", "Music"]
    assert {item.origin for item in history.project.annotations.values()} == {"auto"}
    history.project.check_all()
    assert history.undo() == "Find speech and music"
    assert not history.project.tracks and not history.project.categories


def test_a_second_search_uses_the_same_tracks(history):
    speech_music.put(history, "A", scores([(10, 20, 0.6)]))
    (track,) = history.project.tracks.values()
    history.change(track.id, name="Voices")
    coding.confirm(history, list(history.project.annotations))
    made = speech_music.put(history, "A", scores([(10, 20, 0.6), (30, 40, 0.6)]),
                            ["speech"], "few")
    assert made == {"speech": 1}                                # beside the confirmed one
    assert [track.name for track in history.project.tracks.values()] == ["Voices"]
    assert len(history.project.annotations) == 2


def test_nothing_found_leaves_no_empty_track(history):
    assert speech_music.put(history, "A", scores()) == {"speech": 0, "music": 0}
    assert not history.project.tracks and not history.has_changes()


def test_nothing_found_any_more_takes_the_old_ones_away(history):
    speech_music.put(history, "A", scores([(10, 20, 0.4)]))
    speech_music.put(history, "A", scores([(10, 20, 0.4)]), sensitivity="few")
    assert not history.project.annotations


def test_a_name_that_is_taken(history):
    mine = coding.add_track(history, "Speech")
    speech_music.put(history, "A", scores([(10, 20, 0.6)]))
    assert not [item for item in history.project.annotations.values() if item.track == mine.id]
    assert [track.name for track in history.project.tracks.values()] == ["Speech", "Speech 2"]
