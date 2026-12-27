"""The scene description shared by the Fill preview and the Fill export."""

import os

import numpy as np
import pytest
from PIL import Image

from export.fill_scene import (
    build_layout, count_from_step, layout_from_settings, list_frames, select_frames,
)


@pytest.mark.parametrize("total", [1, 2, 3, 77, 300])
def test_selection_is_even_and_keeps_both_ends(total):
    for count in {1, 2, 3, 7, total // 2 or 1, total, total + 5}:
        chosen = select_frames(total, count)
        assert len(chosen) == min(count, total)
        assert len(set(chosen)) == len(chosen)
        assert list(chosen) == sorted(chosen)
        assert chosen[0] == 0
        if len(chosen) > 1:
            assert chosen[-1] == total - 1
            gaps = np.diff(chosen)
            assert gaps.max() - gaps.min() <= 1


def test_no_frames():
    assert select_frames(0, 5) == ()


@pytest.mark.parametrize("total, step, planes", [
    (77, 10, 8), (77, 1, 77), (100, 10, 10), (1, 10, 1),
    (15, 10, 15),  # a step too large for a short clip falls back, as before
])
def test_every_n_frames(total, step, planes):
    assert count_from_step(total, step) == planes


def test_depth_follows_time_and_spacing():
    layout = build_layout(1920, 1080, 77, 8, depth_factor=3.0, picture_flipped=True)
    assert layout.depth == pytest.approx(0.4 * 1920 * 3)
    assert layout.z[0] == 0 and layout.z[-1] == pytest.approx(layout.depth)
    for index, z in zip(layout.frame_indices, layout.z):
        assert z == pytest.approx(layout.depth * index / 76)
    assert layout.picture_flipped


def test_menu_settings():
    size = {"width": 100, "height": 50}
    assert len(layout_from_settings(size, 60, "All frames", 10, "1×").frame_indices) == 60
    layout = layout_from_settings(size, 60, "Every N frames", 10, "0.5×")
    assert len(layout.frame_indices) == 6 and layout.depth == pytest.approx(20)


def test_leftovers_of_other_runs_are_ignored(tmp_path):
    for i in range(6):
        path = tmp_path / f"frame_{i:06d}.png"
        Image.fromarray(np.zeros((2, 2, 3), np.uint8)).save(path)
        os.utime(path, (1, 1))
    for i in range(4):
        Image.fromarray(np.zeros((2, 2, 3), np.uint8)).save(tmp_path / f"frame_{i:06d}.tiff")
    (tmp_path / "notes.png").write_text("not a frame")
    found = list_frames(str(tmp_path), expected=3)
    assert [os.path.basename(p) for p in found] == [f"frame_{i:06d}.tiff" for i in range(3)]
    assert list_frames(str(tmp_path / "missing")) == []
