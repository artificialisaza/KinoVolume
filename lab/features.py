"""Numbers for every frame of a film, calculated once and kept.

All frames are made 320 pixels wide first, so that films of different sizes compare.
Values are blank (NaN) where they aren't known: before the first frame there is
nothing to compare with, and frames that weren't looked at yet have none.
"""

import hashlib
import json
import os
import zipfile
from dataclasses import asdict, dataclass

import cv2
import numpy as np

from lab import LabError
from lab.measure import LUMA
from utils import settings as app_settings
from utils.language import tr

VERSION = 1                     # raise it when a formula below changes
LOOK_BACK = 3                  # frames that the comparisons need before the first
_EDGES = (100, 200)             # Canny's two thresholds
_HUES = 180                     # OpenCV counts hue in steps of two degrees


@dataclass(frozen=True)
class Feature:
    label: str
    unit: str                   # in English, as in tables; wording.unit_name says it
    explanation: str
    compares: bool = False      # with the frame before, so it means nothing at a cut


FEATURES = {
    "brightness": Feature(
        tr("Brightness"), "0 to 1", tr("Average brightness of the picture (BT.709).")),
    "contrast": Feature(
        tr("Contrast"), "0 to 1", tr("Standard deviation of the brightness inside the "
                                         "picture.")),
    "lightness": Feature(
        tr("Lightness (L*)"), "0 to 100", tr("Average L* in CIELAB: brightness as the eye sees "
                                                 "it.")),
    "green_red": Feature(
        tr("Green to red (a*)"), "a*", tr("Average a* in CIELAB: below 0 is green, above 0 red.")),
    "blue_yellow": Feature(
        tr("Blue to yellow (b*)"), "b*", tr("Average b* in CIELAB: below 0 is blue, above 0 "
                                            "yellow.")),
    "colorfulness": Feature(
        tr("Colourfulness"), "M", tr("Hasler and Süsstrunk's measure: 0 is grey, above 80 very "
                                     "vivid.")),
    "edges": Feature(
        tr("Edges"), "0 to 1", tr("Share of the picture that is a sharp edge (Canny).")),
    "change_brightness": Feature(
        tr("Change of brightness"), "0 to 1", tr("Average change of each pixel since the last "
                                                     "frame."),
        True),
    "change_saturation": Feature(
        tr("Change of saturation"), "0 to 1", tr("Average change of each pixel since the last "
                                                     "frame; dark pixels count less."), True),
    "change_hue": Feature(
        tr("Change of hue"), "0 to 1", tr("Average change of each pixel since the last frame; "
                                              "grey and dark pixels count less, because they have "
                                              "no clear hue."), True),
    "motion": Feature(
        tr("Movement"), "% of width/s", tr("Average speed in the picture (Farnebäck's optical "
                                               "flow); movement of the camera counts too."), True),
}
# For finding shots: how much changed since one, two and three frames ago, see _change
_HELPERS = ("change_1", "change_2", "change_3")
_STEP = 0.25                    # how much a change of the whole picture's brightness counts
_DARKEST = 0.02


@dataclass(frozen=True)
class AnalysisSettings:
    """What the numbers depend on, apart from the film."""

    width: int = 320
    motion: bool = False
    version: int = VERSION

    def names(self):
        return tuple(name for name in (*FEATURES, *_HELPERS) if self.motion or name != "motion")

    def key(self):
        text = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:8]


# -- one frame ----------------------------------------------------------------------


def shrink(picture, width):
    """The picture at the size that is analysed; small ones stay as they are."""
    height, full = picture.shape[:2]
    if full <= width:
        return picture
    return cv2.resize(picture, (width, max(1, round(height * width / full))),
                      interpolation=cv2.INTER_AREA)


