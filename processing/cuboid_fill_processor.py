"""Cuboid Fill processor: captures ALL pixels within the mask per frame.

Each sampled frame's masked area is saved as a numbered image to disk.
Unlike void mode, face textures (TBLRFK) are NOT generated — only the
per-frame images are needed for the filled cuboid 3D visualisation.
Supports three extraction modes for foreground isolation:
  - Chroma Key: color-based transparency
  - Edge Detect: Canny edge detection + contour filling
  - AI Segment: U²-Net neural network segmentation
"""

import io
import os

import numpy as np
from PIL import Image

from processing.base_processor import BaseProcessor
from processing.chroma_processor import apply_chroma_key
from processing.object_detector import extract_mask, apply_extraction_mask
from processing.picture_writer import PNG_LEVEL, PictureWriter
from utils.language import tr


def extraction_of(state):
    """The way the background is removed: ``none``, ``chroma``, ``edge_detect`` or ``ai_segment``."""
    mode = getattr(state, "extraction_mode", "none")
    if mode == "none" and getattr(state, "chroma_enabled", False):
        return "chroma"  # settings from before there were several ways
    return mode


def crop(state, frame):
    """The part of *frame* inside the borders."""
    height, width = frame.shape[:2]
    return frame[state.cuboid_border_top:height - state.cuboid_border_bottom,
                 state.cuboid_border_left:width - state.cuboid_border_right]


def picture_of(state, frame):
    """What is saved for *frame*: cropped, and without its background if asked."""
    picture = crop(state, frame)
    mode = extraction_of(state)
    if mode == "chroma":
        return apply_chroma_key(
            picture, getattr(state, "chroma_color", (0, 0, 0)),
            getattr(state, "chroma_tolerance", 0.1), getattr(state, "chroma_fade", 0.05))
    if mode in ("edge_detect", "ai_segment"):
        mask = extract_mask(
            picture, mode=mode,
            prompt_point=getattr(state, "extraction_prompt_point", None),
            invert=getattr(state, "extraction_invert", False),
            canny_low=getattr(state, "edge_canny_low", 50),
            canny_high=getattr(state, "edge_canny_high", 150),
            dilate_iter=getattr(state, "edge_dilate", 2),
            min_area=getattr(state, "edge_min_area", 500),
            ai_model=getattr(state, "ai_model", "u2netp"),
            ai_confidence=getattr(state, "ai_confidence", 0.5))
        return apply_extraction_mask(picture, mask, invert=False)
    return picture


def estimate_disk_bytes(state, read_frame, samples=10):
    """Size of all pictures, from *samples* frames spread over the range.

    read_frame: returns the frame of an index, or None.
    The AI model is too slow for a quick estimate; its transparency adds about
    a sixth to a picture, so a quarter is allowed for it.
    """
    frames = range(state.initial_frame, state.last_frame + 1, state.sampling_rate)
    if not len(frames):
        return 0
    chosen = np.unique(np.linspace(0, len(frames) - 1, samples).astype(int))
    tiff = state.image_format == "tiff" and extraction_of(state) == "none"
    options = ({"format": "TIFF", "compression": "tiff_lzw"} if tiff
               else {"format": "PNG", "compress_level": PNG_LEVEL})
    is_ai = extraction_of(state) == "ai_segment"
    sizes = []
    for index in chosen:
        frame = read_frame(frames[int(index)])
        if frame is not None:
            buffer = io.BytesIO()
            picture = crop(state, frame) if is_ai else picture_of(state, frame)
            Image.fromarray(picture).save(buffer, **options)
            sizes.append(buffer.tell() * (1.25 if is_ai else 1))
    return int(np.mean(sizes) * len(frames)) if sizes else 0


class CuboidFillProcessor(BaseProcessor):
    """Saves full masked frames as individual images for filled cuboid."""

    def run(self):
        try:
            s = self._state
            vs = self._video
            mask_w = vs.width - s.cuboid_border_left - s.cuboid_border_right
            mask_h = vs.height - s.cuboid_border_top - s.cuboid_border_bottom

            if mask_w < 2 or mask_h < 2:
                self.error.emit(tr("Mask area is too small (need at least 2×2 px)."))
                return

            initial = s.initial_frame
            last = s.last_frame
            sampling = s.sampling_rate
            total = max(1, (last - initial) // sampling + 1)

            frames_dir = self.make_folder("frames")
            extraction_mode = extraction_of(s)
            # Only PNG can hold the transparent background
            ext = "tiff" if s.image_format == "tiff" and extraction_mode == "none" else "png"

            count = 0
            with PictureWriter() as writer:
                for _, frame in vs.get_frame_range(initial, last, sampling):
                    if self.is_cancelled():
                        break
                    writer.save(picture_of(s, frame),
                                os.path.join(frames_dir, f"frame_{count:06d}.{ext}"))
                    count += 1
                    self.progress.emit(count, total)
            if self.is_cancelled():
                self.cancelled.emit()
                return

            if count == 0:
                self.error.emit(tr("No frames were processed."))
                return

            self.finished.emit({
                "output_dir": self._output_dir,
                "frames_dir": frames_dir,
                "dimensions": {
                    "width": mask_w,
                    "height": mask_h,
                    "depth": count,
                },
                "frames_processed": count,
                # Layer i is film frame source_start + i * source_step.
                "source_start": initial,
                "source_step": sampling,
                "extraction_mode": extraction_mode,
                "fill_mode": True,
            })

        except Exception as e:
            self.error.emit(str(e))
        finally:
            self.cleanup()
