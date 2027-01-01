#!/usr/bin/env python3
"""Time, peak memory and output hash of every mode, on a generated 1080p film.

Run it before and after a change that is meant to be faster:

    .venv/bin/python scripts/benchmark.py before.json
    .venv/bin/python scripts/benchmark.py after.json --compare before.json

Every case runs in its own process, so that its peak memory is its own.  The
hashes cover what the files show (pixels, geometry, materials), not how they
are packed: a PNG saved with another compression level has the same hash.
"""

import argparse
import datetime
import hashlib
import json
import os
import platform
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
from PIL import Image

W, H, FRAMES = 1920, 1080, 600
Image.MAX_IMAGE_PIXELS = None

LAST = FRAMES - 1
SCAN = {"current_mode": "Slit-scan", "slitscan_border_left": 100, "slitscan_border_right": 300,
        "slitscan_border_top": 40, "slitscan_border_bottom": 90}
OBLIQUE = {"current_mode": "Slit-scan", "slitscan_mask_type": "Oblique"}
LINES = [[(200, 100), (900, 700), (1500, 300)], [(100, 900), (1800, 950)]]

#: name -> settings that differ from a new project
CASES = {
    "slice_vertical": {"current_mode": "Slice", "slit_position": 900, "slit_width": 3},
    "slice_horizontal": {"current_mode": "Slice", "slit_position": 500,
                         "slit_orientation": "Horizontal", "slice_reverse_time": True},
    "slice_orthogonal": {"current_mode": "Slice", "orthogonal_enabled": True,
                         "slit_position": 700, "ortho_position": 400, "ortho_width": 2},
    "cuboid_void": {"current_mode": "Cuboid", "cuboid_border_left": 200},
    "cuboid_void_tiff": {"current_mode": "Cuboid", "image_format": "tiff"},
    "cuboid_fill": {"current_mode": "Cuboid", "cuboid_fill_mode": "Fill", "sampling_rate": 4},
    "cuboid_fill_chroma": {"current_mode": "Cuboid", "cuboid_fill_mode": "Fill",
                           "sampling_rate": 12, "extraction_mode": "chroma",
                           "chroma_enabled": True, "chroma_color": (120, 120, 120),
                           "chroma_tolerance": 0.2},
    "cylinder": {"current_mode": "Cylinder", "cylinder_center_x": 900,
                 "cylinder_center_y": 500, "cylinder_radius": 300},
    "rings_scaled": {"current_mode": "Rings", "rings_center_x": 960, "rings_center_y": 540},
    "rings_equal_area": {"current_mode": "Rings", "rings_center_x": 960,
                         "rings_center_y": 540, "rings_sampling_mode": "Equal-area"},
    "slittear": {"current_mode": "Slit-tear", "slittear_lines": LINES, "slittear_line_width": 3},
    "scan_planar_vertical": {**SCAN},
    "scan_planar_horizontal": {**SCAN, "slitscan_mask_type": "Horizontal",
                               "slitscan_scan_direction": "T→B"},
    "scan_all_frames": {**SCAN, "slitscan_sampling_mode": "All frames"},
    "scan_fit": {**SCAN, "slitscan_sampling_mode": "Fit to frame size"},
    # Time runs down the picture: each group of rows needs few frames
    "oblique_time_down": {**OBLIQUE, "slitscan_oblique_points": [
        (0, 0, 0), (W - 1, 0, 0), (W - 1, H - 1, LAST), (0, H - 1, LAST)]},
    # Time runs across it: every row needs every frame
    "oblique_time_across": {**OBLIQUE, "slitscan_oblique_points": [
        (0, 0, 0), (W - 1, 0, LAST), (W - 1, H - 1, LAST), (0, H - 1, 0)]},
    # Hardly any time in it
    "oblique_thin": {**OBLIQUE, "slitscan_oblique_points": [
        (0, 0, 300), (W - 1, 0, 310), (W - 1, H - 1, 320), (0, H - 1, 305)]},
}


# --- the film -------------------------------------------------------------------

