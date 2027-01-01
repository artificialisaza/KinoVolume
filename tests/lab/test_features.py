import os

import cv2
import numpy as np
import pytest

from export.export_result import Cancelled
from lab.features import (
    FEATURES, AnalysisSettings, FeatureCache, Features, features_of, local_folder, shrink)
from lab.films import describe_film
from lab.measure import brightness_of
from processing import analysis_job
from processing.analysis_job import analyse
from tests.lab.conftest import write_film


def plain(color, size=(90, 160)):
    return np.full((*size, 3), color, np.uint8)


@pytest.fixture
def film(tmp_path):
    """60 frames of a moving pattern, larger than the size that is analysed."""
    rng = np.random.default_rng(1)
    wide = cv2.resize(rng.integers(0, 255, (18, 80, 3), np.uint8), (1200, 270))
    path = write_film(tmp_path / "film.mp4", [wide[:, 5 * i:5 * i + 480] for i in range(60)])
    return path, describe_film(path)


class TestOneFrame:
    def test_grey(self):
        values = features_of([], plain(128), 25)
        assert values["brightness"] == pytest.approx(128 / 255, abs=1e-5)
        assert values["contrast"] == pytest.approx(0, abs=1e-5)
        assert values["colorfulness"] == pytest.approx(0, abs=1e-4)
        assert values["edges"] == 0
        assert values["lightness"] == pytest.approx(53.6, abs=0.1)     # sRGB 128
        assert not any(name in values for name in ("change_brightness", "motion", "change_2"))

    def test_brightness_is_the_one_of_the_measurements(self):
        picture = np.random.default_rng(0).integers(0, 255, (90, 160, 3), np.uint8)
        values = features_of([], picture, 25)
        assert values["brightness"] == pytest.approx(brightness_of(picture).mean(), abs=1e-5)
        assert values["contrast"] == pytest.approx(brightness_of(picture).std(), abs=1e-5)

    def test_colors_have_their_sign(self):
        assert features_of([], plain((200, 40, 40)), 25)["green_red"] > 40
        assert features_of([], plain((40, 200, 40)), 25)["green_red"] < -40
        assert features_of([], plain((40, 40, 200)), 25)["blue_yellow"] < -40

    def test_from_black_to_white_is_the_largest_change(self):
        values = features_of([plain(0)], plain(255), 25)
        assert values["change_brightness"] == pytest.approx(1)
        assert values["change_hue"] == values["change_saturation"] == 0

    def test_hue_goes_around(self):
        """Two reds on both sides of 0 degrees are close to each other."""
        near = features_of([plain((255, 0, 20))], plain((255, 20, 0)), 25)["change_hue"]
        opposite = features_of([plain((255, 0, 0))], plain((0, 255, 255)), 25)["change_hue"]
        assert near < 0.07
        assert opposite == pytest.approx(1, abs=0.01)

    def test_grey_has_no_change_of_hue(self):
        """In a black-and-white film, the noise of its compression is no colour."""
        assert features_of([plain((100, 101, 100))], plain((101, 100, 100)), 25)[
            "change_hue"] < 0.01

    def test_movement_is_a_speed(self):
        rng = np.random.default_rng(2)
        wide = cv2.GaussianBlur(rng.integers(0, 255, (90, 200, 3), np.uint8), (0, 0), 3)
        wide = cv2.normalize(wide, None, 0, 255, cv2.NORM_MINMAX)
        first, second = wide[:, 10:170], wide[:, 12:172]
        slow, fast = (features_of([first], second, fps, motion=True)["motion"]
                      for fps in (25, 50))
        assert slow == pytest.approx(100 * 2 / 160 * 25, rel=0.15)     # 2 pixels per frame
        assert fast == pytest.approx(2 * slow)

    def test_the_three_frames_before(self):
        values = features_of([plain(0), plain(255), plain(255)], plain(0), 25)
        assert values["change_brightness"] == pytest.approx(1)
        assert values["change_1"] == values["change_2"] > 0.5
        assert values["change_3"] == 0

    def test_flicker_is_no_change_of_the_picture(self):
        picture = np.random.default_rng(3).integers(40, 160, (90, 160, 3), np.uint8)
        darker = (picture * 0.8).astype(np.uint8)
        values = features_of([picture], darker, 25)
        assert values["change_brightness"] > 0.07
        assert values["change_1"] < 0.03

    def test_small_pictures_are_not_enlarged(self):
        assert shrink(plain(0), 320).shape == (90, 160, 3)
        assert shrink(plain(0, (1080, 1920)), 320).shape == (180, 320, 3)


