"""Listening for speech and music, with a stand-in for the model."""

import threading
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from export.export_result import Cancelled
from lab import speech_music
from processing import models, speech_finder
from processing.sound_reader import NoSound
from processing.speech_finder import RATE, ScoreCache
from tests.lab.conftest import write_film

WINDOW, STEP = 15_600, 7_680


def model(samples):
    """As YAMNet: a row for each window, sometimes one more that heard only its own silence."""
    count = 1 + (len(samples) - WINDOW) // STEP
    made = np.zeros((count + 1, 521), np.float32)
    for index in range(count):
        made[index, 0] = np.abs(samples[index * STEP:index * STEP + WINDOW]).mean()
    model.lengths.append(len(samples))
    return made


@pytest.fixture(autouse=True)
def fresh():
    model.lengths = []


@pytest.mark.parametrize("seconds", [1, 57.9, 58.1, 200])
@pytest.mark.parametrize("piece", [700, 40_000, 5_000_000])
def test_in_parts_or_at_once_is_the_same(seconds, piece):
    sound = np.random.default_rng(1).random(round(seconds * RATE)).astype(np.float32)
    parts = speech_finder.listen(
        (sound[at:at + piece] for at in range(0, len(sound), piece)), model)
    assert np.array_equal(parts, speech_music.columns(model(sound)[:-1]))


def test_long_films_dont_go_through_it_at_once():
    speech_finder.listen(iter([np.zeros(300 * RATE, np.float32)]), model)
    assert max(model.lengths) < 60 * RATE and len(model.lengths) > 4


def test_very_short_and_no_sound():
    assert speech_finder.listen(iter([np.ones(100, np.float32)]), model).shape == (1, 2)
    assert speech_finder.listen(iter([]), model) is None


# -- films ------------------------------------------------------------------------------


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(speech_finder, "_model", lambda: model)
    monkeypatch.setattr(models, "is_here", lambda wanted: True)


@pytest.fixture
def beep(tmp_path):
    """Three seconds; the one in the middle is loud."""
    samples = np.zeros((3 * RATE, 2))
    samples[RATE:2 * RATE] = 0.5
    path = str(tmp_path / "beep.wav")
    with wave.open(path, "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def film(fingerprint="f" * 40):
    return SimpleNamespace(frame_count=75, fps=25, fingerprint=fingerprint)


def find(qapp, *arguments):
    found = []

    def work():
        try:
            found.append(speech_finder.find(*arguments))
        except Exception as error:
            found.append(error)
    thread = threading.Thread(target=work)
    thread.start()
    while thread.is_alive():
        qapp.processEvents()
        thread.join(0.01)
    if isinstance(found[0], Exception):
        raise found[0]
    return found[0]


def test_a_film_is_heard_once(qapp, ready, beep, tmp_path, monkeypatch):
    cache = ScoreCache(str(tmp_path / "Rivers.kvlab"))
    cache.folders = cache.folders[1:]
    scores = find(qapp, beep, film(), cache)
    assert scores.shape == (5, 2)
    assert scores[0, 0] < 0.05 and scores[2, 0] == pytest.approx(0.5, abs=0.05)
    monkeypatch.setattr(speech_finder, "listen", None)              # it would fail now
    assert np.array_equal(find(qapp, beep, film(), cache), scores)
    assert cache.load(film("other" * 8)) is None
    (tmp_path / "Rivers analysis" / cache.file_name(film())).write_bytes(b"damaged")
    assert cache.load(film()) is None


def test_a_silent_film(qapp, ready, tmp_path):
    path = write_film(tmp_path / "silent.mp4", np.zeros((10, 48, 64, 3), np.uint8))
    with pytest.raises(NoSound):
        find(qapp, path, film())


def test_the_model_is_fetched_first(qapp, beep, monkeypatch):
    seen = []
    monkeypatch.setattr(models, "is_here", lambda wanted: False)
    monkeypatch.setattr(models, "fetch", lambda wanted, progress: progress(1, 2))
    monkeypatch.setattr(speech_finder, "_model", lambda: model)
    find(qapp, beep, film(), None, lambda done, total: seen.append(done / total))
    assert seen[0] == pytest.approx(0.15) and seen == sorted(seen) and seen[-1] <= 1


def test_it_can_be_cancelled(qapp, ready, tmp_path):
    path = str(tmp_path / "long.wav")
    with wave.open(path, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(bytes(2 * 70 * RATE))

    def stop(done, total):
        raise Cancelled
    with pytest.raises(Cancelled):
        find(qapp, path, film(), None, stop)
