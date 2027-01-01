"""Looking for people and things in pictures.  The two small networks are the real ones."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from export.export_result import Cancelled
from lab import on_screen
from models.video_source import VideoSource
from processing import models, picture_finder
from processing.picture_finder import Faces, NanoDet, PeopleCache, ThingsCache, YoloX
from tests.lab.conftest import write_film
from ui.tour import example_film


def film(count, fps=10, fingerprint="f" * 40):
    return SimpleNamespace(frame_count=count, fps=fps, fingerprint=fingerprint)


@pytest.fixture(scope="module")
def pictures():
    """Of the example: Annie Oakley from far, and a barber with his customer."""
    with VideoSource(example_film()) as video:
        return {index: picture for index in (180, 440)
                for _, picture in video.get_frame_range(index, index)}


# -- the networks -------------------------------------------------------------------------


@pytest.mark.parametrize("scale", [1, 0.6, 2.5])
def test_a_face_whatever_the_size_of_the_picture(pictures, scale):
    picture = cv2.resize(pictures[440], None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    score, (x, y, width, height) = max(Faces()(picture), key=lambda face: face[0])
    assert score > 0.6
    assert (x + width / 2) / scale == pytest.approx(236, abs=6)
    assert (y + height / 2) / scale == pytest.approx(47, abs=6)
    assert height / scale == pytest.approx(32, abs=5)


def test_somebody_from_far_has_no_face_but_is_there(pictures):
    assert Faces()(pictures[180]) == []
    kind, score, (x, y, width, height) = max(NanoDet()(pictures[180]), key=lambda found: found[1])
    assert kind == 0 and score > 0.5
    assert x > -10 and x + width < 490 and height > width


@pytest.mark.parametrize("shape", [(360, 480), (480, 200), (90, 700)])
def test_nothing_in_an_empty_picture(shape):
    grey = np.full((*shape, 3), 90, np.uint8)
    assert Faces()(grey) == [] and NanoDet()(grey) == []


def test_the_larger_network_is_read_as_it_was_made(monkeypatch):
    """A dog in the second grid (16 pixels a step), said twice, and a bus it isn't sure of."""
    made = np.zeros((1, 8400, 85), np.float32)
    dog = 6400 + 10 * 40 + 20                               # row 10, column 20
    for place, sure in ((dog, 0.9), (dog + 1, 0.8)):
        made[0, place, :5] = (0.5 if place == dog else -0.5, 0.5, np.log(8), np.log(4), sure)
        made[0, place, 5 + 16] = 1
    made[0, 8000, :5], made[0, 8000, 5 + 5] = (0, 0, 0, 0, 0.5), 0.3
    asked = []

    def run(_, given):
        asked.append(next(iter(given.values())))
        return [made]
    monkeypatch.setattr(models, "network", lambda model, fast: SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="images")], run=run))
    picture = np.zeros((960, 1280, 3), np.uint8)
    picture[..., 0] = 200                                   # red
    ((kind, score, box),) = YoloX()(picture)                # the picture is halved for it
    assert kind == 16 and score == pytest.approx(0.9)
    assert box.tolist() == pytest.approx([2 * (328 - 64), 2 * (168 - 32), 256, 128])
    assert asked[0].shape == (1, 3, 640, 640)
    assert asked[0][0, :, 0, 0].tolist() == [0, 0, 200] and asked[0][0, 0, 639, 0] == 114


# -- films ------------------------------------------------------------------------------


@pytest.fixture
def looked(monkeypatch):
    """Networks that tell what is in a picture by how bright it is."""
    seen = []

    class Bright:
        def __call__(self, picture):
            seen.append(round(float(picture.mean())))
            return [(0, 0.6, (0, 0, 24, 40)), (2, picture.mean() / 255, (0, 0, 9, 9)),
                    (16, 0.4, (0, 0, 9, 9)), (60, 0.99, (0, 0, 9, 9))]
    monkeypatch.setattr(picture_finder, "NanoDet", Bright)
    monkeypatch.setattr(picture_finder, "YoloX", Bright)
    monkeypatch.setattr(picture_finder, "Faces", lambda: lambda picture: [(0.7, (0, 0, 9, 12))])
    monkeypatch.setattr(models, "is_here", lambda model: True)
    return seen


