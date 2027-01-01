"""Windows must not be taken apart by a thread that draws a chart."""

import gc
import threading

import pytest

from ui.garbage import GarbageCollector


@pytest.fixture()
def collector():
    made = GarbageCollector()
    yield made
    made.deleteLater()


class _Circle:
    gone_in = None

    def __init__(self):
        self.itself = self

    def __del__(self):
        type(self).gone_in = threading.current_thread()


def _litter():
    for _ in range(gc.get_threshold()[0] * 3):
        circle = []
        circle.append(circle)


def test_a_busy_thread_leaves_the_garbage_alone(collector):
    gc.collect()
    _Circle.gone_in = None
    _Circle()
    worker = threading.Thread(target=_litter)
    worker.start()
    worker.join()
    assert _Circle.gone_in is None
    collector.check()
    assert _Circle.gone_in is threading.current_thread()


def test_it_is_looked_for_as_often_as_python_would(collector, monkeypatch):
    collected = []
    monkeypatch.setattr(gc, "collect", lambda generation=2: collected.append(generation))
    monkeypatch.setattr(gc, "get_threshold", lambda: (700, 10, 10))
    for count in ((5, 0, 0), (900, 0, 0), (900, 11, 0), (3, 11, 11)):
        monkeypatch.setattr(gc, "get_count", lambda count=count: count)
        collector.check()
    assert collected == [0, 1, 2]
