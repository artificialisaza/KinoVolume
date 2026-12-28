import pytest

from lab import LabError, measure
from lab.model import Annotation, Measurement, Shot, SourceRef
from lab.tools import (
    TOOLS, Place, constrain, geometry, handles, moved_handle, shapes, shifted, snap,
    tool_for_key, value_of)
from tests.lab.projects import FILM

SOURCE = SourceRef(id="A", **FILM)
PLACE = Place(frame=100, x=300, y=200, size=(640, 360), frame_count=1000, span=(50, 90))


def made(name, view, *points, place=PLACE):
    return geometry(TOOLS[name], view, points, place)


def item(kind, shape):
    return Measurement(source="A", kind=kind, geometry=shape)


class TestGeometry:
    def test_keys(self):
        assert "".join(tool.key for tool in TOOLS.values()) == "VTPLARSB"
        assert tool_for_key("s").name == "motion_slope" and tool_for_key("x") is None

    def test_time_span_in_either_direction(self):
        assert made("time_span", "timeline", (20.4, None), (10.2, None)) == {"start": 10, "end": 20}
        assert made("time_span", "side", (-5, 3), (2000, 3)) == {"start": 0, "end": 1000}
        assert made("time_span", "top", (10.1, 3), (10.3, 3)) is None

    def test_points(self):
        assert made("point", "frame", (10.9, 20.1)) == {"frame": 100, "x": 10, "y": 20}
        assert made("point", "side", (7.9, 20.1)) == {"frame": 7, "x": 300, "y": 20}
        assert made("point", "top", (7.9, 20.1)) == {"frame": 7, "x": 20, "y": 200}

    def test_line_and_angle(self):
        assert made("line", "frame", (1.5, 2.5), (9999, -4)) == {
            "frame": 100, "points": [[1, 2], [639, 0]]}
        assert made("line", "frame", (1.2, 2.5), (1.8, 2.1)) is None
        assert made("angle", "frame", (1, 1), (5, 5)) is None
        assert made("angle", "frame", (1, 1), (5, 5), (9, 1))["points"] == [[1, 1], [5, 5], [9, 1]]

    def test_regions_lie_between_pixels(self):
        assert made("region", "frame", (30.4, 40.6), (10.2, 20)) == {
            "frame": 100, "x": 10, "y": 20, "width": 20, "height": 21}
        assert made("region", "frame", (30.4, 40.6), (30.2, 20)) is None

    def test_slope_measures_across_the_slice(self):
        assert made("motion_slope", "top", (50.2, 80), (10.9, 40.5)) == {
            "axis": "x", "at": 200, "points": [[10, 40], [50, 80]]}
        side = made("motion_slope", "side", (1, 8), (2, 9))
        assert (side["axis"], side["at"]) == ("y", 300)
        assert made("motion_slope", "side", (1.1, 8), (1.9, 90)) is None

    def test_boxes(self):
        assert made("box", "frame", (0, 0), (10, 20)) == {
            "start": 50, "end": 90, "x": 0, "y": 0, "width": 10, "height": 20}
        assert made("box", "side", (5, 10), (9, 30)) == {
            "start": 5, "end": 9, "x": 0, "y": 10, "width": 640, "height": 20}
        assert made("box", "top", (5, 10), (9, 30)) == {
            "start": 5, "end": 9, "x": 10, "y": 0, "width": 20, "height": 360}

    def test_only_where_it_makes_sense(self):
        with pytest.raises(LabError):
            made("line", "side", (1, 1), (5, 5))

    def test_shift(self):
        assert constrain("line", (0, 0), (100, 5)) == (100, 0)
        assert constrain("line", (0, 0), (-3, 50)) == (0, 50)
        assert constrain("line", (0, 0), (50, -40)) == (50, -50)
        assert constrain("region", (10, 10), (30, 15)) == (30, 30)
        assert constrain("motion_slope", (10, 10), (30, 15)) == (30, 10)


class TestValues:
    def test_same_as_measure(self):
        assert value_of("time_span", {"start": 10, "end": 60, "step": 3}, SOURCE) == (
            measure.time_span(10, 60, 25, 1000, (3, 3)))
        line = {"frame": 0, "points": [[0, 0], [30, 40]]}
        assert value_of("line", line, SOURCE).value == 50
        slope = {"axis": "x", "at": 0, "points": [[0, 0], [25, 50]]}
        assert value_of("motion_slope", slope, SOURCE) == measure.motion_slope(
            (0, 0), (25, 50), "x", (640, 360), 25)

    def test_no_picture(self):
        with pytest.raises(LabError, match="can't be read"):
            value_of("point", {"frame": 0, "x": 1, "y": 1}, SOURCE)


