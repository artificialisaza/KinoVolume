from fractions import Fraction

import pytest

from lab import LabError
from lab.units import (
    can_drop_frames, clock, frame_at, frame_rate, parse_time, parse_timecode, percent, seconds,
    span_uncertainty, timecode)


@pytest.mark.parametrize("given, exact", [
    (25, Fraction(25)), (25.0, Fraction(25)), (23.976, Fraction(24000, 1001)),
    (23.976023976023978, Fraction(24000, 1001)), (23.98, Fraction(24000, 1001)),
    (29.97, Fraction(30000, 1001)), (59.94, Fraction(60000, 1001)), (24, Fraction(24)),
    (12.5, Fraction(25, 2)), (16.666666, Fraction(50, 3)), ([30000, 1001], Fraction(30000, 1001))])
def test_exact_frame_rates(given, exact):
    assert frame_rate(given) == exact


@pytest.mark.parametrize("fps", [0, -25, float("nan"), [25, 0], [1]])
def test_impossible_frame_rates(fps):
    with pytest.raises(LabError):
        frame_rate(fps)


def test_one_hour_at_29_97():
    """107892 frames are an hour on the clock, but 3.6 s less in plain timecode."""
    assert seconds(107892, 29.97) == pytest.approx(3599.9964)
    assert timecode(107892, 29.97, drop=True) == "01:00:00;00"
    assert timecode(107892, 29.97) == "00:59:56:12"
    assert timecode(108000, 29.97) == "01:00:00:00"
    assert clock(107892, 29.97) == "0:59:59.996"


def test_dropped_numbers():
    assert timecode(1799, 29.97, drop=True) == "00:00:59;29"
    assert timecode(1800, 29.97, drop=True) == "00:01:00;02"
    assert timecode(17982, 29.97, drop=True) == "00:10:00;00"  # the tenth minute drops none
    assert timecode(3600, 59.94, drop=True) == "00:01:00;04"
    with pytest.raises(LabError, match="left out"):
        parse_timecode("00:01:00;01", 29.97)


@pytest.mark.parametrize("fps", [24, 25, 23.976, 30, 50])
def test_no_drop_frame_elsewhere(fps):
    assert not can_drop_frames(fps)
    with pytest.raises(LabError):
        timecode(100, fps, drop=True)


@pytest.mark.parametrize("fps, drop", [
    (25, False), (23.976, False), (12.5, False), (29.97, True), (59.94, True), (29.97, False)])
def test_timecode_can_be_read_back(fps, drop):
    for frame in range(0, 400000, 1237):
        assert parse_timecode(timecode(frame, fps, drop), fps) == frame


@pytest.mark.parametrize("text, frame", [
    ("62.5", 1562), ("62,5 s", 1562), ("1:02", 1550), ("0:01:02.5", 1562), ("90", 2250),
    ("1:00:00", 90000), ("00:01:02:12", 1562), (" 0:00:04.840 ", 121)])
def test_times_that_someone_types(text, frame):
    assert parse_time(text, 25) == pytest.approx(frame, abs=0.5)


@pytest.mark.parametrize("text", ["", "abc", "1:75", "1:61:00", "-3", "1::2", "00:00:01:25"])
def test_what_is_not_a_time(text):
    with pytest.raises(LabError):
        parse_time(text, 25)


@pytest.mark.parametrize("fps", [25, 23.976, 29.97, 59.94, 12.5])
def test_a_clock_can_be_read_back(fps):
    for frame in range(0, 400000, 1237):
        assert parse_time(clock(frame, fps), fps) == frame


@pytest.mark.parametrize("text", ["", "12", "00:61:00:00", "00:00:00:25", "a:b:c:d"])
def test_wrong_timecodes(text):
    with pytest.raises(LabError):
        parse_timecode(text, 25)


@pytest.mark.parametrize("fps", [23.976, 25, 29.97, 12.5])
def test_a_frame_is_found_by_its_time(fps):
    for frame in range(0, 300000, 733):
        assert frame_at(seconds(frame, fps), fps) == frame
        assert frame_at(round(seconds(frame, fps), 6), fps) == frame


def test_shares_and_uncertainty():
    assert percent(160, 640) == 25
    with pytest.raises(LabError):
        percent(1, 0)
    assert span_uncertainty(10) == 20       # both ends come from a volume with skip 10
    assert span_uncertainty(10, 1) == 11    # one of them was refined
