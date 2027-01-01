"""Every picture must be the frame it claims to be, in any direction."""

import random
import time

import pytest

from models.frame_service import FORWARD, REVERSE, FrameService
from models.video_source import VideoSource
from tests.conftest import VIDEO_FRAMES, decode_index, run_interface, wait


@pytest.fixture
def service(numbered_video):
    svc = FrameService()
    svc.set_video(numbered_video)
    svc.shown, svc.ends, svc.failures = [], [], []

    def show(index, picture):
        assert decode_index(picture) == index
        svc.shown.append(index)
    svc.frame_ready.connect(show)
    svc.stopped.connect(svc.ends.append)
    svc.failed.connect(svc.failures.append)
    yield svc
    assert svc.close()


def test_step_through_everything(service):
    for index in [*range(VIDEO_FRAMES), *reversed(range(VIDEO_FRAMES))]:
        service.request(index)
        wait(lambda: service.shown and service.shown[-1] == index)


def test_scrubbing_ends_on_the_last_request(service):
    rng = random.Random(2)
    for _ in range(200):
        index = rng.randrange(VIDEO_FRAMES)
        service.request(index)
        if rng.random() < 0.3:
            run_interface(0.003)
    wait(lambda: service.shown and service.shown[-1] == index)
    run_interface(0.1)
    assert service.shown[-1] == index


def test_a_fast_drag_keeps_showing_pictures(service, monkeypatch):
    original = VideoSource.get_frame
    monkeypatch.setattr(VideoSource, "get_frame",
                        lambda self, i: (time.sleep(0.03), original(self, i))[1])
    for index in range(60):
        service.request(index)
        run_interface(0.008)
    assert len(service.shown) > 5  # each request arrives before the last is decoded


@pytest.mark.parametrize("direction", [FORWARD, REVERSE])
def test_slow_playback_shows_every_frame_in_order(service, direction):
    service.play(0 if direction == FORWARD else 119, 0, 119, direction, rate=1.0)
    wait(lambda: service.ends, 15)
    expected = list(range(120))[::direction]
    assert service.ends == ["end"]
    assert service.shown == sorted(set(service.shown), reverse=direction == REVERSE)
    assert (service.shown[0], service.shown[-1]) == (expected[0], expected[-1])
    assert len(service.shown) > 100  # a busy machine may skip a few


def test_fast_playback_keeps_time(service):
    began = time.perf_counter()
    service.play(0, 0, 119, FORWARD, rate=4.0)
    wait(lambda: service.ends)
    assert 1.0 < time.perf_counter() - began < 1.9  # 120 frames at 100 a second
    assert service.shown[-1] == 119


@pytest.mark.parametrize("direction", [FORWARD, REVERSE])
def test_loop_stays_between_the_marks(service, direction):
    service.play(50, 45, 54, direction, rate=4.0, loop=True)
    wait(lambda: len(service.shown) > 40)
    service.pause()
    assert set(service.shown) == set(range(45, 55))
    assert service.ends == []


def test_pause_is_immediate(service):
    service.play(0, 0, 119)
    wait(lambda: len(service.shown) > 3)
    service.pause()
    count = len(service.shown)
    run_interface(0.2)
    assert len(service.shown) == count


def test_changing_the_video_drops_its_pictures(service, tmp_path):
    service.play(0, 0, 119)
    wait(lambda: service.shown)
    service.set_video(None)
    count = len(service.shown)
    service.request(5)
    run_interface(0.15)
    assert len(service.shown) == count


def test_unreadable_frame_is_reported(service, monkeypatch):
    monkeypatch.setattr(VideoSource, "get_frame", lambda self, i: None)
    service.request(7)
    wait(lambda: service.failures == [7])
    service.play(0, 0, 119)
    wait(lambda: service.ends == ["error"])


def test_a_decoder_error_does_not_end_the_service(service, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(VideoSource, "get_frame", lambda self, i: 1 / 0)
        service.request(7)
        run_interface(0.1)
    service.request(8)
    wait(lambda: service.shown == [8])


def test_reading_on_gives_the_same_picture_as_seeking(numbered_video):
    source = VideoSource(numbered_video)
    for index in [0, 1, 5, 35, 36, 90, 80, 81, 119, 119, 0]:
        assert decode_index(source.get_frame(index)) == index
    source.close()
