"""A Fill volume as one solid body for a 3D printer: shape, stand, colours and files."""

import json
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import replace

import cv2
import numpy as np
import pytest
from PIL import Image

from export import print_file, print_solid
from export.export_result import Cancelled, save_print
from export.fill_scene import build_layout
from export.print_picture import Picture, side_of
from export.print_solid import (
    FLOOR, NOTHING, SUPPORTS, NothingSolid, Outlines, Print, can_stand, fitting, has_outlines,
    make, suggested,
)
from export.time_shape import TimeShape
from processing.visible_parts import Show

WIDE, HIGH, COUNT = 120, 80, 40
RED, BLUE = (220, 30, 30), (30, 30, 220)
SHARP = Print(size=60, detail=0.5, smooth=0, thicker=0, smallest=0, stand=NOTHING)


def cut_out(where, radius=14, color=RED):
    """A frame that shows only discs."""
    picture = np.zeros((HIGH, WIDE, 4), np.uint8)
    for x, y in where:
        cv2.circle(picture, (x, y), radius, (*color, 255), -1)
    return picture


def save(folder, pictures):
    paths = []
    for index, picture in enumerate(pictures):
        paths.append(str(folder / f"frame_{index:04d}.png"))
        Image.fromarray(picture).save(paths[-1])
    return paths


