"""Calculates the Lab's features of a film.

``analyse`` is the work of a job: put it in an :class:`~processing.export_job.ExportQueue`
of its own, so that a long film doesn't hold up exports.
"""

import itertools
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from lab.features import LOOK_BACK, AnalysisSettings, features_of, prepare, shrink
from models.video_source import VideoSource
from processing.picture_writer import THREADS

_BATCH = 32                     # frames between two reports of progress
_FULL_SIZE = 2 * THREADS        # pictures of a 4K film would soon fill the memory
_SAVE_EVERY = 30.0              # seconds


def analyse(path, source, cache, settings=AnalysisSettings(), start=0, end=None,
            progress=lambda done, total: None, batch=_BATCH):
    """The :class:`~lab.features.Features` of a film, or of a part of it.

    Only frames that weren't looked at before are read.  What is done is kept, also
    when *progress* ends the work with an exception.
    """
    features = cache.load(source, settings)
    missing = features.missing(start, end)
    total = sum(last - first for first, last in missing)
    if not total:
        return features
    done, saved = 0, time.monotonic()
    pool = ThreadPoolExecutor(THREADS, thread_name_prefix="analysis")
    try:
        with VideoSource(path) as video:
            for first, last in missing:
                for results in _results(video, first, last, source.fps, settings, pool, batch):
                    for index, values in results:
                        features.put(index, values)
                    done += len(results)
                    progress(done, total)
                    if time.monotonic() - saved > _SAVE_EVERY:
                        cache.save(source, features)
                        saved = time.monotonic()
                # Files often announce a few frames more than can be read
                features.done[first:last] = True
        return features
    finally:
        pool.shutdown(cancel_futures=True)
        cache.save(source, features)


def _results(video, first, last, fps, settings, pool, batch):
    """Lists of ``(index, values)`` for the frames of one stretch."""
    before = deque(maxlen=LOOK_BACK)
    # A reader that isn't closed keeps the film locked
    with closing(video.get_frame_range(max(0, first - LOOK_BACK), last - 1)) as frames:
        while small := _small_pictures(itertools.islice(frames, batch), settings.width, pool):
            waiting = []
            for index, picture in small:
                if index >= first:
                    waiting.append((index, pool.submit(
                        features_of, list(before), picture, fps, settings.motion)))
                before.append(picture)
            yield [(index, values.result()) for index, values in waiting]


def _small_pictures(frames, width, pool):
    """``[(index, prepared picture)]`` of some frames, made small by several threads."""
    waiting = []
    for number, (index, picture) in enumerate(frames):
        if number >= _FULL_SIZE:
            waiting[number - _FULL_SIZE][1].result()
        waiting.append((index, pool.submit(_make_small, picture, width)))
    return [(index, small.result()) for index, small in waiting]


def _make_small(picture, width):
    return prepare(shrink(picture, width))