def make_film(path):
    """A camera drifting over a grainy landscape, with something moving in it."""
    rng = np.random.default_rng(7)
    ground = rng.integers(0, 255, (H // 8 + 60, W // 8 + 90, 3), np.uint8)
    ground = cv2.resize(ground, None, fx=8, fy=8, interpolation=cv2.INTER_CUBIC)
    grain = rng.integers(0, 14, (H + 64, W + 64, 3), np.uint8)
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"avc1"), 25, (W, H))
    if not writer.isOpened():
        raise SystemExit("This OpenCV can't write H.264")
    for i in range(FRAMES):
        x = int(300 + 290 * np.sin(i / 90))
        y = int(200 + 190 * np.cos(i / 70))
        gx, gy = rng.integers(0, 64, 2)
        frame = cv2.add(ground[y:y + H, x:x + W] // 2, grain[gy:gy + H, gx:gx + W])
        cv2.circle(frame, (int(W / 2 + 700 * np.sin(i / 25)), H // 2), 140, (60, 200, 250), -1)
        writer.write(frame)
    writer.release()


# --- hashes of what a file shows --------------------------------------------------

def _digest(*parts):
    sha = hashlib.sha256()
    for part in parts:
        sha.update(part if isinstance(part, (bytes, memoryview)) else repr(part).encode())
    return sha.hexdigest()[:16]


def _picture(source):
    with Image.open(source) as image:
        image.load()
        return _digest(image.mode, image.size, image.tobytes())


def _matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    if "rotation" in node:
        raise ValueError("Rotated nodes aren't written by any exporter")
    matrix = np.diag([*node.get("scale", (1, 1, 1)), 1.0])
    matrix[:3, 3] = node.get("translation", (0, 0, 0))
    return matrix


def _glb(path):
    """Every surface as it stands in space, with its material and picture."""
    import io
    with open(path, "rb") as file:
        file.read(12)
        size, _ = struct.unpack("<I4s", file.read(8))
        doc = json.loads(file.read(size))
        size, _ = struct.unpack("<I4s", file.read(8))
        body = file.read(size)

    def view(index):
        entry = doc["bufferViews"][index]
        start = entry.get("byteOffset", 0)
        return body[start:start + entry["byteLength"]]

    def numbers(index):
        accessor = doc["accessors"][index]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[accessor["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[accessor["type"]]
        data = view(accessor["bufferView"])[accessor.get("byteOffset", 0):]
        return np.frombuffer(data, kind, accessor["count"] * width).reshape(-1, width)

    surfaces = []

    def visit(index, parent):
        node = doc["nodes"][index]
        matrix = parent @ _matrix(node)
        for primitive in doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            corners = numbers(primitive["attributes"]["POSITION"]) @ matrix[:3, :3].T
            corners = np.round(corners + matrix[:3, 3], 5) + 0.0
            places = np.round(numbers(primitive["attributes"]["TEXCOORD_0"]), 5) + 0.0
            order = numbers(primitive["indices"]).astype("<u4")
            material = doc["materials"][primitive["material"]]
            look = material["pbrMetallicRoughness"]
            image = doc["images"][doc["textures"][look["baseColorTexture"]["index"]]["source"]]
            surfaces.append(_digest(
                corners.astype("<f4").tobytes(), places.astype("<f4").tobytes(), order.tobytes(),
                material.get("doubleSided", False), material.get("alphaMode", "OPAQUE"),
                look.get("metallicFactor", 1.0), look.get("roughnessFactor", 1.0),
                [round(float(c), 5) for c in look.get("baseColorFactor", (1, 1, 1, 1))],
                _picture(io.BytesIO(view(image["bufferView"])))))
        for child in node.get("children", ()):
            visit(child, matrix)

    for root in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        visit(root, np.eye(4))
    return _digest(*sorted(surfaces))


def content_hash(path):
    lower = path.lower()
    if lower.endswith((".png", ".tif", ".tiff")):
        return _picture(path)
    if lower.endswith(".glb"):
        return _glb(path)
    with open(path, "rb") as file:
        data = file.read()
    return _digest(data)


def _files(folder):
    found = {}
    for root, _dirs, names in os.walk(folder):
        for name in names:
            path = os.path.join(root, name)
            found[os.path.relpath(path, folder)] = path
    return dict(sorted(found.items()))


# --- one case, in its own process ---------------------------------------------------

def _peak_mb():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1e6 if platform.system() == "Darwin" else 1e3))


def run_case(name, film, folder):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication([])  # noqa: F841  (kept alive)

    from reportlab import rl_config
    from export import unfold_exporter
    # The same date in every PDF, so that equal pages are equal files
    rl_config.invariant = 1
    unfold_exporter.datetime = type("Fixed", (), {
        "now": staticmethod(lambda: datetime.datetime(2026, 1, 1))})

    from export.export_result import export_result
    from models.project_state import ProjectState
    from models.result import tag_result
    from models.video_source import VideoSource
    from processing import processor_for

    state = ProjectState()
    state.video_source = VideoSource(film)
    state.initial_frame, state.last_frame = 0, LAST
    for key, value in CASES[name].items():
        setattr(state, key, value)

    results, errors = [], []
    processor = processor_for(state)(state, folder)
    processor.finished.connect(results.append, Qt.DirectConnection)
    processor.error.connect(errors.append, Qt.DirectConnection)
    base = _peak_mb()
    start = time.perf_counter()
    processor.run()
    report = {"seconds": round(time.perf_counter() - start, 2), "base_mb": base,
              "peak_mb": _peak_mb()}
    if errors:
        raise SystemExit(f"{name}: {errors[0]}")
    result = tag_result(results[0], state.current_mode)
    result["output_dir"] = folder

    for extension in ("glb", "obj", "pdf"):
        start = time.perf_counter()
        if export_result(result, extension):
            report[f"{extension}_seconds"] = round(time.perf_counter() - start, 2)
    report["export_peak_mb"] = _peak_mb()

    files = _files(folder)
    report["bytes"] = sum(os.path.getsize(path) for path in files.values())
    report["files"] = len(files)
    hashes = {file: content_hash(path) for file, path in files.items()}
    frames = {f: h for f, h in hashes.items() if f.startswith("frames" + os.sep)}
    if frames:  # hundreds of them: one hash for all
        hashes = {f: h for f, h in hashes.items() if f not in frames}
        hashes["frames"] = _digest(*frames.items())
    report["hashes"] = hashes
    return report


# --- all cases ----------------------------------------------------------------------

def compare(before, after):
    """Print a table; return the names of cases whose output differs."""
    changed = []
    print(f"\n{'case':24}{'seconds':>18}{'peak MB':>16}{'export s':>18}  output")
    for name, new in after.items():
        old = before.get(name)
        if old is None:
            continue
        same = old["hashes"] == new["hashes"]
        if not same:
            changed.append(name)

        def export(entry):
            return sum(value for key, value in entry.items()
                       if key in ("glb_seconds", "obj_seconds", "pdf_seconds"))
        differing = [f for f in set(old["hashes"]) | set(new["hashes"])
                     if old["hashes"].get(f) != new["hashes"].get(f)]
        print(f"{name:24}{old['seconds']:>8.1f} -> {new['seconds']:<6.1f}"
              f"{old['peak_mb']:>7} -> {new['peak_mb']:<5}"
              f"{export(old):>8.1f} -> {export(new):<6.1f}  "
              f"{'same' if same else 'CHANGED: ' + ', '.join(sorted(differing)[:4])}")
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", help="JSON file for the results")
    parser.add_argument("--compare", help="earlier results; exit code 1 if an output changed")
    parser.add_argument("--only", nargs="*", help="names of cases to run")
    parser.add_argument("--film", default=os.path.join(
        tempfile.gettempdir(), "kinovolume_benchmark.mp4"), help="film to use or create")
    parser.add_argument("--case", help=argparse.SUPPRESS)
    options = parser.parse_args()

    if options.case:
        folder = tempfile.mkdtemp(prefix="kinovolume_benchmark_")
        try:
            report = run_case(options.case, options.film, folder)
        finally:
            shutil.rmtree(folder)
        with open(options.output, "w") as file:
            json.dump(report, file)
        return 0

    if not os.path.exists(options.film):
        print("Making the film...", flush=True)
        make_film(options.film + ".part.mp4")
        os.replace(options.film + ".part.mp4", options.film)
    reports = {}
    for name in options.only or CASES:
        part = f"{options.output}.part"
        subprocess.run([sys.executable, "-B", os.path.abspath(__file__), part,
                        "--case", name, "--film", options.film], check=True)
        with open(part) as file:
            reports[name] = json.load(file)
        os.remove(part)
        print(f"{name:24}{reports[name]['seconds']:>8.1f} s "
              f"{reports[name]['peak_mb']:>6} MB", flush=True)
        with open(options.output, "w") as file:
            json.dump(reports, file, indent=2)
    if options.compare:
        with open(options.compare) as file:
            return 1 if compare(json.load(file), reports) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