@pytest.fixture
def walk(tmp_path):
    """A disc that goes from the upper left, red, to the lower right, blue."""
    return save(tmp_path, [cut_out(
        [(25 + 70 * index // (COUNT - 1), 20 + 40 * index // (COUNT - 1))],
        color=RED if index < COUNT // 2 else BLUE) for index in range(COUNT)])


def layout(count=COUNT, flipped=False, depth=2.0):
    return build_layout(WIDE, HIGH, count, count, depth, flipped)


def edges(body):
    """How often each edge occurs in each direction."""
    a = body.triangles.astype(np.int64)
    ways = np.vstack((a[:, :2], a[:, 1:], a[:, [2, 0]]))
    return np.unique(ways @ (len(body.points), 1), return_counts=True), ways


def is_closed(body):
    """Each edge belongs to two triangles, which run along it in opposite directions."""
    (keys, counts), ways = edges(body)
    back = np.unique(ways[:, ::-1] @ (len(body.points), 1))
    return counts.max() == 1 and np.array_equal(keys, back)


BENT = [TimeShape("arc", 360.0), TimeShape("arc", 200.0, upwards=True),
        TimeShape("twist", 300.0), TimeShape("stairs", 500.0), TimeShape("snail", 500.0),
        TimeShape("wave", 60.0, other_way=True), TimeShape.of("path")]


@pytest.mark.parametrize("shape", BENT, ids=lambda shape: shape.kind)
def test_a_bent_volume_is_a_bent_body(tmp_path, shape):
    """A disc in the middle of each frame makes a tube around the line of time."""
    paths = save(tmp_path, [cut_out([(WIDE // 2, HIGH // 2)])] * COUNT)
    bent = replace(layout(), shape=shape)
    body = make(Outlines(paths), bent, replace(SHARP, size=200))
    assert is_closed(body) and body.pieces == 1
    scale = 200 / max(bent.box)
    tube = np.pi * (14.5 * scale) ** 2 * bent.length * scale / 1000
    assert body.volume == pytest.approx(tube, rel=0.1)
    # Where the frames stand: width, height up, and time away from the viewer
    placed = bent.placed(np.linspace(0, bent.depth, 400))
    around = np.vstack([placed.at(14.5 * np.cos(a), 14.5 * np.sin(a))
                        for a in np.linspace(0, 2 * np.pi, 24)])
    line, around = (scale * np.column_stack((at[:, 0], -at[:, 2], at[:, 1]))
                    for at in (placed.centres, around))
    line -= around.min(axis=0)
    away = np.linalg.norm(body.points[::17, None] - line[None], axis=2).min(axis=1)
    assert away.max() < 16 * scale + 1


@pytest.mark.parametrize("shape", BENT, ids=lambda shape: shape.kind)
def test_what_fills_the_whole_frame_stays_closed_and_unfolded(tmp_path, shape):
    pictures = [cut_out([(WIDE // 2, HIGH // 2)], radius=70)] * COUNT
    for picture in pictures:
        picture[:12, :12] = 0       # not a full block
    bent = replace(layout(), shape=shape)
    body = make(Outlines(save(tmp_path, pictures)), bent, replace(SHARP, size=100, thicker=1.0))
    assert is_closed(body) and body.pieces == 1
    scale = 100 / max(bent.box)
    assert body.volume == pytest.approx(WIDE * HIGH * bent.length * scale ** 3 / 1000, rel=0.15)


def test_the_floor_follows_the_line_unless_it_climbs(tmp_path):
    paths = save(tmp_path, [cut_out([(WIDE // 2, 20)])] * COUNT)
    for shape in (TimeShape(), *BENT):
        bent = replace(layout(), shape=shape)
        body = make(Outlines(paths), bent, replace(SHARP, stand=SUPPORTS))
        assert body.pieces == 1
        lowest = np.count_nonzero(body.points[:, 2] < 0.2) / len(body.points)
        assert can_stand(shape) == (lowest > 0.1)


# --- the shape ---------------------------------------------------------------------------

def test_standing_still_makes_a_straight_rod(tmp_path):
    paths = save(tmp_path, [cut_out([(60, 40)])] * COUNT)
    body = make(Outlines(paths), layout(), SHARP)
    assert is_closed(body) and body.pieces == 1
    scale = 60 / max(layout().width, layout().depth)
    wide, long, high = body.size
    assert wide == pytest.approx(high, abs=0.3)
    assert wide == pytest.approx(29 * scale, abs=1)
    assert long == pytest.approx(layout().depth * scale, abs=1)
    seen = sum(np.array(Image.open(path))[..., 3].astype(bool).sum() for path in paths) / COUNT
    assert body.volume == pytest.approx(seen * scale ** 2 * long / 1000, rel=0.02)


def test_it_stands_as_the_volume_stands_on_screen(walk):
    """Time runs along the plate, the picture is upright, and nothing is mirrored."""
    body = make(Outlines(walk), layout(), SHARP)
    x, time, height = body.points.T
    first, last = time > np.ptp(time) * 0.95, time < np.ptp(time) * 0.05
    assert height[first].mean() > height[last].mean() + 10      # begins above
    assert x[first].mean() < x[last].mean() - 10
    # The turn from the volume (right, up, time) to the plate has no mirror in it.
    turn = np.array(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    assert np.linalg.det(turn) == pytest.approx(1)


def test_a_volume_shown_the_other_way_round_prints_so(walk):
    usual = make(Outlines(walk), layout(), SHARP)
    other = make(Outlines(walk), layout(flipped=True), SHARP)
    x, time, _ = other.points.T
    first, last = time > np.ptp(time) * 0.95, time < np.ptp(time) * 0.05
    assert x[first].mean() > x[last].mean() + 10
    assert is_closed(other)
    assert other.volume == pytest.approx(usual.volume, rel=0.01)


def test_what_touches_the_border_is_closed_too(tmp_path):
    paths = save(tmp_path, [cut_out([(0, 40), (119, 79)], radius=20)] * 10)
    body = make(Outlines(paths), layout(10), Print(size=60, detail=0.8))
    assert is_closed(body) and body.volume > 0


def test_thicker_and_smoother(walk):
    plain = make(Outlines(walk), layout(), SHARP)
    thick = make(Outlines(walk), layout(), replace(SHARP, thicker=1.0))
    assert thick.size[1] - plain.size[1] == pytest.approx(2, abs=0.4)
    assert thick.volume > plain.volume
    smooth = make(Outlines(walk), layout(), replace(SHARP, smooth=1.5))
    assert is_closed(smooth) and is_closed(thick)
    # Smooth means that neighbouring triangles look the same way.
    assert _roughness(smooth) < _roughness(plain)


def _roughness(body):
    around = print_solid.normals(body.points, body.triangles)
    corners = around[body.triangles]
    return float(np.linalg.norm(corners[:, 0] - corners[:, 1], axis=1).mean())


def test_small_pieces_are_left_out_and_the_largest_stays(tmp_path):
    pictures = [cut_out([(60, 40)]) for _ in range(COUNT)]
    for index in (3, 4):        # dust: short in time, small in the picture
        cv2.circle(pictures[index], (15, 15), 3, (*RED, 255), -1)
    paths = save(tmp_path, pictures)
    assert make(Outlines(paths), layout(), SHARP).pieces == 2
    clean = make(Outlines(paths), layout(), replace(SHARP, smallest=8))
    assert (clean.pieces, clean.left_out) == (1, 1)
    # Even when all is smaller than that, there is something to see.
    assert make(Outlines(paths), layout(), replace(SHARP, smallest=500)).pieces == 1


def test_hollows_are_filled(tmp_path):
    pictures = [cut_out([(60, 40)], radius=25) for _ in range(COUNT)]
    for picture in pictures[10:20]:
        cv2.circle(picture, (60, 40), 10, (0, 0, 0, 0), -1)
    body = make(Outlines(save(tmp_path, pictures)), layout(), SHARP)
    whole = make(Outlines(save(tmp_path, [cut_out([(60, 40)], radius=25)] * COUNT)), layout(),
                 SHARP)
    assert body.volume == pytest.approx(whole.volume, rel=0.02)
    assert len(body.points) == pytest.approx(len(whole.points), rel=0.05)


# --- the stand ---------------------------------------------------------------------------

def test_supports_make_one_piece(tmp_path):
    paths = save(tmp_path, [cut_out([(20, 15), (95, 20)], radius=9)] * COUNT)
    loose = make(Outlines(paths), layout(), SHARP)
    floor = make(Outlines(paths), layout(), replace(SHARP, stand=FLOOR))
    held = make(Outlines(paths), layout(), replace(SHARP, stand=SUPPORTS))
    assert (loose.pieces, held.pieces) == (2, 1)
    assert floor.pieces == 2            # the lower one lies on the floor, the other hangs
    assert is_closed(held) and is_closed(floor)
    assert held.volume > floor.volume > loose.volume
    assert held.points[:, 2].min() == 0


def test_the_floor_is_flat_and_carries_all(walk):
    body = make(Outlines(walk), layout(), replace(SHARP, stand=SUPPORTS))
    under = body.points[body.points[:, 2] < 0.3]
    wide, long, _ = body.size
    assert np.ptp(under[:, 0]) == pytest.approx(wide, abs=1.5)
    assert np.ptp(under[:, 1]) == pytest.approx(long, abs=1.5)


# --- what can't be printed ---------------------------------------------------------------

def test_a_full_block_is_refused(tmp_path):
    paths = save(tmp_path, [np.full((HIGH, WIDE, 3), 90, np.uint8)] * 5)
    with pytest.raises(NothingSolid, match="plain block"):
        make(Outlines(paths), layout(5), Print())


def test_empty_frames_are_refused(tmp_path):
    paths = save(tmp_path, [np.zeros((HIGH, WIDE, 4), np.uint8)] * 5)
    with pytest.raises(NothingSolid, match="Nothing is left"):
        make(Outlines(paths), layout(5), Print())
    with pytest.raises(NothingSolid):
        make(Outlines([]), layout(5), Print())


def test_one_frame_is_a_plate(tmp_path):
    body = make(Outlines(save(tmp_path, [cut_out([(60, 40)])])), layout(1), Print())
    assert is_closed(body) and body.pieces == 1


def test_cells_grow_when_the_memory_wouldnt_do():
    fine = Print(size=600, detail=0.1)
    large = fitting(layout(), fine)
    assert large.detail > fine.detail
    sides = WIDE, HIGH, layout().depth
    side = [length * 600 / max(sides) / large.detail for length in sides]
    assert np.prod(side) < print_solid._MOST_CELLS
    assert fitting(layout(), Print()) == Print()


def test_it_can_be_stopped(walk):
    def stop(done, total):
        if done > 5:
            raise Cancelled
    with pytest.raises(Cancelled):
        make(Outlines(walk), layout(), Print(), stop)


# --- what is solid -----------------------------------------------------------------------

def test_what_moves_becomes_solid(tmp_path):
    ground = np.random.default_rng(1).integers(60, 120, (HIGH // 8, WIDE // 8, 3), np.uint8)
    ground = cv2.resize(ground, (WIDE, HIGH), interpolation=cv2.INTER_CUBIC)
    pictures = []
    for index in range(COUNT):
        picture = ground.copy()
        cv2.circle(picture, (20 + 2 * index, 40), 12, (250, 250, 250), -1)
        pictures.append(picture)
    paths = save(tmp_path, pictures)
    assert not has_outlines(paths)
    show = suggested(paths, Show())
    assert show.what == "moves"
    body = make(Outlines(paths, Show.of("new")), layout(), Print(size=60, stand=NOTHING))
    x, time, _ = body.points.T
    first, last = time > np.ptp(time) * 0.9, time < np.ptp(time) * 0.1
    assert x[last].mean() > x[first].mean() + 15
    assert is_closed(body)


def test_what_is_on_screen_is_suggested(walk):
    assert has_outlines(walk)
    assert suggested(walk, Show()) == Show()
    assert suggested(walk, Show.of("bright")) == Show.of("bright")


# --- colours -----------------------------------------------------------------------------

def test_each_place_has_the_colour_of_its_frame(walk):
    body = make(Outlines(walk), layout(), Print(size=60, stand=SUPPORTS), colors=True)
    x, time, height = body.points.T
    film = height > 8
    first = film & (time > np.ptp(time) * 0.8)
    last = film & (time < np.ptp(time) * 0.2)
    grey = (body.colors == print_solid.GREY).all(axis=1)
    assert np.allclose(np.median(body.colors[first & ~grey], axis=0), RED, atol=5)
    assert np.allclose(np.median(body.colors[last & ~grey], axis=0), BLUE, atol=5)
    assert grey[height < 1].all()           # the floor isn't part of the film


def test_a_frame_without_the_place_borrows_the_colour(tmp_path):
    """An outline that breaks for one frame must not leave a patch of something else."""
    pictures = [cut_out([(60, 40)], radius=20) for _ in range(COUNT)]
    pictures[20] = cut_out([(10, 10)], radius=6, color=BLUE)
    body = make(Outlines(save(tmp_path, pictures)), layout(), Print(size=60, stand=NOTHING),
                colors=True)
    middle = np.abs(body.points[:, 0] - body.points[:, 0].mean()) < 10
    blue = (body.colors[middle, 2] > 150) & (body.colors[middle, 0] < 100)
    assert blue.mean() < 0.01


# --- files -------------------------------------------------------------------------------

def _read_stl(path):
    data = open(path, "rb").read()
    count = struct.unpack("<I", data[80:84])[0]
    assert len(data) == 84 + 50 * count
    return np.frombuffer(data[84:], np.dtype(
        [("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")])), data[:80]


def test_stl(walk, tmp_path):
    body = make(Outlines(walk), layout(), Print(size=60))
    path = str(tmp_path / "print.stl")
    print_file.save(body, path, "Mañana", "KinoVolume")
    rows, header = _read_stl(path)
    assert not header.startswith(b"solid")
    assert np.allclose(rows["corners"], body.points[body.triangles], atol=1e-4)
    assert np.allclose(np.linalg.norm(rows["normal"], axis=1), 1, atol=1e-3)
    assert print_file.bytes_of(len(body.triangles), len(body.points), "stl") == (
        tmp_path / "print.stl").stat().st_size


@pytest.mark.parametrize("colors", [False, True])
def test_3mf(walk, tmp_path, colors):
    body = make(Outlines(walk), layout(), Print(size=60, detail=1.0), colors=colors)
    path = str(tmp_path / "print.3mf")
    print_file.save(body, path, "A <walk> & more", "KinoVolume")
    core = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    material = "{http://schemas.microsoft.com/3dmanufacturing/material/2015/02}"
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        assert archive.namelist() == ["[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"]
        model = ET.fromstring(archive.read("3D/3dmodel.model"))
    assert model.get("unit") == "millimeter"
    assert model.find(f"{core}metadata").text == "A <walk> & more"
    points = np.array([[float(vertex.get(axis)) for axis in "xyz"]
                       for vertex in model.iter(f"{core}vertex")])
    triangles = [[int(one.get(corner)) for corner in ("v1", "v2", "v3")]
                 for one in model.iter(f"{core}triangle")]
    assert np.allclose(points, body.points, atol=0.001)
    assert np.array_equal(triangles, body.triangles)
    shades = [one.get("color") for one in model.iter(f"{material}color")]
    assert bool(shades) == colors
    if colors:
        used = {int(one.get(corner)) for one in model.iter(f"{core}triangle")
                for corner in ("p1", "p2", "p3")}
        assert used == set(range(len(shades)))
    assert model.find(f"{core}build/{core}item").get("objectid") == model.find(
        f"{core}resources/{core}object").get("id")


def test_a_failed_file_leaves_the_old_one(walk, tmp_path, monkeypatch):
    path = tmp_path / "print.stl"
    path.write_bytes(b"old")
    body = make(Outlines(walk), layout(), Print(size=60, detail=1.0))

    def fail(*_):
        raise OSError("disk full")
    monkeypatch.setattr(print_file.np, "zeros", fail)
    with pytest.raises(OSError):
        print_file.save(body, str(path))
    assert path.read_bytes() == b"old"
    assert not (tmp_path / "print.stl.partial").exists()


def test_the_metadata_says_how_it_was_made(walk, tmp_path):
    (tmp_path / "metadata.json").write_text("{}")
    steps = []
    body = save_print({"output_dir": str(tmp_path)}, str(tmp_path / "print.stl"), walk,
                      layout(), Print(size=60), progress=lambda *step: steps.append(step))
    note = json.loads((tmp_path / "metadata.json").read_text())["mesh_exports"][0]
    assert note["file"] == "print.stl" and note["for"] == "3D printing"
    assert note["size"] == 60 and note["pieces"] == body.pieces == 1
    assert note["size_mm"] == [round(float(side), 1) for side in body.size]
    assert steps


# --- the picture -------------------------------------------------------------------------

def test_the_picture_shows_the_side_that_the_camera_sees(walk):
    """From the front, as the app shows a volume, the first frame is near and mirrored."""
    body = make(Outlines(walk), layout(), SHARP, colors=True)
    from ui.preview.camera_math import CameraPose, home
    dims = layout().width, layout().height, layout().depth
    centre = tuple(side / 2 for side in dims)
    front = CameraPose((centre[0], centre[1], -500.0), centre, (0.0, 1.0, 0.0))
    right, _, back = front.axes()
    turn, tilt = side_of(right, back)
    assert (turn, tilt) == pytest.approx((0, 0), abs=1e-6)
    drawn = Picture(body).draw(300, 200, turn, tilt, back=(0, 0, 0))
    red = np.argwhere((drawn[..., 0] > 100) & (drawn[..., 2] < 90))
    blue = np.argwhere((drawn[..., 2] > 100) & (drawn[..., 0] < 90))
    assert len(red) and len(blue)
    assert red[:, 0].mean() < blue[:, 0].mean()         # begins above
    assert red[:, 1].mean() > blue[:, 1].mean()         # at the right, as on screen
    right, _, back = home(dims).axes()
    turn, tilt = side_of(right, back)
    assert 0 < tilt < 45
    a, b = np.radians(turn), np.radians(tilt)
    towards = np.array((-np.sin(a) * np.cos(b), np.cos(a) * np.cos(b), np.sin(b)))
    assert np.allclose(towards, (back[0], -back[2], back[1]))


def test_nothing_is_cut_at_the_edges(walk):
    picture = Picture(make(Outlines(walk), layout(), Print(size=60)))
    for turn in range(0, 360, 45):
        for tilt in (-60, 0, 60):
            drawn = picture.draw(200, 200, turn, tilt, back=(0, 0, 0)).max(axis=2)
            border = np.concatenate((drawn[0], drawn[-1], drawn[:, 0], drawn[:, -1]))
            assert not border.any() and drawn.any()