class TestFilm:
    def test_the_size_of_the_batches_changes_nothing(self, film, tmp_path):
        path, source = film
        settings = AnalysisSettings(motion=True)
        results = []
        for batch in (1, 7, 64):
            cache = FeatureCache()
            cache.folders = [str(tmp_path / str(batch))]
            results.append(analyse(path, source, cache, settings, batch=batch))
        for name in settings.names():
            for other in results[1:]:
                np.testing.assert_array_equal(results[0].values[name], other.values[name])
        assert np.isnan(results[0].values["change_brightness"][0])
        assert not np.isnan(results[0].values["motion"][1:]).any()

    def test_what_is_known_is_not_read_again(self, film, monkeypatch):
        path, source = film
        analyse(path, source, FeatureCache())
        monkeypatch.setattr(analysis_job, "VideoSource", None)
        assert analyse(path, source, FeatureCache()).done.all()

    def test_parts_together_are_the_same_as_the_whole(self, film, tmp_path):
        path, source = film
        parts, whole = FeatureCache(), FeatureCache()
        whole.folders = [str(tmp_path / "whole")]
        assert analyse(path, source, parts, start=20, end=35).known() == [(20, 35)]
        together = analyse(path, source, parts)
        for name, values in analyse(path, source, whole).values.items():
            np.testing.assert_allclose(together.values[name], values, atol=1e-6)

    def test_cancelling_keeps_what_was_done(self, film):
        path, source = film

        def stop(done, total):
            assert total == 60
            if done >= 20:
                raise Cancelled

        with pytest.raises(Cancelled):
            analyse(path, source, FeatureCache(), progress=stop, batch=10)
        assert FeatureCache().load(source).known() == [(0, 20)]
        seen = []
        analyse(path, source, FeatureCache(), progress=lambda *report: seen.append(report))
        assert seen[-1] == (40, 40)

    def test_a_file_with_fewer_frames_than_it_says(self, film):
        """The missing ones are blank, and aren't tried again each time."""
        path, source = film
        source = source.changed(frame_count=63)
        features = analyse(path, source, FeatureCache())
        assert features.missing() == []
        assert np.isnan(features.values["brightness"][60:]).all()
        assert not np.isnan(features.values["brightness"][:60]).any()

    def test_films_of_different_size_compare(self, film, tmp_path):
        path, source = film
        pictures = []
        video = cv2.VideoCapture(path)
        for _ in range(10):
            pictures.append(cv2.cvtColor(video.read()[1], cv2.COLOR_BGR2RGB))
        large = write_film(tmp_path / "large.mp4", [cv2.resize(p, (960, 540)) for p in pictures])
        one = analyse(path, source, FeatureCache(), end=10)
        two = analyse(large, describe_film(large), FeatureCache())
        for name in ("brightness", "contrast", "lightness", "change_brightness"):
            np.testing.assert_allclose(one.values[name][1:10], two.values[name][1:10], rtol=0.1)


class TestCache:
    def test_other_settings_are_another_file(self, film):
        path, source = film
        analyse(path, source, FeatureCache())
        assert not FeatureCache().load(source, AnalysisSettings(motion=True)).done.any()
        assert FeatureCache().best(source).done.all()

    def test_beside_the_project(self, film, tmp_path):
        path, source = film
        project = str(tmp_path / "work" / "My film.kvlab")
        analyse(path, source, FeatureCache(project))
        there = tmp_path / "work" / "My film analysis"
        assert len(os.listdir(there)) == 1
        for name in os.listdir(local_folder()):         # a colleague got the folder
            os.remove(os.path.join(local_folder(), name))
        assert FeatureCache(project).load(source).done.all()

    def test_damaged_and_foreign_files_are_ignored(self, film):
        path, source = film
        analyse(path, source, FeatureCache())
        name = os.path.join(local_folder(), os.listdir(local_folder())[0])
        assert not FeatureCache().load(source.changed(frame_count=61)).done.any()
        with open(name, "r+b") as file:
            file.truncate(900)
        assert not FeatureCache().load(source).done.any()
        assert analyse(path, source, FeatureCache()).done.all()

    def test_no_name_of_the_film_or_its_folder_is_in_it(self, film):
        path, source = film
        analyse(path, source, FeatureCache())
        name = os.path.join(local_folder(), os.listdir(local_folder())[0])
        with np.load(name) as file:
            assert not {"path", "name"} & set(file.files)


def test_series_for_the_tables():
    features = Features(5)
    for name in features.values:
        features.values[name][:] = 1
    series = features.series(cuts=[2])
    assert set(series) == set(FEATURES) - {"motion"}
    assert np.isnan(series["change_brightness"][2])
    assert not np.isnan(series["brightness"]).any()
    assert not np.isnan(features.values["change_brightness"]).any()