class _Prepared:
    """A small RGB picture with what the comparisons need."""

    def __init__(self, picture):
        self.picture = picture
        self.light = cv2.transform(picture.astype(np.float32) / 255, LUMA.reshape(1, 3))
        self.hue, self.saturation, self.value = cv2.split(cv2.cvtColor(picture, cv2.COLOR_RGB2HSV))

    def differences(self, other):
        apart = cv2.absdiff(self.hue, other.hue)
        apart = cv2.min(apart, cv2.subtract(np.full_like(apart, _HUES), apart))
        colored = cv2.min(self.saturation, other.saturation)
        bright = cv2.max(self.value, other.value)       # in the dark, colour is only noise
        return {
            "change_brightness": cv2.norm(self.light, other.light, cv2.NORM_L1) / apart.size,
            "change_saturation": _mean_product(
                cv2.absdiff(self.saturation, other.saturation), bright),
            "change_hue": _mean_product(apart, colored, bright) * 255 / (_HUES / 2),
        }


def _mean_product(*parts):
    """The average of 8-bit pictures multiplied with each other, each from 0 to 1."""
    result = parts[0].astype(np.float32)
    for part in parts[1:]:
        result = cv2.multiply(result, part.astype(np.float32), scale=1 / 255)
    return cv2.mean(result)[0] / 255


def _change(this, other):
    """How unlike two pictures are, for finding cuts.

    Both are made equally bright first.  Otherwise the flicker of an old print, and
    every lamp that is switched on, would look like a cut.
    """
    one, two = (max(cv2.mean(frame.light)[0], _DARKEST) for frame in (this, other))
    middle = (one + two) / 2
    pattern = cv2.norm(cv2.addWeighted(
        this.picture, middle / one, other.picture, -middle / two, 0, dtype=cv2.CV_32F),
        cv2.NORM_L1) / this.picture.size / 255
    return pattern + _STEP * abs(one - two)


def _still(this):
    """What needs no other frame."""
    mean, spread = cv2.meanStdDev(this.light)
    red, green, blue = cv2.split(this.picture.astype(np.float32))
    red_green, yellow_blue = red - green, 0.5 * (red + green) - blue
    (rg_mean, rg_spread), (yb_mean, yb_spread) = (
        [float(value[0, 0]) for value in cv2.meanStdDev(part)] for part in (red_green, yellow_blue))
    lab = cv2.mean(cv2.cvtColor(this.picture.astype(np.float32) / 255, cv2.COLOR_RGB2LAB))
    edges = cv2.Canny(cv2.cvtColor(this.picture, cv2.COLOR_RGB2GRAY), *_EDGES)
    return {
        "brightness": mean[0, 0], "contrast": spread[0, 0],
        "lightness": lab[0], "green_red": lab[1], "blue_yellow": lab[2],
        "colorfulness": np.hypot(rg_spread, yb_spread) + 0.3 * np.hypot(rg_mean, yb_mean),
        "edges": cv2.countNonZero(edges) / edges.size,
    }


