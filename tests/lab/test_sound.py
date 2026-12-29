"""Loudness, pitch and tones, against sounds whose values are known."""

import os
from dataclasses import replace
from fractions import Fraction

import numpy as np
import pytest

from lab import charts, figures, package, store, tables
from lab.features import FEATURES
from lab.sound import (
    HEARD, MEASURES, RATE, SILENCE, TONES, Listener, Sound, SoundCache, note, picture, tone_of)
from tests.lab.projects import two_films


def wave(hertz, seconds, loud=1.0):
    return loud * np.sin(2 * np.pi * hertz * np.arange(round(seconds * RATE)) / RATE)


def heard(samples, fps=25, piece=10000, frames=None):
    samples = np.asarray(samples, np.float32)
    samples = samples.reshape(len(samples), -1)
    listener = Listener(frames or round(len(samples) / RATE * float(fps)), fps, samples.shape[1])
    for start in range(0, len(samples), piece):
        listener.hear(samples[start:start + piece])
    return listener.finish()


# -- loudness -------------------------------------------------------------------------


def test_the_loudness_of_the_standard():
    """BS.1770: a full wave of 997 Hz in one of the front channels is −3.01."""
    one = np.zeros((2 * RATE, 2))
    one[:, 0] = wave(997, 2)
    assert np.median(heard(one).values["loudness"]) == pytest.approx(-3.01, abs=0.05)


def test_two_channels_are_added():
    both = np.column_stack([wave(997, 2)] * 2)
    assert np.median(heard(both).values["loudness"]) == pytest.approx(0.0, abs=0.05)


def test_ten_times_the_wave_is_twenty_louder():
    loud, soft = (np.median(heard(wave(440, 2, part)).values["loudness"]) for part in (0.5, 0.05))
    assert loud - soft == pytest.approx(20, abs=0.01)


def test_the_deep_channel_does_not_count_and_those_behind_count_more():
    def only(channel):
        samples = np.zeros((2 * RATE, 6))
        samples[:, channel] = wave(997, 2)
        return np.median(heard(samples).values["loudness"])
    assert only(3) == SILENCE
    assert only(4) - only(0) == pytest.approx(10 * np.log10(1.41), abs=0.01)


def test_rumble_counts_less_and_high_tones_more():
    deep, middle, high = (np.median(heard(wave(hertz, 2, 0.5)).values["loudness"])
                          for hertz in (25, 997, 4000))
    assert deep < middle - 5
    assert middle + 2 < high


def test_silence():
    sound = heard(np.zeros(2 * RATE))
    assert (sound.values["loudness"] == SILENCE).all()
    assert np.isnan(sound.values["pitch"]).all()
    assert np.isnan(sound.values["sound_brightness"]).all()
    assert not sound.tones.any()
    assert sound.is_silent()
    assert Sound(3).is_silent()


# -- pitch and tones ------------------------------------------------------------------


@pytest.mark.parametrize("hertz", [80, 220, 440, 1000, 3000])
def test_the_pitch_of_a_wave(hertz):
    sound = heard(wave(hertz, 1, 0.3))
    middle = slice(5, 20)
    assert sound.values["pitch"][middle] == pytest.approx(hertz, rel=0.005)
    assert sound.values["sound_brightness"][middle] == pytest.approx(hertz, rel=0.02)
    assert abs(sound.tones[12].argmax() - float(tone_of(hertz))) < 0.6


def test_the_pitch_is_that_of_the_note_and_not_of_its_overtones():
    rich = sum(wave(200 * number, 1, 0.2 / number) for number in range(1, 8))
    assert heard(rich).values["pitch"][5:20] == pytest.approx(200, rel=0.005)
    lacking = sum(wave(200 * number, 1, 0.1) for number in range(2, 8))     # as on a telephone
    assert heard(lacking).values["pitch"][5:20] == pytest.approx(200, rel=0.005)


def test_noise_has_no_pitch():
    noise = np.random.default_rng(1).normal(0, 0.1, 2 * RATE)
    assert np.isnan(heard(noise).values["pitch"]).mean() > 0.95


