import pytest

from models.frame_cache import FrameCache
from models.frame_service import FrameService
from models.video_source import VideoSource
from tests.conftest import VIDEO_HEIGHT, VIDEO_WIDTH, decode_index, run_interface, wait

FRAME_BYTES = VIDEO_WIDTH * VIDEO_HEIGHT * 3


@pytest.fixture
def decoded(monkeypatch):
    """Every frame the decoder was asked for, in order."""
    order = []
    original = VideoSource.get_frame
    monkeypatch.setattr(VideoSource, "get_frame",
                        lambda self, i: (order.append(i), original(self, i))[1])
    return order


@pytest.fixture
def cache(numbered_video, decoded):
    service = FrameService()
    cache = FrameCache(service, max_bytes=5 * FRAME_BYTES)
    cache.set_video(numbered_video)
    cache.arrived, cache.failures = [], []

    def check(index):
        assert decode_index(cache.get(index)) == index
        cache.arrived.append(index)
    cache.ready.connect(check)
    cache.failed.connect(cache.failures.append)
    yield cache
    assert service.close()


def test_every_requested_frame_arrives_in_rising_order(cache):
    cache.request([90, 3, 50, 4])
    wait(lambda: len(cache.arrived) == 4)
    assert cache.arrived == [3, 4, 50, 90]


def test_the_memory_limit_holds_and_old_frames_go_first(cache):
    for index in range(30):
        cache.request([index])
        wait(lambda: cache.arrived and cache.arrived[-1] == index)
        cache.get(0)  # used all the time, so it stays
        assert cache.bytes_used() <= 5 * FRAME_BYTES
    assert [i for i in range(30) if cache.get(i) is not None] == [0, 26, 27, 28, 29]


def test_a_repeated_request_decodes_once(cache, decoded):
    for _ in range(20):
        cache.request([10, 20])
        run_interface(0.002)
    wait(lambda: len(cache.arrived) == 2)
    cache.request([10, 20])
    run_interface(0.05)
    assert sorted(decoded) == [10, 20]


def test_a_new_request_replaces_the_old_one(cache, decoded):
    cache.request(range(100))
    cache.request([110])
    wait(lambda: 110 in cache.arrived)
    run_interface(0.05)
    assert len(decoded) < 6


def test_looking_around_comes_first(cache, decoded):
    cache.request(range(0, 120, 2))
    wait(lambda: cache.arrived)
    shown = []
    cache._service.frame_ready.connect(lambda i, _: shown.append(len(decoded)))
    before = len(decoded)
    cache._service.request(77)
    wait(lambda: shown)
    assert shown[0] - before < 8
    wait(lambda: len(cache.arrived) == 60)


def test_a_frame_that_cannot_be_decoded_is_reported(cache):
    cache.request([5000, 7])
    wait(lambda: cache.failures and cache.arrived)
    assert (cache.failures, cache.arrived) == ([5000], [7])


def test_another_film_forgets_everything(cache, numbered_video):
    cache.request([1, 2])
    wait(lambda: len(cache.arrived) == 2)
    cache.request(range(60, 100))
    cache.set_video(numbered_video)
    assert cache.get(1) is None and cache.bytes_used() == 0
    run_interface(0.1)
    assert len(cache.arrived) == 2
    cache.set_video(None)
    cache.request([1])
    wait(lambda: cache.failures == [1])
