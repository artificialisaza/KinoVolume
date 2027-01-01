"""A cut must stand where it was cut: its columns must meet those of the frame.

Every picture column is a different grey, and in a cube seen from the first
frame, column c of a frame stands at x = W - c.
"""

import numpy as np
import pytest
import trimesh

from export.mesh_exporter import MeshExporter

W, H, D = 160, 90, 64


def _corners(actor):
    """``(x, u)`` of every corner of a drawn face."""
    mesh = actor.GetMapper().GetInput()
    points = np.asarray(actor.mapper.dataset.points)
    return points, np.asarray(actor.mapper.dataset.active_texture_coordinates), mesh


@pytest.mark.parametrize("direction", ["T→B", "B→T"])
def test_a_horizontal_planar_cut_meets_its_columns(preview3d, tmp_path, direction):
    left, right = 40, 10
    columns = np.arange(left, W - right, dtype=np.uint8)
    picture = np.repeat(np.tile(columns, (D, 1))[..., None], 3, -1)
    args = (picture, direction, "Horizontal", W, H, D)
    borders = {"mask_left": left, "mask_right": right}

    def check(points, u, image, scale=1.0):
        for x, across in zip(points[:, 0] * scale, u):
            column = np.interp(across, [0, 1], image[0, [0, -1], 0].astype(float))
            assert x == pytest.approx(W - column, abs=1.5)

    preview3d.display_slitscan_planar(*args, **borders)
    for actor in preview3d._mesh_actors:
        dataset = actor.mapper.dataset
        shown = actor.texture.to_array() if hasattr(actor.texture, "to_array") else None
        check(np.asarray(dataset.points), dataset.active_texture_coordinates[:, 0], shown)

    for name in ("glb", "obj"):
        path = str(tmp_path / f"cut.{name}")
        end = "gltf" if name == "glb" else "obj"
        getattr(MeshExporter(), f"export_slitscan_planar_{end}")(*args, path, **borders)
        for mesh in trimesh.load(path, force="scene").dump():
            check(mesh.vertices, mesh.visual.uv[:, 0], picture, scale=max(W, H, D))
