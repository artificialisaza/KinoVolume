"""Volumes to be made later: which film, which part of it and with which settings.

A job is planned completely before anything runs, so that the user can see what will come out,
and nothing that happens in the window afterwards changes it.  No Qt in here.
"""

import os
from dataclasses import dataclass, field
from itertools import count

from models import recipe
from models.result import KIND_NAMES
from models.video_source import VideoSource
from utils.language import tr

WAITING, RUNNING, DONE, FAILED, CANCELLED = "waiting", "running", "done", "failed", "cancelled"

#: Which part of each film
WHOLE, SAME_TIME, SAME_PART = "whole", "time", "part"

FEW_FRAMES = 25     # fewer make a very thin volume

_numbers = count(1)


@dataclass(frozen=True)
class Film:
    """What has to be known about a film to plan with it."""

    path: str
    width: int
    height: int
    fps: float
    frame_count: int

    @classmethod
    def of(cls, video):
        return cls(video.file_path, video.width, video.height, video.fps or 0.0,
                   video.frame_count)

    @classmethod
    def read(cls, path):
        """Raises ValueError with a sentence for the user if *path* isn't a film."""
        try:
            with VideoSource(path) as video:
                film = cls.of(video)
        except ValueError:
            raise ValueError(tr("{basename} can't be opened as a film.",
                                basename=os.path.basename(path))) from None
        if film.frame_count < 2 or film.width < recipe.SMALLEST or film.height < recipe.SMALLEST:
            raise ValueError(tr("{name} is too short or too small for a volume.", name=film.name))
        return film

    @property
    def name(self):
        return os.path.splitext(os.path.basename(self.path))[0]

    def seconds(self, frames):
        return frames / self.fps if self.fps > 0 else 0.0


@dataclass(frozen=True)
class Stretch:
    """Frames *start* to *end* of a film, the last one included."""

    film: Film
    start: int
    end: int
    label: str = ""

    @property
    def length(self):
        return self.end - self.start + 1


@dataclass(eq=False)
class Job:
    """One volume to make.  The queue changes the lower half."""

    film: Film
    recipe: dict                        # fitted to the film, with its mode and its range
    label: str = ""
    base: str = ""                      # its folder is made inside this one
    keep_path: bool = True              # may metadata.json say where the film is?
    unsaved: bool = True                # does the result wait until the user saves it?
    show: bool = False                  # open the result as soon as it's there
    number: int = field(default_factory=lambda: next(_numbers))

    state: str = WAITING
    message: str = ""                   # why it failed
    done: int = 0
    total: int = 0
    folder: str = ""
    result: dict | None = None

    @property
    def mode(self):
        return self.recipe["mode"]

    @property
    def title(self):
        parts = [self.film.name, self.label, kind_of(self.recipe)]
        return " · ".join(part for part in parts if part)

    @property
    def is_open(self):
        return self.state in (WAITING, RUNNING)

    def percent(self):
        return round(100 * self.done / self.total) if self.total else 0

    def frames(self):
        return frames_of(self.recipe["range"])


def kind_of(made):
    """What a recipe makes, as a person says it."""
    settings = made["settings"]
    name = None
    if made["mode"] == "Cuboid":
        name = "cuboid_fill" if settings.get("cuboid_fill_mode") == "Fill" else "cuboid_void"
    elif made["mode"] == "Slice" and settings.get("orthogonal_enabled"):
        name = "orthogonal"
    return KIND_NAMES.get(name) or tr(made["mode"])


def frames_of(marks):
    """How many frames of the film a range uses."""
    return (marks["end"] - marks["start"]) // marks["skip"] + 1


# --- which part of a film -------------------------------------------------------------------

def stretch_of(film, which=WHOLE, model=None):
    """The part of *film* that *which* says; *model* is the marked stretch of another film.

    Raises ValueError with a sentence for the user if the film has no such part.
    """
    last = film.frame_count - 1
    if which == WHOLE or model is None:
        return Stretch(film, 0, last)
    if model.film == film:
        return Stretch(film, model.start, model.end)
    if which == SAME_TIME:
        if model.film.fps <= 0 or film.fps <= 0:
            raise ValueError(tr("{name} doesn't say how fast it runs.", name=film.name))
        rate = film.fps / model.film.fps
    else:
        rate = film.frame_count / model.film.frame_count
    start = round(model.start * rate)
    end = round((model.end + 1) * rate) - 1
    if start >= last:
        raise ValueError(tr("{name} is over before this stretch begins.", name=film.name))
    return Stretch(film, start, min(max(end, start + 1), last), model.label)


def skip_for(length, most):
    """The smallest skip that takes no more than *most* of *length* frames."""
    return max(1, -(-length // max(2, most)))


# --- jobs -------------------------------------------------------------------------------------

def plan(made, stretch, skip=None, most=None, **values):
    """The job that makes *stretch* with the settings of the recipe *made*.

    Every *skip*-th frame is taken, or at most *most* of them, or as many as the recipe says.
    """
    if skip is None:
        skip = made.get("range", {}).get("skip", made.get("skip", 1))
    if most is not None:
        skip = skip_for(stretch.length, most)
    film = stretch.film
    fitted = recipe.fit(
        {**made, "range": {"start": stretch.start, "end": stretch.end, "skip": skip}},
        film.width, film.height, film.frame_count)
    if fitted["mode"] is None:
        raise ValueError(tr("These settings don't say which mode they are for."))
    return Job(film, fitted, stretch.label, **values)


def notes(job):
    """What the user should know about a job before it runs, as short sentences."""
    said = []
    frames = frames_of(job.recipe["range"])
    if frames < 2:
        said.append(tr("only one frame"))
    elif frames < FEW_FRAMES:
        said.append(tr("only {frames} frames", frames=frames))
    if job.mode == "Slit-tear" and not job.recipe["settings"].get("slittear_lines"):
        said.append(tr("no lines drawn"))
    return said


def problem(job):
    """Why a job can't be done at all, or an empty text."""
    if frames_of(job.recipe["range"]) < 2:
        return tr("It has only one frame. A smaller skip takes more.")
    if job.mode == "Slit-tear" and not job.recipe["settings"].get("slittear_lines"):
        return tr("No lines are drawn.")
    return ""