def test_what_can_hardly_be_heard_has_no_pitch():
    assert np.isnan(heard(wave(440, 1, 0.001)).values["pitch"]).all()


@pytest.mark.parametrize("row", [0, 5, 20, 33, 60, 83])
def test_the_strength_of_a_tone(row):
    """255 is a full wave, and half of it is 6 decibels less, in every row."""
    hertz = 440 * 2 ** ((row - 33) / 12)
    full, half = (int(heard(wave(hertz, 1, loud)).tones[12, row]) for loud in (1.0, 0.5))
    assert full == pytest.approx(255, abs=1)
    assert full - half == pytest.approx(6.02 * 255 / 90, abs=1)


def test_names_of_tones():
    assert float(tone_of(440)) == pytest.approx(33)
    assert [note(hertz) for hertz in (440, 261.63, 65.41, 7902)] == ["A4", "C4", "C2", "B8"]


# -- time -----------------------------------------------------------------------------


@pytest.mark.parametrize("piece", [777, 24000, 10 ** 6])
def test_the_pieces_do_not_matter(piece):
    rng = np.random.default_rng(2)
    samples = np.concatenate([wave(300, 7, 0.4), rng.normal(0, 0.05, 5 * RATE), wave(900, 9, 0.1)])
    whole, parts = heard(samples), heard(samples, piece=piece)
    for name in HEARD:
        np.testing.assert_allclose(whole.values[name], parts.values[name], rtol=1e-3, atol=1e-3)
    assert np.abs(whole.tones.astype(int) - parts.tones).max() <= 1


@pytest.mark.parametrize("fps", [Fraction(24000, 1001), 10, Fraction(30000, 1001)])
def test_a_beep_is_in_its_frame(fps):
    """At 3000 seconds into a film a wrong frame rate would be far off; here it is 60."""
    samples = np.zeros(61 * RATE)
    samples[round(59.5 * RATE):round(60.5 * RATE)] = wave(500, 1, 0.5)
    sound = heard(samples, fps)
    known = np.flatnonzero(~np.isnan(sound.values["pitch"]))
    assert known[0] / float(fps) == pytest.approx(59.5, abs=1.5 / float(fps) + 0.05)
    assert known[-1] / float(fps) == pytest.approx(60.5, abs=1.5 / float(fps) + 0.05)


def test_a_sound_that_ends_early_is_followed_by_silence():
    sound = heard(wave(440, 1, 0.5), frames=100)
    assert len(sound.tones) == 100
    assert (sound.values["loudness"][40:] == SILENCE).all()
    assert sound.values["loudness"][10] > -20


def test_a_sound_longer_than_the_film():
    assert len(heard(wave(440, 5), frames=20).values["pitch"]) == 20


# -- the picture ----------------------------------------------------------------------


def test_high_tones_are_at_the_top():
    shown = picture(heard(wave(440, 2, 0.5)).tones, 10, 40, 1000)
    assert shown.shape == (TONES, 30)           # no more columns than frames
    assert (shown.argmax(axis=0) == TONES - 1 - 33).all()
    assert shown.max() == pytest.approx(1, abs=0.02)
    assert shown.min() == 0


def test_a_quiet_film_can_be_seen_too():
    loud, soft = (picture(heard(wave(440, 2, part)).tones, 0, 50, 50) for part in (0.5, 0.05))
    assert soft == pytest.approx(loud, abs=0.05)


def test_silence_is_dark():
    assert picture(np.zeros((20, TONES), np.uint8), 0, 20, 10).max() == 0


# -- on disk --------------------------------------------------------------------------


def film(frames=50):
    return replace(two_films().sources["A"], frame_count=frames)


def test_it_is_kept(tmp_path):
    cache, source = SoundCache(), film()
    cache.folders = [str(tmp_path)]
    assert cache.load(source) is None
    sound = heard(wave(440, 2, 0.5))
    cache.save(source, sound)
    again = cache.load(source)
    np.testing.assert_array_equal(again.tones, sound.tones)
    for name in HEARD:
        np.testing.assert_array_equal(again.values[name], sound.values[name])


