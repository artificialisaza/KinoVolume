"""Pictures go in, a complete file comes out, or nothing at all."""

import os
import shutil
import stat
import struct
import sys
from collections import namedtuple

import cv2
import numpy as np
import pytest

from tests.conftest import decode_index, encode_index
from ui.preview import video_recorder as vr
from ui.preview.video_recorder import (
    CLEAR_FRAMES, FRAMES, MP4, PRORES, RecorderError, VideoRecorder,
)

SIZE = (320, 180)


@pytest.fixture
def folder(tmp_path):
    """Holds nothing but what the recorder makes."""
    path = tmp_path / "films"
    path.mkdir()
    return path


def read(path, backend=cv2.CAP_FFMPEG):
    film = cv2.VideoCapture(str(path), backend)
    pictures = []
    while True:
        there, picture = film.read()
        if not there:
            return pictures, film.get(cv2.CAP_PROP_FPS)
        pictures.append(picture[..., 2::-1])


@pytest.fixture(params=["qt", "opencv"])
def encoder(request, monkeypatch):
    if request.param == "opencv":
        def refuse(*_):
            raise RuntimeError("no plugin")
        monkeypatch.setattr(vr, "_QtVideo", refuse)
    else:
        def refuse(*_):
            raise RecorderError("Qt's encoder didn't start")
        monkeypatch.setattr(vr, "_OpenCvVideo", refuse)
    return request.param


@pytest.mark.parametrize("fps", [24, 25, 30, 60])
def test_a_video_has_every_picture_in_order(folder, encoder, fps):
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, fps)
    for index in range(60):
        recorder.add(encode_index(index))
    path = recorder.finish()
    pictures, found = read(path)
    assert found == pytest.approx(fps)
    assert [decode_index(p) for p in pictures] == list(range(60))
    assert pictures[0].shape == (180, 320, 3)
    assert os.listdir(folder) == ["film.mp4"]


COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (224, 112, 80), (30, 30, 30), (255, 255, 255)]


@pytest.mark.skipif(sys.platform != "darwin", reason="QuickTime's reader is on a Mac only")
def test_a_mac_shows_the_right_colors(folder, encoder):
    """Without the note about colours, pure green would come out as 215."""
    picture = np.zeros((720, 1280, 3), np.uint8)
    for index, color in enumerate(COLORS):
        picture[:, index * 200:(index + 1) * 200] = color
    recorder = VideoRecorder(str(folder / "film.mp4"), (1280, 720), 30)
    for _ in range(20):
        recorder.add(picture)
    shown = read(recorder.finish(), cv2.CAP_AVFOUNDATION)[0][10]
    for index, color in enumerate(COLORS):
        assert np.abs(shown[360, index * 200 + 100].astype(int) - color).max() <= 12, color


def test_the_note_about_colors_is_in_the_file(folder, encoder):
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    recorder.add(encode_index(5), times=3)
    data = open(recorder.finish(), "rb").read()
    place = data.index(b"colrnclx")
    assert struct.unpack(">HHH", data[place + 8:place + 14]) == (1, 1, 1 if encoder == "qt" else 6)


def test_other_files_are_not_touched_by_the_note(folder):
    path = folder / "odd.mp4"
    for data in (b"", b"no boxes at all", struct.pack(">I4s", 8, b"moov"),
                 struct.pack(">I4s", 8, b"moov") + struct.pack(">I4s", 8, b"mdat")):
        path.write_bytes(data)
        assert not vr.tag_colors(str(path), 1)
        assert path.read_bytes() == data


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (3840, 2160), (2160, 3840), (1440, 1440)])
def test_every_offered_size_can_be_encoded(folder, size):
    picture = np.random.default_rng(1).integers(0, 255, (size[1], size[0], 3), np.uint8)
    recorder = VideoRecorder(str(folder / "film.mp4"), size, 60)
    recorder.add(picture, times=5)
    pictures, _ = read(recorder.finish())
    assert len(pictures) == 5 and pictures[0].shape == picture.shape


def test_odd_sizes_lose_a_pixel(folder):
    recorder = VideoRecorder(str(folder / "film.mp4"), (321, 181), 30)
    assert recorder.size == SIZE
    recorder.cancel()


def test_a_picture_can_be_repeated(folder):
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    recorder.add(encode_index(1), times=3)
    recorder.add(encode_index(2))
    assert [decode_index(p) for p in read(recorder.finish())[0]] == [1, 1, 1, 2]


def test_frames_are_exact(folder):
    pictures = [np.random.default_rng(i).integers(0, 255, (180, 320, 3), np.uint8)
                for i in range(12)]
    recorder = VideoRecorder(str(folder / "film"), SIZE, 30, FRAMES)
    for picture in pictures:
        recorder.add(picture)
    path = recorder.finish()
    assert sorted(os.listdir(path)) == [f"frame_{i:06d}.png" for i in range(12)]
    for index, picture in enumerate(pictures):
        saved = cv2.imread(os.path.join(path, f"frame_{index:06d}.png"))[..., ::-1]
        assert np.array_equal(saved, picture)


