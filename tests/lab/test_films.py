import os
import shutil

import numpy as np
import pytest

from lab import LabError, films
from lab.history import History
from lab.model import Shot
from models.video_source import VideoSource
from tests.lab.conftest import write_film
from tests.lab.projects import project_with
from utils import settings


def _pictures(count=60, size=(64, 48), shift=0):
    return [np.full((size[1], size[0], 3), (i * 4 + shift) % 256, np.uint8) for i in range(count)]


@pytest.fixture
def film(tmp_path):
    return write_film(tmp_path / "film.mp4", _pictures())


def test_describing_a_film(film):
    source = films.describe_film(film)
    assert (source.name, source.frame_count, source.width, source.height) == (
        "film.mp4", 60, 64, 48)
    assert source.fps == 25 and source.pixel_aspect == 1 and not source.variable_rate
    assert len(source.fingerprint) == 64 and source.size_bytes == os.path.getsize(film)
    with VideoSource(film) as video:
        assert films.matches_video(source, video)


def test_a_renamed_copy_is_the_same_film(film, tmp_path):
    source = films.describe_film(film)
    copy = shutil.copy(film, tmp_path / "other name.mp4")
    assert films.compare(source, copy) == films.Comparison(True)


def test_a_re_encoded_film_isnt(film, tmp_path):
    source = films.describe_film(film)
    again = write_film(tmp_path / "again.mp4", _pictures(shift=1))
    found = films.compare(source, again)
    assert not found.same_file and found.needs_consent and not found.serious
    shorter = films.compare(source, write_film(tmp_path / "short.mp4", _pictures(50)))
    assert "50 frames instead of 60" in shorter.text() and shorter.serious


def test_a_change_in_the_middle_of_a_large_file(tmp_path):
    data = bytearray(5 << 20)
    first, second = tmp_path / "a", tmp_path / "b"
    first.write_bytes(data)
    data[len(data) // 2] = 1
    second.write_bytes(data)
    assert films.fingerprint(first) != films.fingerprint(second)


def test_finding_it_again(film, tmp_path):
    source = films.describe_film(film)
    assert films.find_film(source) == film
    folder = tmp_path / "moved"
    folder.mkdir()
    moved = shutil.move(film, folder / "film.mp4")
    assert films.find_film(source) is None
    assert films.find_film(source, [str(folder)]) == str(moved)
    assert films.find_film(source) == str(moved)              # remembered
    write_film(moved, _pictures(shift=3))
    assert films.find_film(source, [str(folder)]) is None     # another film with this name


def test_the_path_stays_on_this_computer(film):
    source = films.describe_film(film)
    assert settings.load_setting("lab_films") == {source.fingerprint: film}
    assert os.path.dirname(film) not in repr(source)


def test_using_another_file_is_noted(film, tmp_path):
    source = films.describe_film(film)
    history = History(project_with(source, Shot(source=source.id, start=0, end=55)))
    other = write_film(tmp_path / "again.mp4", _pictures(shift=1))
    films.accept_other_file(history, source.id, other, films.compare(source, other))
    changed = history.project.sources[source.id]
    assert changed.name == "again.mp4" and changed.fingerprint != source.fingerprint
    assert changed.accepted[0]["was"] == source.fingerprint
    history.undo()
    assert history.project.sources[source.id].accepted == ()
    short = write_film(tmp_path / "short.mp4", _pictures(50))
    with pytest.raises(LabError, match="after its last frame"):
        films.accept_other_file(history, source.id, short, films.compare(source, short))


def test_a_file_that_isnt_a_film(tmp_path):
    path = tmp_path / "text.mp4"
    path.write_text("no film")
    with pytest.raises(LabError, match="text.mp4"):
        films.describe_film(str(path))


def _uneven_film(path, lengths):
    from ui.preview.video_recorder import _QtVideo
    writer, time = _QtVideo(str(path), (320, 180), 25), 0.0
    for index, length in enumerate(lengths):
        writer._count = time * 25           # where its next picture goes
        writer.write(np.full((180, 320, 3), index, np.uint8))
        time += length
    writer.close(True)
    return str(path)


def test_an_uneven_frame_rate_is_noticed(tmp_path):
    pytest.importorskip("PySide6.QtMultimedia")
    even = _uneven_film(tmp_path / "even.mp4", [0.04] * 100)
    assert not films.has_variable_rate(even)
    uneven = _uneven_film(tmp_path / "uneven.mp4", [0.04, 0.08] * 50)
    assert films.has_variable_rate(uneven)
    phone = _uneven_film(tmp_path / "phone.mp4", [0.04] * 50 + [0.05] * 50)
    assert films.describe_film(phone).variable_rate
