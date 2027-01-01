"""Measures one region in every frame of a stretch of film, as the work of a job."""

from contextlib import closing

from lab.measure import region_through_time
from models.video_source import VideoSource

_REPORT_EVERY = 8


def measure_region(path, start, end, x, y, width, height, progress=lambda done, total: None):
    """``(frames, rows)`` of :func:`lab.measure.region_through_time`."""
    def pictures(frames):
        for number, entry in enumerate(frames):
            if number % _REPORT_EVERY == 0:
                progress(number, end - start)
            yield entry

    with VideoSource(path) as video, closing(video.get_frame_range(start, end - 1)) as frames:
        return region_through_time(pictures(frames), x, y, width, height)