def test_transparent_frames_keep_their_alpha(folder):
    picture = np.random.default_rng(1).integers(0, 255, (180, 320, 4), np.uint8)
    recorder = VideoRecorder(str(folder / "film"), SIZE, 30, CLEAR_FRAMES)
    recorder.add(picture)
    saved = cv2.imread(os.path.join(recorder.finish(), "frame_000000.png"), cv2.IMREAD_UNCHANGED)
    assert np.array_equal(saved, picture[..., [2, 1, 0, 3]])


@pytest.mark.parametrize("kind", [MP4, FRAMES])
@pytest.mark.parametrize("pictures", [0, 3, 40])
def test_cancelling_leaves_nothing(folder, kind, pictures):
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30, kind)
    for index in range(pictures):
        recorder.add(encode_index(index))
    recorder.cancel()
    assert recorder.is_over()
    assert os.listdir(folder) == []


def test_nothing_is_written_over(folder):
    (folder / "film.mp4").write_text("mine")
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    recorder.add(encode_index(1))
    assert os.path.basename(recorder.finish()) == "film 2.mp4"
    assert (folder / "film.mp4").read_text() == "mine"


def test_the_queue_is_limited(folder, monkeypatch):
    import threading
    gate = threading.Event()

    class Slow(vr._Frames):
        def write(self, picture):
            gate.wait(10)
            super().write(picture)
    monkeypatch.setattr(vr, "_Frames", Slow)
    recorder = VideoRecorder(str(folder / "film"), SIZE, 30, FRAMES)
    for _ in range(9):  # one is being written
        recorder.add(encode_index(0))
    assert recorder.is_full()
    recorder.end()  # must not wait for the disk
    assert not recorder.is_over()
    gate.set()
    recorder._thread.join(10)
    assert len(os.listdir(recorder.path)) == 9


def test_a_full_disk_is_reported(folder, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(10, 10, 0))
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    with pytest.raises(RecorderError, match="disk is full"):
        for index in range(100):
            recorder.add(encode_index(index))
    with pytest.raises(RecorderError, match="disk is full"):
        recorder.finish()
    assert os.listdir(folder) == []


def test_no_encoder_is_reported(folder, monkeypatch):
    def refuse(*_):
        raise RuntimeError("no plugin")
    monkeypatch.setattr(vr, "_QtVideo", refuse)
    monkeypatch.setattr(cv2, "VideoWriter", lambda *_: cv2.VideoCapture())
    with pytest.raises(RecorderError, match="PNG frames"):
        VideoRecorder(str(folder / "film.mp4"), SIZE, 30).finish()
    assert os.listdir(folder) == []


def test_missing_frames_are_noticed(folder, monkeypatch):
    class Loses(vr._OpenCvVideo):
        count = 0

        def write(self, picture):
            self.count += 1
            if self.count != 3:
                super().write(picture)
    monkeypatch.setattr(vr, "_QtVideo", Loses)
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    for index in range(6):
        recorder.add(encode_index(index))
    with pytest.raises(RecorderError, match="5 of 6"):
        recorder.finish()
    assert os.listdir(folder) == []


def test_a_wrong_size_is_refused(folder):
    recorder = VideoRecorder(str(folder / "film.mp4"), SIZE, 30)
    with pytest.raises(ValueError):
        recorder.add(np.zeros((90, 160, 3), np.uint8))
    recorder.cancel()


def _program(folder, body):
    """A stand-in for ffmpeg; this only tests how we talk to it."""
    path = folder / "ffmpeg"
    path.write_text(f"#!{sys.executable}\nimport sys\n{body}")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_prores_goes_through_the_users_ffmpeg(folder, monkeypatch):
    monkeypatch.setattr(vr, "find_ffmpeg", lambda: _program(
        folder, "open(sys.argv[-1], 'wb').write(sys.stdin.buffer.read())"))
    recorder = VideoRecorder(str(folder / "out" / "film.mov"), SIZE, 30, PRORES)
    recorder.add(np.full((180, 320, 4), 7, np.uint8), times=2)
    assert os.path.getsize(recorder.finish()) == 2 * 180 * 320 * 4


def test_an_ffmpeg_that_fails_says_why(folder, monkeypatch):
    monkeypatch.setattr(vr, "find_ffmpeg", lambda: _program(
        folder, "sys.exit('Unknown encoder prores_ks')"))
    recorder = VideoRecorder(str(folder / "out" / "film.mov"), SIZE, 30, PRORES)
    with pytest.raises(RecorderError, match="Unknown encoder"):
        for _ in range(100):
            recorder.add(np.zeros((180, 320, 4), np.uint8))
        recorder.finish()
    assert os.listdir(folder / "out") == []