@pytest.fixture
def path(tmp_path):
    frames = np.zeros((60, 48, 64, 3), np.uint8) + np.arange(0, 240, 4)[:, None, None, None]
    return write_film(tmp_path / "bright.mp4", frames.astype(np.uint8))


def test_two_pictures_of_each_second(path, looked):
    steps = []
    rows = picture_finder.find_people(path, film(60), None,
                                      lambda done, total: steps.append((done, total)))
    assert rows[:, 0].tolist() == list(range(2, 60, 5))     # in order, though two threads work
    assert rows.shape == (12, on_screen.WIDTH) and looked == sorted(looked)
    assert rows[0, 1:3].tolist() == pytest.approx([0.7, 0.25])
    people = 1 + 2 * on_screen.KEPT
    assert rows[0, people:people + 4].tolist() == pytest.approx([0.6, 0.5, 0, 0])
    assert steps == sorted(steps) and steps[-1][1] == 12


def test_things_are_the_best_of_their_kind(path, looked):
    rows = picture_finder.find_things(path, film(60))
    assert rows.shape == (12, 3) and rows[:, 0].tolist() == list(range(2, 60, 5))
    assert np.all(np.diff(rows[:, 1]) > 0)                  # a car gets brighter
    assert rows[:, 2].tolist() == pytest.approx([0.4] * 12)     # a dog; a chair is nothing


def test_a_film_is_looked_at_once(path, looked, tmp_path):
    for cache_of, find in ((PeopleCache, picture_finder.find_people),
                           (ThingsCache, picture_finder.find_things)):
        cache = cache_of(str(tmp_path / "Rivers.kvlab"))
        cache.folders = cache.folders[1:]
        rows = find(path, film(60), cache)
        before = len(looked)
        assert np.array_equal(find(path, film(60), cache), rows) and len(looked) == before
        assert cache.load(film(60, fingerprint="other" * 8)) is None
    assert len(list((tmp_path / "Rivers analysis").iterdir())) == 2     # they aren't mixed up


@pytest.mark.parametrize("count", [1, 3, 6])
def test_very_short_films(path, looked, count):
    rows = picture_finder.find_people(path, film(count), None)
    assert len(rows) == max(1, round(count / 5))
    assert rows[0, 0] < count


def test_it_can_be_cancelled(path, looked, tmp_path):
    cache = PeopleCache(str(tmp_path / "Rivers.kvlab"))
    cache.folders = cache.folders[1:]

    def stop(done, total):
        raise Cancelled
    with pytest.raises(Cancelled):
        picture_finder.find_people(path, film(60), cache, stop)
    assert cache.load(film(60)) is None and len(looked) < 12


def test_only_the_larger_model_is_fetched(path, looked, monkeypatch):
    fetched, seen = [], []
    monkeypatch.setattr(models, "is_here", lambda model: False)
    monkeypatch.setattr(models, "fetch", lambda model, progress: (
        fetched.append(model), progress(1, 2)))
    picture_finder.find_people(path, film(60), None)
    assert fetched == []
    picture_finder.find_things(path, film(60), None,
                               lambda done, total: seen.append(done / total))
    assert fetched == [models.YOLOX]
    assert seen[0] == pytest.approx(0.15) and seen == sorted(seen) and seen[-1] <= 1


def test_the_example_from_the_film_to_the_sections():
    """The real thing, all together."""
    with VideoSource(example_film()) as video:
        source = film(video.frame_count, video.fps)
    rows = picture_finder.find_people(example_film(), source)
    found = on_screen.stretches(rows, source)
    seen = sum(end - start for start, end, _, _ in found["people"])
    assert seen > 0.5 * source.frame_count
