"""Looks for faces, people, animals and vehicles in a film, on this computer.

``find_people`` and ``find_things`` are the work of a job.  They give a row for each picture
they looked at, two per second; ``lab.on_screen`` makes sections of them, so another
sensitivity needs no second look.
"""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import cv2
import numpy as np

from lab import on_screen
from models.video_source import VideoSource
from processing import models
from processing.speech_finder import ScoreCache

_FACES_AT = 640                 # longer side of the picture in which faces are looked for
_FACE, _THING = 0.4, 0.2        # what scores less isn't remembered
_OVERLAP = 0.45                 # boxes that share more than this are the same thing
_WAITING = 4                    # pictures between the one that reads and the one that looks

_PERSON = 0                     # the 80 classes of COCO, which both networks know
_VEHICLES = range(1, 9)         # bicycle, car, motorcycle, aeroplane, bus, train, lorry, boat
_ANIMALS = range(14, 24)        # from bird to giraffe


def find_people(path, source, cache=None, progress=lambda done, total: None):
    """The rows of a film, see ``on_screen.row``; kept in *cache*, a ``PeopleCache``.

    An exception in *progress* ends the work.
    """
    def eyes():
        faces, things = Faces(), NanoDet()

        def row(index, picture):
            height = picture.shape[0]
            return on_screen.row(
                index, [(score, box[3] / height) for score, box in faces(picture)],
                [(score, box[2] / height) for kind, score, box in things(picture)
                 if kind == _PERSON])
        return row
    return _find(path, source, cache, progress, on_screen.WIDTH, eyes)


def find_things(path, source, cache=None, progress=lambda done, total: None):
    """``(n, 3)``: frame, best score of a vehicle, best score of an animal.

    The model is fetched first if it isn't here.
    """
    def eyes():
        things = YoloX()

        def row(index, picture):
            found = things(picture)
            return (index, *(max((score for kind, score, _ in found if kind in kinds), default=0)
                             for kinds in (_VEHICLES, _ANIMALS)))
        return row
    return _find(path, source, cache, progress, 3, eyes, models.YOLOX)


def _find(path, source, cache, progress, width, eyes, model=None):
    known = cache.load(source) if cache is not None else None
    if known is not None:
        return known
    if model is not None:
        progress = models.ready(model, progress)
    step = max(1, round(on_screen.STEP * float(source.fps)))
    first = min(step, source.frame_count) // 2
    total = max(1, len(range(first, source.frame_count, step)))
    look, rows, waiting = eyes(), [], deque()
    # One thread reads the film while the other looks at what it has read
    with VideoSource(path) as video, ThreadPoolExecutor(1, "looking") as other, \
            closing(video.get_frame_range(first, source.frame_count - 1, step)) as frames:
        for index, picture in frames:
            waiting.append(other.submit(look, index, picture))
            if len(waiting) > _WAITING:
                rows.append(waiting.popleft().result())
                progress(len(rows), total)
        rows.extend(entry.result() for entry in waiting)
    rows = np.array(rows, np.float32).reshape(-1, width)
    if cache is not None:
        cache.save(source, rows)
    return rows


class PeopleCache(ScoreCache):
    method = on_screen.METHOD


class ThingsCache(ScoreCache):
    method = on_screen.THINGS_METHOD


# -- the networks, each for one thread at a time -----------------------------------------


class Faces:
    """YuNet, of W. Wu, H. Peng and S. Yu."""

    def __init__(self):
        with open(models.path_of(models.YUNET), "rb") as file:      # OpenCV can't read all paths
            data = np.frombuffer(file.read(), np.uint8)
        self._net = cv2.FaceDetectorYN.create("onnx", data, np.empty(0, np.uint8), (320, 320),
                                              score_threshold=_FACE)

    def __call__(self, picture):
        """``[(score, (x, y, width, height))]`` in pixels of an RGB *picture*."""
        small, scale = _fitted(picture, _FACES_AT)
        self._net.setInputSize(small.shape[1::-1])
        found = self._net.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))[1]
        return [] if found is None else [(float(face[14]), face[:4] / scale) for face in found]