def _movement(this, last, fps):
    """Average speed, in % of the width per second."""
    first, second = (cv2.convertScaleAbs(frame.light, alpha=255) for frame in (last, this))
    flow = cv2.calcOpticalFlowFarneback(first, second, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    speed = cv2.mean(cv2.magnitude(*cv2.split(flow)))[0]
    return 100 * speed / first.shape[1] * float(fps)


def features_of(before, picture, fps, motion=False):
    """The values of one frame.

    *before* holds up to three frames that come before it, the nearest last; all are
    small RGB pictures or were returned by :func:`prepare`.
    """
    this = prepare(picture)
    before = [prepare(frame) for frame in before[-LOOK_BACK:]]
    values = _still(this)
    if before:
        values.update(this.differences(before[-1]))
        if motion:
            values["motion"] = _movement(this, before[-1], fps)
    for back in range(1, len(before) + 1):
        values[f"change_{back}"] = _change(this, before[-back])
    return values


def prepare(picture):
    return picture if isinstance(picture, _Prepared) else _Prepared(picture)


# -- a whole film -------------------------------------------------------------------


class Features:
    """One value per frame and name, and which frames were looked at."""

    def __init__(self, frame_count, settings=AnalysisSettings()):
        self.settings = settings
        self.frame_count = frame_count
        self.done = np.zeros(frame_count, bool)
        self.values = {name: np.full(frame_count, np.nan, np.float32)
                       for name in settings.names()}

    def put(self, frame, values):
        for name, value in values.items():
            self.values[name][frame] = value
        self.done[frame] = True

    def missing(self, start=0, end=None):
        """Stretches that weren't looked at yet, as ``(start, end)``."""
        return _runs(~self.done, start, self.frame_count if end is None else end)

    def known(self):
        """Stretches that were."""
        return _runs(self.done, 0, self.frame_count)

    def series(self, cuts=()):
        """Name -> one value per frame, for the tables.

        At *cuts* the comparisons are blank: they compare two shots, and one such
        value would dominate the average of a short shot.
        """
        result = {}
        for name in FEATURES:
            if name not in self.values:
                continue
            result[name] = self.values[name]
            if FEATURES[name].compares and len(cuts):
                result[name] = result[name].copy()
                result[name][list(cuts)] = np.nan
        return result


def _runs(flags, start, end):
    part = np.concatenate(([False], flags[start:end], [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(part)) + start
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


# -- on disk ------------------------------------------------------------------------


class FeatureCache:
    """Files with features, recognised by the film's fingerprint and the settings.

    They are kept on this computer and, if the project has a file, also beside it,
    so that whoever gets the folder needn't calculate them again.
    """

    def __init__(self, project_path=None):
        self.folders = [local_folder()]
        if project_path:
            self.folders.append(os.path.splitext(os.path.abspath(project_path))[0] + " analysis")

    @staticmethod
    def file_name(source, settings):
        return f"{source.fingerprint[:16]}-{settings.key()}.npz"

    def load(self, source, settings=AnalysisSettings()):
        """The features, empty where nothing was calculated yet."""
        found = [self._read(os.path.join(folder, self.file_name(source, settings)),
                            source, settings) for folder in self.folders]
        found = [features for features in found if features is not None]
        if not found:
            return Features(source.frame_count, settings)
        return max(found, key=lambda features: features.done.sum())

    def best(self, source):
        """The most complete analysis there is of a film, with or without movement."""
        return max((self.load(source, AnalysisSettings(motion=motion)) for motion in (True, False)),
                   key=lambda features: features.done.sum())

    def save(self, source, features):
        self._write(self.file_name(source, features.settings), done=features.done,
                    about=json.dumps(asdict(features.settings)),
                    fingerprint=source.fingerprint, **features.values)

    def _write(self, name, **arrays):
        """A file with *arrays* in each folder; never half of one."""
        for folder in self.folders:
            path = os.path.join(folder, name)
            partial = path + ".partial"
            try:
                os.makedirs(folder, exist_ok=True)
                with open(partial, "wb") as file:
                    np.savez_compressed(file, **arrays)
                os.replace(partial, path)
            except OSError as error:
                raise LabError(tr("The analysis can't be saved: {value}",
                                  value=error.strerror or error)) from None
            finally:
                if os.path.exists(partial):
                    os.remove(partial)

    @staticmethod
    def _read(path, source, settings):
        try:
            with np.load(path) as file:
                if str(file["fingerprint"]) != source.fingerprint:
                    return None
                features = Features(source.frame_count, settings)
                features.done = file["done"]
                features.values = {name: file[name] for name in settings.names()}
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
            return None         # not there, or damaged: calculate again
        lengths = {len(features.done), *map(len, features.values.values())}
        return features if lengths == {source.frame_count} else None


def local_folder():
    return os.path.join(os.path.dirname(app_settings.SETTINGS_FILE), ".kinovolume_analysis")
