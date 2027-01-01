import time

import cv2
import numpy as np
import pytest

from lab import LabError
from lab.features import FeatureCache, Features
from lab.films import describe_film
from lab.history import History
from lab.model import Group, LabProject, Member, Shot, SourceRef
from lab.shots import (
    Detection, add_cut, agreement, confirm, delete_cut, detect, detection_record, find_cuts,
    is_partial, merge, move_cut, starts_with_cut)
from processing.analysis_job import analyse
from tests.lab.conftest import write_film
from tests.lab.projects import FILM

LENGTHS = (24, 31, 18, 40, 9, 27, 22, 35, 12, 30, 26, 20, 33, 15, 28, 21, 38, 10, 25, 29, 23)


def scene(seed, frames, speed=1.0, grey=False):
    """A pattern with its own colours that drifts, with something moving in front."""
    rng = np.random.default_rng(seed)
    base = rng.integers(30, 200, 3)
    grid = np.clip(base + rng.normal(0, 45, (9, 40, 3)), 0, 255).astype(np.uint8)
    wide = cv2.resize(grid, (900, 180), interpolation=cv2.INTER_CUBIC)
    if grey:
        wide = cv2.cvtColor(cv2.cvtColor(wide, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    for index in range(frames):
        left = int(speed * index)
        picture = wide[:, left:left + 320].copy()
        cv2.circle(picture, (40 + 3 * index % 260, 100), 22, [int(x) for x in 255 - base], -1)
        noise = rng.normal(0, 4, picture.shape)
        yield np.clip(picture + noise, 0, 255).astype(np.uint8)


def difficult_film():
    """20 cuts, 2 fades, a flash and a fast pan.  Returns pictures, cuts and fades."""
    pictures, cuts, fades = [], [], []
    for number, length in enumerate(LENGTHS):
        if number:
            cuts.append(len(pictures))
        shot = list(scene(number, length, speed=18.0 if number == 6 else 1.0))
        if number == 9:
            shot[14] = np.full_like(shot[14], 250)              # a flash
        pictures += shot
    for number in (100, 101):
        for left in np.linspace(1, 0, 12):                      # out into black
            pictures[-12 + round(11 * (1 - left))] = (
                pictures[-12 + round(11 * (1 - left))] * left).astype(np.uint8)
        black = len(pictures)
        pictures += [np.zeros((180, 320, 3), np.uint8)] * 5
        fades.append(black + 2)
        shot = list(scene(number, 40))
        pictures += [(picture * min(1, (index + 1) / 12)).astype(np.uint8)
                     for index, picture in enumerate(shot)]
    return pictures, cuts, fades


@pytest.fixture(scope="module")
def difficult(tmp_path_factory):
    from utils import settings
    folder = tmp_path_factory.mktemp("film")
    old, settings.SETTINGS_FILE = settings.SETTINGS_FILE, str(folder / "settings.json")
    try:
        pictures, cuts, fades = difficult_film()
        path = write_film(folder / "difficult.mp4", pictures)
        return analyse(path, describe_film(path), FeatureCache()), cuts, fades
    finally:
        settings.SETTINGS_FILE = old


def matches(found, true, off=1):
    return sum(any(abs(a - b) <= off for b in true) for a in found)


def made(changes, frame_count=1000, base=0.005):
    """Features where only the change is given: frame -> how much."""
    features = Features(frame_count)
    for name in features.values:
        features.values[name][:] = 0
    features.values["brightness"][:] = features.values["contrast"][:] = 0.5
    rng = np.random.default_rng(0)
    features.values["change_1"][:] = base * rng.uniform(0.8, 1.2, frame_count)
    features.values["change_2"][:] = features.values["change_3"][:] = 0.5
    for frame, value in changes.items():
        features.values["change_1"][frame] = value
    features.done[:] = True
    return features


def film_history(**values):
    project = LabProject()
    history = History(project)
    history.add(SourceRef(id="A", **{**FILM, **values}))
    return history


def starts(history):
    return [shot.start for shot in history.project.in_source("shots", "A")]


def spans(history):
    return [(shot.start, shot.end) for shot in history.project.in_source("shots", "A")]


class TestFinding:
    def test_a_difficult_film(self, difficult):
        features, cuts, fades = difficult
        found = find_cuts(features)
        hard = [cut.frame for cut in found if cut.transition == "cut"]
        soft = [cut.frame for cut in found if cut.transition == "fade"]
        assert len(cuts) == 20
        assert matches(cuts, hard, 0) >= 19
        assert len(hard) - matches(hard, cuts, 0) <= 1
        assert len(soft) == 2 and matches(soft, fades, 3) == 2

    def test_without_the_filter_a_flash_is_two_cuts_or_one(self, difficult):
        features, _, _ = difficult
        flash = sum(LENGTHS[:9]) + 14
        with_flash = [cut.frame for cut in find_cuts(features, Detection(ignore_flashes=False))]
        assert any(abs(frame - flash) <= 1 for frame in with_flash)
        assert not any(abs(cut.frame - flash) <= 1 for cut in find_cuts(features))

    def test_a_cut_with_one_frame_that_mixes_both_shots(self, tmp_path):
        pictures, cuts = [], []
        for number, length in enumerate((30, 26, 34, 22)):
            shot = list(scene(number, length, speed=3.0))
            if pictures:
                cuts.append(len(pictures))
                shot[0] = cv2.addWeighted(pictures[-1], 0.5, shot[0], 0.5, 0)
            pictures += shot
        path = write_film(tmp_path / "blended.mp4", pictures)
        found = [cut.frame for cut in find_cuts(
            analyse(path, describe_film(path), FeatureCache()))]
        assert len(found) == len(cuts) and matches(found, cuts) == len(cuts)

    @pytest.mark.parametrize("across, found", [(0.2, 1), (0.15, 0)])
    def test_two_changes_are_one_cut_only_if_they_add_up(self, across, found):
        features = made({500: 0.1, 501: 0.1}, base=0.02)        # some movement around it
        features.values["change_2"][501] = across
        assert len(find_cuts(features)) == found

    def test_a_cut_over_three_frames_with_a_repeat(self):
        """Mixed frames of a film that was filled up from 18 to 25 frames per second."""
        for changes, across in (({500: 0.12, 501: 0.001, 502: 0.14}, "change_3"),
                                ({500: 0.1, 501: 0.09, 502: 0.08}, "change_3")):
            features = made(changes, base=0.03)
            features.values["change_2"][490:510] = 0.05
            features.values[across][502] = 0.26
            assert len(find_cuts(features)) == 1

    def test_an_old_print_that_flickers(self, tmp_path):
        rng = np.random.default_rng(5)
        pictures, cuts = [], []
        for number, length in enumerate((40, 25, 30, 18, 35)):
            cuts.append(len(pictures))
            for picture in scene(50 + number, length, grey=True):
                pictures.append(np.clip(picture * rng.uniform(0.85, 1.15), 0, 255).astype(np.uint8))
        path = write_film(tmp_path / "old.mp4", pictures, fps=18)
        found = find_cuts(analyse(path, describe_film(path), FeatureCache()))
        assert [cut.frame for cut in found] == cuts[1:]

    def test_more_sensitive_finds_more(self):
        features = made({200: 0.4, 400: 0.09, 600: 0.045})
        counts = [len(find_cuts(features, Detection(value))) for value in (0, 50, 100)]
        assert counts == [1, 2, 3]

    def test_a_clear_cut_is_more_certain(self):
        clear, weak = find_cuts(made({200: 0.6, 400: 0.08}))
        assert 0.5 <= weak.confidence < clear.confidence <= 1

    def test_the_clearer_of_two_that_are_too_close(self):
        features = made({200: 0.2, 203: 0.3})
        assert [cut.frame for cut in find_cuts(features, Detection(shortest=4))] == [203]
        assert [cut.frame for cut in find_cuts(features, Detection(shortest=2))] == [200, 203]

    @pytest.mark.parametrize("times", (2, 3))
    def test_repeated_frames_are_no_reason_for_a_cut(self, times):
        """Films on twos and threes: only every second or third frame is a new picture."""
        features = made({300: 0.5, 600: 0.5}, base=0.06)
        change = features.values["change_1"]
        change[np.arange(len(change)) % times != 0] = 0.002
        assert [cut.frame for cut in find_cuts(features)] == [300, 600]

    def test_a_silent_film_in_25_frames(self):
        features = made({300: 0.4, 450: 0.4}, base=0.08)
        features.values["change_1"][np.arange(1000) % 4 == 1] = 0.001
        assert [cut.frame for cut in find_cuts(features)] == [300, 450]

    @pytest.mark.parametrize("around, across, cuts", [
        ((0.09, 0.001, 0.122, 0.273, 0.113, 0.108, 0.001), 0.3, 1),    # movement around a cut
        ((0.006, 0.014, 0.005, 0.15, 0.002, 0.147, 0.146), 0.216, 0)])  # someone begins to move
    def test_a_repeat_beside_a_cut_and_beside_a_movement(self, around, across, cuts):
        """Both are from Night of the Living Dead, where every fifth frame is a repeat."""
        features = made({}, base=around[-2])
        change = features.values["change_1"]
        change[np.arange(len(change)) % 5 == 0] = 0.001
        change[497:504] = around
        features.values["change_2"][:] = features.values["change_3"][:] = across
        assert [cut.frame for cut in find_cuts(features)] == [500] * cuts

    def test_only_what_was_analysed(self):
        features = made({200: 0.4, 500: 0.4, 600: 0.4})
        features.done[:500] = features.done[800:] = False
        assert [cut.frame for cut in find_cuts(features)] == [600]

    def test_black_between_two_cuts_is_no_fade(self):
        features = made({200: 0.4, 250: 0.4})
        for name in ("brightness", "contrast"):
            features.values[name][200:250] = 0
        assert [(cut.frame, cut.transition) for cut in find_cuts(features)] == [
            (200, "cut"), (250, "cut")]

    def test_from_a_fade_out_straight_into_a_picture(self):
        features = made({250: 0.4})
        for name in ("brightness", "contrast"):
            features.values[name][230:250] = 0
        assert [(cut.frame, cut.transition) for cut in find_cuts(features)] == [(250, "fade")]

    def test_quick_for_a_long_film(self):
        features = made({frame: 0.4 for frame in range(100, 150_000, 100)}, 150_000)
        start = time.process_time()
        assert len(find_cuts(features)) == 1499
        assert time.process_time() - start < 0.3

    def test_impossible_settings(self):
        for values in ({"sensitivity": 101}, {"window": 0}, {"shortest": 0}):
            with pytest.raises(LabError):
                Detection(**values)


CUTS = {200: 0.4, 400: 0.4, 600: 0.09, 800: 0.4}


class TestDetecting:
    def test_shots_fill_the_film(self):
        history = film_history()
        changes = detect(history, "A", made(CUTS))
        assert spans(history) == [(0, 200), (200, 400), (400, 600), (600, 800), (800, 1000)]
        assert (changes.found, changes.new, changes.gone, changes.corrected) == (4, 4, 0, 0)
        assert {shot.origin for shot in history.project.shots.values()} == {"auto"}
        assert history.undo() == "Find shots"
        assert not history.project.shots and not history.project.analysis_settings

    def test_settings_and_version_are_kept(self):
        history = film_history()
        detect(history, "A", made(CUTS), Detection(sensitivity=60))
        record = detection_record(history.project, "A")
        assert record["method"] == "shots/3"
        assert record["settings"]["sensitivity"] == 60
        assert record["features"]["version"] == 1

    def test_corrections_survive(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        shots = {shot.start: shot for shot in history.project.shots.values()}
        move_cut(history, shots[200].id, 230)
        delete_cut(history, shots[400].id)
        added = add_cut(history, "A", 700)
        confirm(history, shots[800].id)
        for sensitivity in (0, 100, 50, 20):
            detect(history, "A", made(CUTS), Detection(sensitivity=sensitivity))
            places = starts(history)
            assert {0, 230, 700, 800} <= set(places)
            assert not {200, 400} & set(places)
            assert (600 in places) == (sensitivity >= 50)
        assert history.project.shots[added.id].start == 700
        assert history.project.shots[shots[200].id].start == 230

    def test_a_shot_with_a_note_or_a_theme_stays(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        shots = {shot.start: shot for shot in history.project.shots.values()}
        history.change(shots[600].id, note="The door")
        assert detect(history, "A", made(CUTS), Detection(sensitivity=0)).gone == 0
        history.undo()
        history.undo()
        history.add(Group(name="doors", members=(Member("shot", "A", shots[600].id, 600, 800),)))
        detect(history, "A", made(CUTS), Detection(sensitivity=0))
        assert shots[600].id in history.project.shots

    def test_shots_keep_their_id(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        before = {shot.start: shot.id for shot in history.project.shots.values()}
        detect(history, "A", made(CUTS), Detection(sensitivity=0))
        after = {shot.start: shot.id for shot in history.project.shots.values()}
        assert 600 not in after
        assert all(before[start] == item for start, item in after.items())
        history.undo()
        assert {shot.start: shot.id for shot in history.project.shots.values()} == before

    def test_a_section_and_then_the_rest(self):
        history, features = film_history(), made(CUTS)
        features.done[:300] = features.done[700:] = False
        detect(history, "A", features)
        assert spans(history) == [(300, 400), (400, 600), (600, 700)]
        partial = [is_partial(history.project, shot)
                   for shot in history.project.in_source("shots", "A")]
        assert partial == [True, False, True]
        confirm(history, *history.project.shots)
        features.done[:] = True
        detect(history, "A", features)      # 300 and 700 were no cuts, only the edges
        assert starts(history) == [0, 200, 400, 600, 800]
        assert not any(is_partial(history.project, shot)
                       for shot in history.project.shots.values())

    def test_a_list_with_a_gap_keeps_its_borders(self):
        history = film_history()
        history.add(Shot(source="A", start=0, end=100), Shot(source="A", start=150, end=220))
        detect(history, "A", made({400: 0.4}))
        assert starts(history) == [0, 100, 150, 220, 400]

    def test_nothing_analysed(self):
        with pytest.raises(LabError, match="analysed"):
            detect(film_history(), "A", Features(1000))

    def test_a_film_with_very_many_shots(self):
        """Also going back must not take long."""
        count = 60_000
        history = film_history(frame_count=count)
        features = made({frame: 0.4 if frame % 24 else 0.09
                         for frame in range(12, count, 12)}, count)
        start = time.process_time()
        assert detect(history, "A", features).found == 4999
        detect(history, "A", features, Detection(sensitivity=0))
        history.undo()
        assert len(history.project.shots) == 5000
        assert time.process_time() - start < 4


class TestCorrecting:
    @pytest.fixture
    def history(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        return history

    def test_add_to_an_empty_film(self):
        history = film_history()
        shot = add_cut(history, "A", 300)
        assert spans(history) == [(0, 300), (300, 1000)]
        assert shot.origin == "manual"
        assert agreement(history.project, "A") is None

    def test_add_in_a_gap(self):
        history = film_history()
        history.add(Shot(source="A", start=0, end=100), Shot(source="A", start=500, end=600))
        add_cut(history, "A", 100)
        add_cut(history, "A", 200)
        add_cut(history, "A", 700)
        assert spans(history) == [(0, 100), (100, 200), (200, 500), (500, 600), (600, 700),
                                  (700, 1000)]

    def test_impossible_cuts(self, history):
        for frame, reason in ((0, "before"), (1000, "before"), (200, "already")):
            with pytest.raises(LabError, match=reason):
                add_cut(history, "A", frame)

    def test_move(self, history):
        shot = history.project.in_source("shots", "A")[1]
        for frame in (201, 202, 203):
            move_cut(history, shot.id, frame, key="nudge")
        assert spans(history)[:2] == [(0, 203), (203, 400)]
        history.undo()
        assert spans(history)[:2] == [(0, 200), (200, 400)]
        for frame in (0, 400):
            with pytest.raises(LabError, match="at least one frame"):
                move_cut(history, shot.id, frame)
        with pytest.raises(LabError, match="before"):
            move_cut(history, history.project.in_source("shots", "A")[0].id, 5)

    def test_merging_loses_no_work(self, history):
        one, two, three = history.project.in_source("shots", "A")[:3]
        history.change(two.id, label="Door", note="opens", tags=("a", "b"))
        history.change(three.id, note="closes", tags=("b", "c"))
        history.add(Group(id="g", name="doors", members=(
            Member("shot", "A", two.id, 200, 400), Member("shot", "A", three.id, 400, 600))))
        merged = merge(history, [three.id, one.id, two.id])
        assert (merged.id, merged.start, merged.end) == (one.id, 0, 600)
        assert (merged.label, merged.note, merged.tags) == ("Door", "opens\ncloses", ("a", "b", "c"))
        members = history.project.groups["g"].members
        assert [member.ref for member in members] == [one.id]
        assert history.undo() == "Merge shots"
        assert len(history.project.groups["g"].members) == 2
        history.project.check_all()

    def test_only_neighbours_merge(self, history):
        shots = history.project.in_source("shots", "A")
        with pytest.raises(LabError, match="follow"):
            merge(history, [shots[0].id, shots[2].id])
        with pytest.raises(LabError, match="two"):
            merge(history, [shots[0].id])
        with pytest.raises(LabError, match="before"):
            delete_cut(history, shots[0].id)


class TestAgreement:
    def test_every_kind_of_correction_is_counted(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        shots = {shot.start: shot for shot in history.project.shots.values()}
        move_cut(history, shots[200].id, 203)
        delete_cut(history, shots[400].id)
        add_cut(history, "A", 700)
        add_cut(history, "A", 900)
        confirm(history, shots[800].id)
        result = agreement(history.project, "A")
        assert (result.found, result.kept, result.moved, result.removed, result.added) == (
            4, 2, 1, 1, 2)
        assert result.unchecked == 1
        assert result.precision == pytest.approx(3 / 4)
        assert result.recall == pytest.approx(3 / 5)
        detect(history, "A", made(CUTS))
        assert agreement(history.project, "A") == result

    def test_a_deleted_cut_that_is_put_back(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        delete_cut(history, next(shot.id for shot in history.project.shots.values()
                                 if shot.start == 400))
        add_cut(history, "A", 400)
        result = agreement(history.project, "A")
        assert (result.kept, result.removed, result.added) == (4, 0, 0)

    def test_the_first_shot_does_not_begin_with_a_cut(self):
        history = film_history()
        detect(history, "A", made(CUTS))
        assert len(starts_with_cut(history.project, "A")) == 4