class _Things:
    """A network that knows the classes of COCO and looks with grids, from fine to coarse."""

    model = size = around = None

    def __init__(self, fast=False):
        self._net = models.network(self.model, fast)
        self._input = self._net.get_inputs()[0].name

    def __call__(self, picture):
        """``[(class, score, (x, y, width, height))]`` in pixels of an RGB *picture*."""
        small, scale = _fitted(picture, self.size)
        whole = np.full((self.size, self.size, 3), self.around, np.float32)
        whole[:small.shape[0], :small.shape[1]] = small[..., ::-1]
        results = self._net.run(None, {self._input: self._prepared(whole).transpose(2, 0, 1)[None]})
        boxes, scores = self._read([result[0] for result in results])
        kinds, best = scores.argmax(axis=1), scores.max(axis=1)
        good = best >= _THING
        boxes, kinds, best = boxes[good] / scale, kinds[good], best[good]
        if not len(best):
            return []
        kept = cv2.dnn.NMSBoxesBatched(boxes.tolist(), best.tolist(), kinds.tolist(),
                                       _THING, _OVERLAP)
        return [(int(kinds[index]), float(best[index]), boxes[index]) for index in kept]

    def _prepared(self, picture):
        return picture

    def _points(self, side):
        """The points of a grid as ``(x, y)`` in steps, and the step in pixels."""
        y, x = np.mgrid[:side, :side]
        return np.stack([x, y], axis=2).reshape(-1, 2), self.size // side


class NanoDet(_Things):
    """NanoDet-Plus, of RangiLyu; small and quick."""

    model, size, around = models.NANODET, 416, 0

    def _prepared(self, picture):
        mean, spread = (103.53, 116.28, 123.675), (57.375, 57.12, 58.395)
        return (picture - np.float32(mean)) / np.float32(spread)

    def _read(self, results):
        """For each point it says how far the box reaches to the four sides, as how likely each
        of 0 to 7 steps is.
        """
        by_size = sorted(results, key=len, reverse=True)
        boxes, scores = [], []
        for pair in zip(by_size[::2], by_size[1::2]):
            score, reach = sorted(pair, key=lambda part: part.shape[1] != 80)
            points, step = self._points(round(len(score) ** 0.5))
            points = points * step + (step - 1) / 2
            likely = reach.reshape(len(score), 4, 8)
            likely = np.exp(likely - likely.max(axis=2, keepdims=True))
            likely /= likely.sum(axis=2, keepdims=True)
            far = (likely * np.arange(8)).sum(axis=2) * step
            boxes.append(np.concatenate([points - far[:, :2], far[:, :2] + far[:, 2:]], axis=1))
            scores.append(score)
        return np.concatenate(boxes), np.concatenate(scores)


class YoloX(_Things):
    """YOLOX-S, of Z. Ge and others; larger, slower and more often right."""

    model, size, around = models.YOLOX, 640, 114

    def __init__(self):
        super().__init__(fast=True)

    def _read(self, results):
        """Middle and size of a box for each point, whether something is there, and what."""
        (found,) = results
        grids = [self._points(self.size // step) for step in (8, 16, 32)]
        points = np.concatenate([points for points, _ in grids])
        steps = np.concatenate([np.full((len(points), 1), step) for points, step in grids])
        sizes = np.exp(found[:, 2:4]) * steps
        corners = (found[:, :2] + points) * steps - sizes / 2
        return np.concatenate([corners, sizes], axis=1), found[:, 4:5] * found[:, 5:]


def _fitted(picture, longest):
    """The picture with *longest* as its longer side, and by how much it was scaled."""
    height, width = picture.shape[:2]
    scale = longest / max(height, width)
    size = max(1, round(width * scale)), max(1, round(height * scale))
    how = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    return cv2.resize(picture, size, interpolation=how), scale
