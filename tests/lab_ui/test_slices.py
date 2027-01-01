import numpy as np
import pytest

from models.video_source import VideoSource
from tests.conftest import wait
from tests.lab_ui.conftest import SIZE
from ui.lab.slices import SliceService


@pytest.fixture
def service():
    service = SliceService()
    yield service
    assert service.close()


def test_sharp_slices_are_columns_and_rows_of_the_film(service, film_files):
    service.show(film_files[0], SIZE, (10, 50), 33, 50)
    assert service.is_reading()
    wait(lambda: not service.is_reading())
    with VideoSource(film_files[0]) as video:
        frames = np.stack([picture for _, picture in video.get_frame_range(10, 49)])
    assert np.array_equal(service.slices.side(), frames[:, :, 33].transpose(1, 0, 2))
    assert np.array_equal(service.slices.top(), frames[:, 50].transpose(1, 0, 2))
    assert service.volume.done.all()


def test_only_the_slices_are_read_again_for_another_place(service, film_files):
    service.show(film_files[0], SIZE, (0, 120), 33, 50)
    wait(lambda: not service.is_reading())
    volume, first = service.volume, service.slices
    service.show(film_files[0], SIZE, (0, 120), 5, 6)
    assert service.volume is volume and volume.done.all()
    wait(lambda: not service.is_reading())
    service.show(film_files[0], SIZE, (0, 120), 33, 50)
    assert service.slices is first and service.share == 1.0


def test_a_new_order_replaces_the_old_one(service, film_files):
    for place in range(20):
        service.show(film_files[0], SIZE, (place, 120), place, 5)
    wait(lambda: not service.is_reading())
    assert service.slices.x == 19 and service.slices.done.all()


def test_nothing_to_show(service, film_files):
    service.show(film_files[0], SIZE, (0, 120), 1, 1)
    service.show(None, None, None, 0, 0)
    assert service.volume is None and not service.is_reading()
    service.show("/no/such/film.mp4", SIZE, (0, 120), 1, 1)
    wait(lambda: not service.is_reading())
    assert not service.volume.done.any()
