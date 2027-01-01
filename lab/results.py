"""What a generated result says about the part of the film that it holds."""

from models.result import result_mode


def volume_values(result):
    """The values for a :class:`~lab.model.VolumeRef`, or None if it doesn't say enough."""
    if not result:
        return None
    sampling = result.get("sampling") or {}
    start = result.get("initial_frame", result.get("source_start", sampling.get("start")))
    skip = max(1, int(result.get("sampling_rate", result.get("source_step",
                                                             sampling.get("skip", 1)))))
    if start is None:
        return None
    layers = result.get("frames_processed")
    if layers:
        end = int(start) + (int(layers) - 1) * skip + 1
    elif "end" in sampling:             # it includes the last frame
        end = int(sampling["end"]) + 1
    else:
        return None
    crop = result.get("crop") or {}
    return {"mode": result_mode(result) or "", "start": int(start), "end": end, "skip": skip,
            "reversed": bool(result.get("reverse_time", sampling.get("reversed", False))),
            "crop": tuple(int(crop.get(name, 0)) for name in ("x", "y", "width", "height")),
            "result_folder": result.get("output_dir") or ""}
