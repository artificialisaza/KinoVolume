"""Loudness, pitch and tones in the Lab: only there once somebody listened."""

import numpy as np
import pytest

from lab import LabError, charts
from lab.sound import HEARD, RATE, Listener
from tests.lab_ui.conftest import settle, with_shots
from ui.lab import session as session_module
from ui.lab.film_view import Tools
from ui.lab.stretch_bar import StretchBar
from ui.lab.timeline import GUTTER, TONES, Timeline


def rising(source):
    seconds = source.frame_count / float(source.fps)
    time = np.arange(round(seconds * RATE)) / RATE
    samples = 0.3 * np.sin(2 * np.pi * (200 * time + 100 * time ** 2 / seconds))
    listener = Listener(source.frame_count, source.fps, 1)
    listener.hear(samples[:, None])
    return listener.finish()


@pytest.fixture
def heard(session, monkeypatch):
    """The films of the tests are silent, so something else is heard."""
    monkeypatch.setattr(session_module, "listen",
                        lambda path, source, cache, progress: rising(source))
    return session


@pytest.fixture
def timeline(session):
    made = Timeline(session, Tools())
    made.resize(GUTTER + 480, 400)
    yield made
    made.close()


def kinds(timeline):
    return [row.id for row in timeline.rows() if row.kind in ("curve", "tones")]


def test_nothing_is_shown_before(session, timeline):
    timeline.show_sound()
    assert kinds(timeline) == []
    assert session.sound() is None and session.sounds() == {}
    assert session.values_of("pitch") is None


def test_after_listening(heard, timeline):
    heard.listen(heard.source_id, timeline.show_sound)
    settle(heard)
    assert kinds(timeline) == [TONES, "loudness", "pitch"]
    assert list(heard.sounds()) == [heard.source_id]
    assert np.nanmax(heard.values_of("pitch")) > 300
    picture = timeline.grab().toImage()
    row = next(row for row in timeline.rows() if row.kind == "tones")
    column = [picture.pixelColor(GUTTER + 240, row.top + down).lightness()
              for down in range(row.height)]
    assert max(column) > 200 and min(column) < 20


def test_curves_that_were_chosen_stay(heard, timeline):
    timeline.show_curves(["pitch"])
    heard.listen(heard.source_id, timeline.show_sound)
    settle(heard)
    assert kinds(timeline) == ["pitch"]


def test_the_tables_get_it_without_an_analysis(heard):
    with_shots(heard)
    heard.listen(heard.source_id)
    settle(heard)
    assert list(heard.series()[heard.source_id]) == list(HEARD)
    names = [name for name, _ in charts.measures(heard.project, heard.series())]
    assert {"loudness", "pitch"} <= set(names) and "brightness" not in names


def test_and_with_one_both(heard):
    heard.analyse(heard.source_id)
    settle(heard)
    assert "loudness" not in heard.series()[heard.source_id]
    heard.listen(heard.source_id)
    settle(heard)
    assert {"brightness", "loudness"} <= set(heard.series()[heard.source_id])


def test_a_silent_film_says_so_and_nothing_changes(session, timeline, monkeypatch):
    def silent(path, source, cache, progress):
        raise LabError("This film has no sound")
    monkeypatch.setattr(session_module, "listen", silent)
    session.listen(session.source_id, timeline.show_sound)
    settle(session)
    assert session.notes[-1] == "This film has no sound"
    assert kinds(timeline) == []


def test_the_menu_of_curves(heard, timeline):
    bar = StretchBar(heard, timeline)
    bar._fill_curves()
    entries = [entry for entry in bar.curves.menu().actions() if not entry.isSeparator()]
    assert entries and not any(entry.isEnabled() for entry in entries)
    heard.analyse(heard.source_id)
    settle(heard)
    heard.listen(heard.source_id)
    settle(heard)
    bar._fill_curves()
    entries = {entry.text(): entry for entry in bar.curves.menu().actions()}
    assert entries["Brightness"].isChecked() and entries["Pitch"].isEnabled()
    assert not entries["Movement: not analysed"].isEnabled()
    entries["Pitch"].trigger()
    entries["Brightness"].trigger()
    assert kinds(timeline) == ["change_brightness", "pitch"]
    bar.close()