def test_a_damaged_or_foreign_file_is_not_used(tmp_path):
    cache, source = SoundCache(), film()
    cache.folders = [str(tmp_path)]
    cache.save(source, heard(wave(440, 2, 0.5)))
    assert cache.load(replace(source, frame_count=51)) is None
    path = os.path.join(tmp_path, cache.file_name(source))
    with open(path, "wb") as file:
        file.write(b"PK\x03\x04 not much")
    assert cache.load(source) is None


# -- in tables, charts and the package ------------------------------------------------


def listened():
    project = two_films()
    sounds = {}
    for number, source in enumerate(project.sources.values(), 2):
        seconds = source.frame_count / float(source.fps)
        rise = np.linspace(0, 1, round(seconds * RATE))
        sounds[source.id] = heard(wave(220 * number, seconds)[:len(rise)] * rise * 0.5, source.fps,
                                  frames=source.frame_count)
    return project, sounds


def test_everything_that_is_heard_has_its_own_name():
    assert not set(HEARD) & set(FEATURES)
    assert list(MEASURES) == [*FEATURES, *HEARD]


def test_the_matrix_has_what_is_heard():
    project, sounds = listened()
    series = {name: sound.values for name, sound in sounds.items()}
    found = tables.matrix(project, features=series).records()
    assert found[0]["pitch"] == pytest.approx(440, rel=0.01)
    assert {"loudness", "pitch", "sound_brightness"} <= set(found[0])
    louder = [row["loudness"] for row in found if row["source_id"] == "A"]
    assert louder == sorted(louder)


@pytest.mark.parametrize("values", [
    {}, {"pitch": True, "cuts": True}, {"loudness": False}, {"look": "grey"}, {"sources": ["B"]}])
def test_the_chart_of_the_tones(values):
    project, sounds = listened()
    spec = charts.complete(charts.new_spec("tones") | values)
    drawn = figures.figure(spec, charts.tables_for(project, {}, spec, sounds))
    films = len(values.get("sources", project.sources))
    assert len(drawn.axes) == films * (2 if values.get("loudness", True) else 1)
    assert len(drawn.marks) == len([shot for shot in project.shots.values()
                                    if films == 2 or shot.source == "B"])
    assert figures.pixels(drawn, 400).std() > 5


def test_a_film_that_nobody_listened_to():
    project, sounds = listened()
    spec = charts.complete(charts.new_spec("tones"))
    drawn = figures.figure(spec, charts.tables_for(project, {}, spec, {"A": sounds["A"]}))
    assert len(drawn.axes) == 2
    for lacking in ({}, None):
        drawn = figures.figure(spec, charts.tables_for(project, {}, spec, lacking))
        words = " ".join(text.get_text() for text in drawn.findobj(
            lambda item: hasattr(item, "get_text")))
        assert "listened" in words.replace("\n", " ")


def test_the_measures_have_a_chart():
    project, sounds = listened()
    series = {name: sound.values for name, sound in sounds.items()}
    for name in HEARD:
        spec = charts.complete(charts.new_spec("feature") | {"feature": name})
        drawn = figures.figure(spec, charts.tables_for(project, series, spec))
        assert len(drawn.axes) == 2
        assert drawn.axes[0].get_yscale() == ("linear" if name == "loudness" else "log")


def test_the_package_brings_the_sound(tmp_path):
    project, sounds = listened()
    series = {name: sound.values for name, sound in sounds.items()}
    made = package.write_package(project, {}, str(tmp_path), series=series, sounds=sounds)
    own = next(os.path.join(made, name) for name in os.listdir(made)
               if name.endswith(store.SUFFIX))
    cache = SoundCache(own)
    cache.folders = cache.folders[1:]
    np.testing.assert_array_equal(cache.load(project.sources["A"]).tones, sounds["A"].tones)
    with open(os.path.join(made, "versions.json"), encoding="utf-8") as file:
        assert '"analysis_of_the_sound"' in file.read()
