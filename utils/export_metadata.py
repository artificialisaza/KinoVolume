"""Utilities for persisting export metadata for reproducibility."""

import json
import os
from copy import deepcopy
from datetime import datetime, timezone

from models import recipe
from models.result import tag_result
from utils.find_video import describe_video

METADATA_FILENAME = "metadata.json"
# 2: source_video has path (optional) and size_bytes; display_frames is the list
#    of frames shown in an orthogonal volume; Slice notes reverse_time.
SCHEMA_VERSION = 2


def _json_default(value):
    """Serialize common non-JSON-native values."""
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _to_relpath(path, output_dir):
    if not isinstance(path, str) or not path:
        return path
    try:
        return os.path.relpath(path, output_dir)
    except Exception:
        return path


def _to_abspath(path, folder_path):
    if not isinstance(path, str) or not path:
        return path
    if os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(folder_path, path))


def _relativize_result_paths(result, output_dir):
    """Convert known absolute paths in processor result dict to relative paths."""
    data = deepcopy(result)
    # Written once, at the top level, where the user's choice applies
    data.pop("source_video", None)
    data.pop("shown_frames", None)

    if "output_dir" in data:
        data["output_dir"] = "."

    for key in ("image_path", "vertical_path", "horizontal_path", "frames_dir", "mesh_path"):
        if key in data:
            data[key] = _to_relpath(data[key], output_dir)

    face_paths = data.get("face_paths")
    if isinstance(face_paths, dict):
        data["face_paths"] = {
            name: _to_relpath(path, output_dir) for name, path in face_paths.items()
        }

    display_frames = data.get("display_frames")
    if isinstance(display_frames, dict):
        data["display_frames"] = {
            str(frame_idx): _to_relpath(path, output_dir)
            for frame_idx, path in display_frames.items()
        }

    return data


def _build_state_snapshot(state):
    """Capture relevant generation settings from project state."""
    snapshot = {
        "mode": state.current_mode,
        "image_format": state.image_format,
        "mesh_format": state.mesh_format,
        "sampling": {
            "start": int(state.initial_frame),
            "end": int(state.last_frame),
            "skip": int(state.sampling_rate),
        },
    }

    mode = state.current_mode
    if mode == "Slice":
        snapshot["mode_settings"] = {
            "slit_position": int(state.slit_position),
            "slit_width": int(state.slit_width),
            "slit_orientation": state.slit_orientation,
            "orthogonal_enabled": bool(state.orthogonal_enabled),
            "ortho_position": int(state.ortho_position),
            "ortho_width": int(state.ortho_width),
            "reverse_time": bool(state.slice_reverse_time),
        }
    elif mode == "Cuboid":
        snapshot["mode_settings"] = {
            "border_left": int(state.cuboid_border_left),
            "border_right": int(state.cuboid_border_right),
            "border_top": int(state.cuboid_border_top),
            "border_bottom": int(state.cuboid_border_bottom),
            "fill_mode": state.cuboid_fill_mode,
            "preview_enabled": bool(state.cuboid_preview_enabled),
            "extraction_mode": state.extraction_mode,
            "fill_count": int(state.fill_count),
            "fill_spacing": float(state.fill_spacing),
            "fill_lock_length": bool(state.fill_lock_length),
        }
    elif mode == "Cylinder":
        snapshot["mode_settings"] = {
            "center_x": int(state.cylinder_center_x),
            "center_y": int(state.cylinder_center_y),
            "radius": int(state.cylinder_radius),
            "fill_mode": state.cylinder_fill_mode,
            "preview_enabled": bool(state.cylinder_preview_enabled),
            "preview_quality": state.cylinder_preview_quality,
        }
    elif mode == "Rings":
        snapshot["mode_settings"] = {
            "center_x": int(state.rings_center_x),
            "center_y": int(state.rings_center_y),
            "sampling_mode": state.rings_sampling_mode,
            "max_output": int(state.rings_max_output),
            "reverse_time": bool(state.rings_reverse_time),
        }
    elif mode == "Slit-tear":
        snapshot["mode_settings"] = {
            "line_width": int(state.slittear_line_width),
            "lines": state.slittear_lines,
        }
    elif mode == "Slit-scan":
        snapshot["mode_settings"] = {
            "mask_type": state.slitscan_mask_type,
            "slit_width": int(state.slitscan_slit_width),
            "border_left": int(state.slitscan_border_left),
            "border_right": int(state.slitscan_border_right),
            "border_top": int(state.slitscan_border_top),
            "border_bottom": int(state.slitscan_border_bottom),
            "sampling_mode": state.slitscan_sampling_mode,
            "scan_direction": state.slitscan_scan_direction,
            "reverse_time": bool(state.slitscan_reverse_time),
            "plane_position": int(state.slitscan_plane_position),
            "oblique_points": state.slitscan_oblique_points,
            "oblique_output_w": int(state.slitscan_oblique_output_w),
            "oblique_output_h": int(state.slitscan_oblique_output_h),
        }

    return snapshot