class TestShapes:
    def test_sections_have_no_place_in_the_picture(self):
        shot = Shot(source="A", start=5, end=9)
        assert shapes(shot, "frame", PLACE) is None
        assert shapes(shot, "timeline", PLACE).points == ((5, 0), (9, 0))
        assert set(handles(shot, "side", PLACE)) == {"start", "end"}

    def test_box_is_solid_only_where_the_crosshair_cuts_it(self):
        box = item("box", {"start": 90, "end": 110, "x": 10, "y": 20, "width": 30, "height": 40})
        assert shapes(box, "frame", PLACE).here
        side = shapes(box, "side", PLACE)
        assert side.points == ((90, 20), (110, 60)) and not side.here      # x = 300 misses it
        assert shapes(box, "top", PLACE).points == ((90, 10), (110, 40))

    def test_slope(self):
        slope = item("motion_slope", {"axis": "x", "at": 200, "points": [[90, 40], [120, 80]]})
        assert shapes(slope, "side", PLACE) is None
        assert shapes(slope, "top", PLACE).here
        assert shapes(slope, "frame", PLACE).points == ((40.5, 200.5), (80.5, 200.5))
        assert handles(slope, "frame", PLACE) == {}

    def test_line_isnt_in_the_slices(self):
        line = item("line", {"frame": 100, "points": [[0, 0], [5, 5]]})
        assert shapes(line, "top", PLACE) is None and shapes(line, "frame", PLACE).here


class TestChanging:
    def test_edges_of_a_section_dont_cross(self):
        shot = Annotation(source="A", track="t", start=50, end=60)
        assert moved_handle(shot, "start", "timeline", (70, None), PLACE) == (59, 60)
        assert moved_handle(shot, "end", "timeline", (5000, None), PLACE) == (50, 1000)

    def test_corners_of_a_region(self):
        region = item("region", {"frame": 1, "x": 10, "y": 20, "width": 30, "height": 40})
        shape = moved_handle(region, "nw", "frame", (4.4, 0), PLACE)
        assert (shape["x"], shape["y"], shape["width"], shape["height"]) == (4, 0, 36, 60)
        shape = moved_handle(region, "se", "frame", (0, 9999), PLACE)
        assert (shape["x"], shape["width"], shape["height"]) == (10, 1, 340)

    def test_corner_of_a_box_in_a_slice_moves_time(self):
        box = item("box", {"start": 90, "end": 110, "x": 10, "y": 20, "width": 30, "height": 40})
        shape = moved_handle(box, "ne", "top", (130, 5), PLACE)
        assert (shape["end"], shape["x"], shape["width"], shape["y"]) == (130, 5, 35, 20)

    def test_points_never_fall_together(self):
        line = item("line", {"frame": 100, "points": [[0, 0], [5, 5]]})
        assert moved_handle(line, "p1", "frame", (0.5, 0.5), PLACE) == line.geometry
        assert moved_handle(line, "p1", "frame", (7.5, 9.5), PLACE)["points"] == [[0, 0], [7, 9]]
        slope = item("motion_slope", {"axis": "y", "at": 3, "points": [[10, 4], [20, 5]]})
        assert moved_handle(slope, "p0", "side", (20, 9), PLACE) == slope.geometry

    def test_shifting_stops_at_the_borders(self):
        region = item("region", {"frame": 1, "x": 10, "y": 20, "width": 30, "height": 40})
        shape = shifted(region, "frame", 9999, -5, PLACE)
        assert (shape["x"], shape["y"], shape["frame"]) == (610, 15, 1)
        line = item("line", {"frame": 100, "points": [[1, 2], [5, 5]]})
        assert shifted(line, "frame", 9999, 0, PLACE)["points"] == [[635, 2], [639, 5]]
        assert shifted(Shot(source="A", start=5, end=9), "timeline", -8, 0, PLACE) == (0, 4)
        slope = item("motion_slope", {"axis": "x", "at": 200, "points": [[90, 40], [120, 80]]})
        moved = shifted(slope, "top", 2, 3, PLACE)
        assert moved["points"] == [[92, 43], [122, 83]] and moved["at"] == 200


class TestSnap:
    def test_within_six_pixels(self):
        assert snap(103, [100, 200], 2) == (100, 100)
        assert snap(103.1, [100, 200], 2) == (103.1, None)
        assert snap(50, [], 1) == (50, None)
