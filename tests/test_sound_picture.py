"""The sound of a film as a picture along the time of a volume."""

import numpy as np
import pytest

from lab.sound import SILENCE, TONES as ROWS, Sound
from ui.preview.sound_picture import LOUDNESS, TONES, Moments, levels, picture

FRAMES = 100


def beep(first, last, row=30, frames=FRAMES, loud=-20.0):
    """A film that is silent but for one tone from frame *first* to *last*."""
    sound = Sound(frames)
    sound.values["loudness"][:] = SILENCE
    sound.values["loudness"][first:last] = loud
    sound.values["sound_brightness"][first:last] = 1000.0
    sound.tones[first:last, row] = 200
    return sound


def test_every_column_is_the_average_of_its_moments():
    values = np.arange(10.0)
    assert np.allclose(Moments([0, 5], [0, 10]).mean(values), values)
    assert np.allclose(Moments([0, 5], [0, 10], most=5).mean(values), [0.5, 2.5, 4.5, 6.5, 8.5])
    values[:2] = np.nan, 7
    assert np.allclose(Moments([0, 5], [0, 10], most=5).mean(values)[0], 7)


def test_time_may_run_backwards():
    values = np.arange(10.0)
    assert np.allclose(Moments([0, 5], [10, 0]).mean(values), values[::-1])


def test_time_may_run_unevenly():
    """The first half of the volume holds one second, the other half the rest."""
    moments = Moments([0, 10, 20], [0, 10, 100])
    values = np.arange(100.0) < 10
    assert np.mean(moments.mean(values) > 0.5) == pytest.approx(0.5, abs=0.02)


def test_moments_outside_the_film_take_the_nearest():
    assert np.allclose(Moments([0, 1], [-3, 3]).mean(np.arange(3.0)), [0, 0, 0, 0, 1, 2])


@pytest.mark.parametrize("kind", [TONES, LOUDNESS])
@pytest.mark.parametrize("on_light", [False, True])
def test_only_what_sounds_is_seen(kind, on_light):
    image = picture(beep(40, 60), Moments([0, 1], [0, FRAMES]), kind, on_light)
    solid = (image[..., 3] > 200).any(axis=0)
    assert solid[42:58].all()
    assert not solid[:38].any() and not solid[62:].any()


def test_high_tones_are_on_top():
    def middle(row):
        image = picture(beep(0, FRAMES, row), Moments([0, 1], [0, FRAMES]))
        return np.average(np.arange(len(image)), weights=image[:, 50, 3])
    assert middle(70) < middle(10)
    assert middle(70) == pytest.approx((ROWS - 1 - 70 + 0.5) / ROWS * 336, abs=3)


def test_the_wave_is_higher_where_it_is_louder():
    sound = beep(0, FRAMES)
    sound.values["loudness"][50:] = -40.0
    image = picture(sound, Moments([0, 1], [0, FRAMES]), LOUDNESS)
    height = (image[..., 3] > 127).sum(axis=0)
    assert height[10] == pytest.approx(len(image), abs=4)
    assert height[80] == pytest.approx(len(image) * 10 ** -0.5, abs=6)


def test_low_sounds_are_warm_and_high_ones_cool():
    sound = beep(0, FRAMES)
    sound.values["sound_brightness"][:50], sound.values["sound_brightness"][50:] = 200, 5000
    image = picture(sound, Moments([0, 1], [0, FRAMES]), LOUDNESS).astype(int)
    row = len(image) // 2
    assert image[row, 10, 0] > image[row, 10, 2] and image[row, 80, 0] < image[row, 80, 2]


def test_levels_go_from_silence_to_the_loudest():
    sound = beep(50, FRAMES)
    sound.values["loudness"][20:50] = -30.0
    assert np.allclose(levels(sound, np.array([5, 30, 70, 500])), [0, 0.5, 1, 1])
