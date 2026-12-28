import pytest

from lab import measure, wording
from lab.compare import Row


@pytest.mark.parametrize("value, text", [
    (None, "—"), (float("nan"), "—"), (0.0, "0.000"), (12.4, "12.40"), (0.03125, "0.03125"),
    (-3.5, "−3.500"), (1234567, "1\u202f234\u202f567"), (12345.6, "12\u202f346")])
def test_number(value, text):
    assert wording.number(value) == text


def test_uncertainty_is_said_only_if_it_is_known():
    assert wording.with_unit(12.4, "s", 0.08) == "12.40 s ± 0.080 s"
    assert wording.with_unit(0.5, "brightness") == "0.5000"
    assert "±" not in wording.with_unit(3.0, "px", None)


def test_values_have_names():
    lines = dict(wording.lines("time_span", measure.time_span(0, 25, 25, 100)))
    assert lines["Duration"].startswith("1.000 s") and lines["Length"].startswith("25 frames")
    assert lines["Share"].startswith("25.00 %")


def test_blank_is_a_dash():
    blank = measure.Result(None, "", None, "", {})
    assert wording.lines("region", blank) == [("Brightness", "—")]


def test_change():
    assert wording.change(Row("x", "s", 2.0, 3.0, 1.0, 1.5)) == ("+1.000", "× 1.50")
    assert wording.change(Row("x", "s", None, 3.0, None, None)) == ("—", "—")
