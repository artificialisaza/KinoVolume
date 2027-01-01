"""Exported meshes must load again and contain what was asked for."""

import numpy as np
import pytest
import trimesh
from PIL import Image

from export.mesh_exporter import MeshExporter
from tests.conftest import show_fill

W, H, D = 40, 30, 20


def _faces(tmp_path):
    shapes = {
        "front": (H, W), "back": (H, W), "top": (D, W),
        "bottom": (D, W), "left": (H, D), "right": (H, D),
    }
    faces = {n: np.full((*s, 3), 90, np.uint8) for n, s in shapes.items()}
    for name, img in faces.items():
        Image.fromarray(img).save(tmp_path / f"{name}.png")
    return faces, {"width": W, "height": H, "depth": D}


def _geometries(path):
    return list(trimesh.load(path, force="scene").geometry.values())


@pytest.mark.parametrize("ext, method", [("obj", "export_obj"), ("glb", "export_gltf")])
def test_void_box_has_six_textured_faces(tmp_path, ext, method):
    faces, dims = _faces(tmp_path)
    path = str(tmp_path / f"cuboid.{ext}")
    getattr(MeshExporter(), method)(faces, dims, path)
    geometries = _geometries(path)
    assert sum(len(g.faces) for g in geometries) == 12  # two triangles per face
    size = trimesh.load(path, force="scene").extents
    assert np.allclose(size, np.array([W, H, D]) / max(W, H, D), atol=1e-4)


@pytest.mark.parametrize("ext, method", [
    ("obj", "export_cylinder_obj"), ("glb", "export_cylinder_gltf"),
])
def test_cylinder_loads(tmp_path, ext, method):
    faces = {
        "surface": np.full((D, 128, 3), 90, np.uint8),
        "cap_front": np.full((32, 32, 3), 90, np.uint8),
        "cap_back": np.full((32, 32, 3), 90, np.uint8),
    }
    for name, img in faces.items():
        Image.fromarray(img).save(tmp_path / f"{name}.png")
    path = str(tmp_path / f"cylinder.{ext}")
    getattr(MeshExporter(), method)(
        faces, {"diameter": 32, "radius": 16, "circumference": 128, "depth": D}, path)
    assert sum(len(g.faces) for g in _geometries(path)) > 12


def test_fill_preview_smoke(preview3d, make_frames):
    frames_dir, dims = make_frames(count=10)
    show_fill(preview3d, frames_dir, dims)
    assert len(preview3d._fill.actors()) == 10


def test_numbered_video_reads_back(numbered_video):
    from models.video_source import VideoSource
    from tests.conftest import decode_index
    with VideoSource(numbered_video) as source:
        assert source.frame_count == 120
        assert [decode_index(source.get_frame(i)) for i in (0, 1, 63, 119)] == [0, 1, 63, 119]