def build_export_metadata(state, result):
    """Build the metadata payload for a generated output folder."""
    output_dir = result.get("output_dir", "")
    payload = {
        "source_video": describe_video(state.video_source, state.include_video_path),
    }
    if result.get("orthogonal"):
        payload["display_frames"] = sorted(result.get("display_frames") or {})

    return {
        **payload,
        "schema_version": SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "mode": state.current_mode,
        "sampling": {
            "start": int(state.initial_frame),
            "end": int(state.last_frame),
            "skip": int(state.sampling_rate),
        },
        "state_snapshot": _build_state_snapshot(state),
        "recipe": recipe.take(state),
        "preview_result": _relativize_result_paths(result, output_dir),
    }


def save_export_metadata(output_dir, state, result):
    """Write metadata.json into output_dir and return the file path."""
    if not output_dir:
        raise ValueError("output_dir is required")

    payload = build_export_metadata(state, result)
    path = os.path.join(output_dir, METADATA_FILENAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True, default=_json_default)
    return path


def record_mesh_export(output_dir, record):
    """Add one exported 3D file to an existing metadata.json."""
    payload = load_export_metadata(output_dir)
    exports = [entry for entry in payload.get("mesh_exports", [])
               if entry.get("file") != record["file"]]
    payload["mesh_exports"] = exports + [
        {**record, "exported_at": datetime.now(timezone.utc).isoformat()}]
    _replace_metadata(output_dir, payload)


def record_display_frames(output_dir, shown, files):
    """Note which frames an orthogonal volume shows and where they are saved."""
    payload = load_export_metadata(output_dir)
    payload["display_frames"] = sorted(shown)
    result = payload.setdefault("preview_result", {})
    result.setdefault("display_frames", {}).update(
        {str(frame): _to_relpath(path, output_dir) for frame, path in files.items()})
    payload["schema_version"] = max(SCHEMA_VERSION, payload.get("schema_version", 1))
    _replace_metadata(output_dir, payload)


def record_video_path(output_dir, path):
    """Note where the user found the film."""
    payload = load_export_metadata(output_dir)
    payload.setdefault("source_video", {})["path"] = os.path.abspath(path)
    payload["schema_version"] = max(SCHEMA_VERSION, payload.get("schema_version", 1))
    _replace_metadata(output_dir, payload)


def _replace_metadata(output_dir, payload):
    """Write the whole file or leave the old one as it was."""
    path = os.path.join(output_dir, METADATA_FILENAME)
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True, default=_json_default)
    os.replace(partial, path)


def load_export_metadata(folder_path):
    """Load metadata.json from a preview/export folder."""
    path = os.path.join(folder_path, METADATA_FILENAME)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_preview_result_paths(preview_result, folder_path):
    """Resolve relative artifact paths in preview_result to absolute paths."""
    data = deepcopy(preview_result)
    data["output_dir"] = folder_path

    for key in ("image_path", "vertical_path", "horizontal_path", "frames_dir", "mesh_path"):
        if key in data:
            data[key] = _to_abspath(data[key], folder_path)

    face_paths = data.get("face_paths")
    if isinstance(face_paths, dict):
        data["face_paths"] = {
            name: _to_abspath(path, folder_path) for name, path in face_paths.items()
        }

    display_frames = data.get("display_frames")
    if isinstance(display_frames, dict):
        resolved_frames = {}
        for frame_idx, path in display_frames.items():
            try:
                key = int(frame_idx)
            except Exception:
                key = frame_idx
            resolved_frames[key] = _to_abspath(path, folder_path)
        data["display_frames"] = resolved_frames

    return data


def load_result(folder_path):
    """Rebuild the result in a folder; returns ``(result, settings of its mode)``."""
    meta = load_export_metadata(folder_path)
    result = tag_result(resolve_preview_result_paths(
        meta.get("preview_result", {}), folder_path), meta.get("mode", ""))
    result["source_video"] = meta.get("source_video", {})
    if "display_frames" in meta:
        result["shown_frames"] = meta["display_frames"]
    source = os.path.splitext(meta.get("source_video", {}).get("filename", ""))[0]
    if source:
        result.setdefault("video_name", source)
    sampling = meta.get("sampling", {})
    if result.get("fill_mode") and "start" in sampling:
        result.setdefault("source_start", int(sampling["start"]))
        result.setdefault("source_step", int(sampling.get("skip", 1)))
    if "start" in sampling and "end" in sampling:
        result.setdefault("frame_range", f"{sampling['start']}-{sampling['end']}")
    settings = meta.get("state_snapshot", {}).get("mode_settings", {})
    result.setdefault("sampling", {**sampling, "reversed": bool(settings.get("reverse_time"))})
    restore_crop(result, sampling, settings)
    return result, settings


def restore_crop(result, sampling, settings):
    """Complete a Void cuboid or cylinder saved before results had their crop."""
    if "crop" in result or "start" not in sampling:
        return
    size = result.get("dimensions") or {}
    faces = result.get("face_paths") or {}
    if "front" in faces and "border_left" in settings:
        corner = settings["border_left"], settings["border_top"]
    elif "surface" in faces and "center_x" in settings:
        corner = (settings["center_x"] - settings["radius"],
                  settings["center_y"] - settings["radius"])
    else:
        return
    result["crop"] = {"x": int(corner[0]), "y": int(corner[1]),
                      "width": int(size["width"]), "height": int(size["height"])}
    result.setdefault("initial_frame", int(sampling["start"]))
    result.setdefault("sampling_rate", int(sampling.get("skip", 1)))
