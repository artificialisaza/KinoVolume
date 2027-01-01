import os

import numpy as np
from PIL import Image

from processing.base_processor import BaseProcessor
from utils.language import tr


class SliceProcessor(BaseProcessor):
    """Extracts a thin strip from each frame and concatenates into a 2D image.

    Uses memory-mapped arrays so that even very large videos do not
    overwhelm RAM.  When orthogonal mode is enabled, generates two
    perpendicular slices: one vertical, one horizontal.
    """

    def run(self):
        try:
            s = self._state
            vs = self._video

            initial = s.initial_frame
            last = s.last_frame
            sampling = s.sampling_rate
            total = max(1, (last - initial) // sampling + 1)

            fmt = s.image_format
            ext = "tiff" if fmt == "tiff" else "png"

            if getattr(s, "orthogonal_enabled", False):
                self._run_orthogonal(s, vs, initial, last, sampling, total, fmt, ext)
            else:
                self._run_single(s, vs, initial, last, sampling, total, fmt, ext)

        except Exception as e:
            self.error.emit(str(e))
        finally:
            self.cleanup()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _save_image(arr, path, fmt):
        """Save a numpy array (or memmap) to an image file."""
        img = Image.fromarray(arr)
        if fmt == "tiff":
            img.save(path, compression="tiff_lzw")
        else:
            img.save(path)

    # ------------------------------------------------------------------

    def _run_single(self, s, vs, initial, last, sampling, total, fmt, ext):
        """Standard single-slit scan using a memory-mapped output array."""
        orientation = s.slit_orientation
        pos = s.slit_position
        width = s.slit_width
        reverse_time = getattr(s, "slice_reverse_time", False)
        fh, fw = vs.height, vs.width
        channels = 3

        # Pre-compute output dimensions
        if orientation == "Vertical":
            out_h = fh
            out_w = total * width
        else:
            out_h = total * width
            out_w = fw

        result = self.temporary_array((out_h, out_w, channels))
        count = 0
        for frame_idx, frame in vs.get_frame_range(initial, last, sampling):
            if self.is_cancelled():
                self.cancelled.emit()
                return

            # Reverse-time: write each slit from the opposite end of the output.
            write_idx = (total - 1 - count) if reverse_time else count

            if orientation == "Vertical":
                slit = frame[:, pos : pos + width, :]
                result[:, write_idx * width : (write_idx + 1) * width, :] = slit
            else:
                slit = frame[pos : pos + width, :, :]
                result[write_idx * width : (write_idx + 1) * width, :, :] = slit

            count += 1
            self.progress.emit(count, total)

        if count == 0:
            self.error.emit(tr("No frames were processed."))
            return

        # Trim in case fewer frames were decoded than expected.
        # In reverse-time mode the populated slits live at the END of the
        # output (high indices), so trim from the front instead.
        used = slice((total - count) * width, None) if reverse_time else slice(count * width)
        final = result[:, used] if orientation == "Vertical" else result[used]

        out_path = os.path.join(self._output_dir, f"slice.{ext}")
        self._save_image(final, out_path, fmt)

        self.finished.emit({
            "output_dir": self._output_dir,
            "image_path": out_path,
            "width": final.shape[1],
            "height": final.shape[0],
            "frames_processed": count,
        })

    def _run_orthogonal(self, s, vs, initial, last, sampling, total, fmt, ext):
        """Generate two perpendicular slices plus optional display frames.

        Uses memory-mapped arrays so large frame ranges stay within RAM limits.
        """
        v_pos = s.slit_position      # vertical slit X position
        v_width = s.slit_width
        h_pos = s.ortho_position     # horizontal slit Y position
        h_width = getattr(s, "ortho_width", 1)
        reverse_time = getattr(s, "slice_reverse_time", False)
        fh, fw = vs.height, vs.width
        channels = 3

        # Pre-compute output dimensions
        v_out_h = fh
        v_out_w = total * v_width
        h_out_h = total * h_width
        h_out_w = fw

        v_result = self.temporary_array((v_out_h, v_out_w, channels))
        h_result = self.temporary_array((h_out_h, h_out_w, channels))
        count = 0

        # One whole frame to begin with; more are chosen in the 3D view
        central = (initial + last) // 2
        display_frames_dir = self.make_folder("display_frames")
        saved_display_frames = {}

        def save_central(frame):
            path = os.path.join(display_frames_dir, f"frame_{central:06d}.{ext}")
            self._save_image(frame, path, fmt)
            saved_display_frames[central] = path

        for frame_idx, frame in vs.get_frame_range(initial, last, sampling):
            if self.is_cancelled():
                self.cancelled.emit()
                return

            # Reverse-time: write each slit from the opposite end of the output.
            write = (total - 1 - count) if reverse_time else count
            v_result[:, write * v_width : (write + 1) * v_width, :] = \
                frame[:, v_pos : v_pos + v_width, :]
            h_result[write * h_width : (write + 1) * h_width, :, :] = \
                frame[h_pos : h_pos + h_width, :, :]
            if frame_idx == central:
                save_central(frame)

            count += 1
            self.progress.emit(count, total)

        if count == 0:
            self.error.emit(tr("No frames were processed."))
            return

        # The central frame may lie between two sampled ones
        if central not in saved_display_frames:
            frame = vs.get_frame(central)
            if frame is not None:
                save_central(frame)

        # Trim if fewer frames were decoded than expected
        def used(width):
            return slice((total - count) * width, None) if reverse_time else slice(count * width)
        v_final = v_result[:, used(v_width)]
        h_final = h_result[used(h_width)]

        v_path = os.path.join(self._output_dir, f"slice_vertical.{ext}")
        self._save_image(v_final, v_path, fmt)
        h_path = os.path.join(self._output_dir, f"slice_horizontal.{ext}")
        self._save_image(h_final, h_path, fmt)

        self.finished.emit({
            "output_dir": self._output_dir,
            "orthogonal": True,
            "vertical_path": v_path,
            "horizontal_path": h_path,
            "vertical_dims": {"width": v_final.shape[1], "height": v_final.shape[0]},
            "horizontal_dims": {"width": h_final.shape[1], "height": h_final.shape[0]},
            "slit_position": v_pos,
            "ortho_position": h_pos,
            "slit_width": v_width,
            "ortho_width": h_width,
            "reverse_time": bool(reverse_time),
            "frame_width": vs.width,
            "frame_height": vs.height,
            "initial_frame": initial,
            "last_frame": last,
            "sampling_rate": sampling,
            "frames_processed": count,
            "display_frames": saved_display_frames,
        })
