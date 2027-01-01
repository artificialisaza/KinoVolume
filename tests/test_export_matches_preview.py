"""Exported files must look like the preview, seen from the same place."""

import numpy as np
import pytest
import pyvista as pv
import trimesh
from PIL import Image

from export.mesh_exporter import MeshExporter
from models.time_map import TimeMap

W, H, D = 160, 90, 64
CYLINDER = {"radius": 45, "diameter": 90, "depth": D, "circumference": 280}
LINE = [(x, int(45 + 30 * np.sin(x / 20))) for x in range(10, 150)]


def picture(height, width):
    """No symmetry: red grows to the right, green downwards, one marked corner."""
    y, x = np.mgrid[0:height, 0:width]
    image = np.stack([x * 255 // (width - 1), y * 255 // (height - 1),
                      ((x // 9 + y // 7) % 2) * 255], -1).astype(np.uint8)
    image[:height // 4, :width // 4] = (255, 255, 0)
    return image


FACES = {"front": picture(H, W), "back": picture(H, W)[::-1],
         "left": picture(H, D), "right": picture(H, D)[::-1],
         "top": picture(D, W), "bottom": picture(D, W)[::-1]}
TUBE = {"surface": picture(D, 280), "cap_front": picture(90, 90),
        "cap_back": picture(90, 90)[::-1]}
FRAMES = {0: picture(H, W), 60: picture(H, W)}
BOX = {"width": W, "height": H, "depth": D}


def _call(kind, preview, exporter, path):
    """Draw *kind* in the preview and export the same thing."""
    end = "obj" if path.endswith("obj") else "gltf"
    if kind == "cuboid":
        preview.display_cuboid(FACES, BOX)
        getattr(exporter, f"export_{end}")(FACES, BOX, path)
    elif kind == "cylinder":
        preview.display_cylinder(TUBE, CYLINDER)
        getattr(exporter, f"export_cylinder_{end}")(TUBE, CYLINDER, path)
    elif kind == "slittear":
        args = (picture(len(LINE), D), [LINE], [len(LINE)], D, W, H)
        preview.display_slittear(*args)
        getattr(exporter, f"export_slittear_{end}")(*args, path)
    elif kind == "orthogonal":
        args = (picture(H, D), picture(D, W), 50, 30, W, H, D)
        time_map = TimeMap(start=0, skip=2, layers=D)
        preview.display_orthogonal(*args, time_map=time_map)
        preview.set_display_frames(FRAMES)
        for frame, image in FRAMES.items():
            preview.show_frame(frame, image)
        preview._draw_frames()
        getattr(exporter, f"export_orthogonal_{end}")(
            *args, path, display_frames=FRAMES, time_map=time_map)
    else:
        vertical = kind == "planar vertical"
        args = ((picture(H, D), "L→R", "Vertical") if vertical
                else (picture(D, W), "B→T", "Horizontal")) + (W, H, D)
        preview.display_slitscan_planar(*args)
        getattr(exporter, f"export_slitscan_planar_{end}")(*args, path)


def _render_file(preview, path):
    """Show an exported file in place of the preview's own scene."""
    for name in list(preview.plotter.actors):
        preview.plotter.remove_actor(name)
    for mesh in trimesh.load(path, force="scene").dump():
        faces = np.hstack([np.full((len(mesh.faces), 1), 3), mesh.faces])
        surface = pv.PolyData(mesh.vertices * max(preview._dims), faces)
        surface.active_texture_coordinates = np.asarray(mesh.visual.uv, np.float32)
        material = mesh.visual.material
        image = getattr(material, "baseColorTexture", None) or material.image
        preview.plotter.add_mesh(
            surface, texture=pv.numpy_to_texture(np.array(image.convert("RGB"))),
            lighting=False)
    return preview.plotter.screenshot(return_img=True).astype(int)


@pytest.mark.parametrize("extension", ["glb", "obj"])
@pytest.mark.parametrize("kind", [
    "cuboid", "cylinder", "slittear", "orthogonal", "planar vertical",
    "planar horizontal"])
def test_export_looks_like_the_preview(preview3d, tmp_path, kind, extension):
    for name, image in {**FACES, **TUBE}.items():
        Image.fromarray(image).save(tmp_path / f"{name}.png")
    path = str(tmp_path / f"scene.{extension}")
    _call(kind, preview3d, MeshExporter(), path)
    pictures = preview3d._mesh_actors + list(preview3d._frames.actors().values())
    for name, actor in list(preview3d.plotter.actors.items()):
        if actor in pictures:
            actor.prop.lighting = False
            actor.prop.opacity = 1.0
        else:
            preview3d.plotter.remove_actor(name)  # guide lines aren't exported
    shown = preview3d.plotter.screenshot(return_img=True).astype(int)
    exported = _render_file(preview3d, path)
    covered = (np.abs(shown - shown[0, 0]).max(-1) > 8).sum()
    different = (np.abs(shown - exported).max(-1) > 40).sum()
    assert covered > 20000
    assert different / covered < 0.01


@pytest.mark.parametrize("extension", ["glb", "obj"])
def test_box_faces_point_outwards(tmp_path, extension):
    path = str(tmp_path / f"cuboid.{extension}")
    exporter = MeshExporter()
    export = exporter.export_gltf if extension == "glb" else exporter.export_obj
    for name, image in FACES.items():
        Image.fromarray(image).save(tmp_path / f"{name}.png")
    export(FACES, BOX, path)
    scene = trimesh.load(path, force="scene")
    centre = scene.bounds.mean(0)
    for mesh in scene.dump():
        outward = ((mesh.triangles_center - centre) * mesh.face_normals).sum(1)
        assert (outward > 0).all()


def test_box_names_its_tiff_pictures(tmp_path):
    saved = {}
    for name, image in FACES.items():
        saved[name] = str(tmp_path / f"{name}.tiff")
        Image.fromarray(image).save(saved[name])
    MeshExporter().export_obj(FACES, BOX, str(tmp_path / "cuboid.obj"), face_paths=saved)
    lines = (tmp_path / "cuboid.mtl").read_text().splitlines()
    textures = [line.split(" ", 1)[1] for line in lines if line.startswith("map_Kd")]
    assert len(textures) == 6
    assert all((tmp_path / name).exists() for name in textures)
