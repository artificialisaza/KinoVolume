"""Reading the sound of a file, in a thread as in the Lab."""

import threading
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from lab import LabError
from lab.sound import RATE, SILENCE, SoundCache
from processing import sound_reader
from tests.lab.conftest import write_film


@pytest.fixture
def beep(tmp_path):
    """Two channels at 44100 Hz: a second of silence, a second of 440 Hz, a second of silence."""
    rate = 44100
    samples = np.zeros((3 * rate, 2))
    samples[rate:2 * rate] = 0.5 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)[:, None]
    path = str(tmp_path / "bëep.wav")
    with wave.open(path, "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def film(frames=75, fps=25):
    return SimpleNamespace(frame_count=frames, fps=fps, fingerprint="f" * 40)


def listen(qapp, *arguments, **values):
    """``sound_reader.listen`` in a thread, while the interface goes on."""
    result = []

    def work():
        try:
            result.append(sound_reader.listen(*arguments, **values))
        except Exception as error:
            result.append(error)
    thread = threading.Thread(target=work)
    thread.start()
    while thread.is_alive():
        qapp.processEvents()
        thread.join(0.01)
    if isinstance(result[0], Exception):
        raise result[0]
    return result[0]


def test_the_beep_is_heard_in_its_frames(qapp, beep):
    seen = []
    sound = listen(qapp, beep, film(), progress=lambda done, total: seen.append((done, total)))
    pitch = sound.values["pitch"]
    assert pitch[28:47] == pytest.approx(440, rel=0.005)
    assert np.isnan(pitch[:23]).all() and np.isnan(pitch[53:]).all()
    assert sound.values["loudness"][5] == SILENCE
    assert sound.values["loudness"][37] == pytest.approx(-6.0, abs=0.8)  # the head's effect
    assert seen and seen[-1][1] == 3 and seen == sorted(seen)


def test_all_samples_arrive(qapp, beep):
    found = []
    thread = threading.Thread(target=lambda: found.extend(sound_reader.pieces(beep)))
    thread.start()
    while thread.is_alive():
        qapp.processEvents()
        thread.join(0.01)
    assert found[0][0] == 0
    for (start, samples), (then, _) in zip(found, found[1:]):
        assert start + len(samples) == then
    assert found[-1][0] + len(found[-1][1]) == pytest.approx(3 * RATE, abs=50)


def test_it_is_only_read_once(qapp, beep, tmp_path, monkeypatch):
    cache = SoundCache()
    cache.folders = [str(tmp_path)]
    first = listen(qapp, beep, film(), cache)
    monkeypatch.setattr(sound_reader, "pieces", None)
    np.testing.assert_array_equal(listen(qapp, beep, film(), cache).tones, first.tones)


def test_a_silent_film_says_so(qapp, tmp_path):
    path = write_film(tmp_path / "silent.mp4", np.zeros((30, 64, 64, 3), np.uint8))
    with pytest.raises(sound_reader.NoSound):
        listen(qapp, str(path), film(30))


def test_a_file_that_is_none(qapp, tmp_path):
    path = tmp_path / "broken.mp4"
    path.write_bytes(b"nothing of this is a film" * 100)
    with pytest.raises(LabError):
        listen(qapp, str(path), film())


def test_it_can_be_stopped(qapp, beep):
    class Stop(Exception):
        pass

    def progress(done, total):
        raise Stop
    with pytest.raises(Stop):
        listen(qapp, beep, film(), progress=progress)
