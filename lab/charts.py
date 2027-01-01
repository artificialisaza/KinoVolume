"""Which charts there are, what can be set, and the tables that each one is drawn from.

A chart is saved as a *spec*: plain JSON that says how to draw, never what was found.
The numbers come from the project each time, so a chart can't become outdated.  This
module doesn't need matplotlib; ``lab.figures`` draws.
"""

import copy
import math
import re
from dataclasses import dataclass

from lab import tables, topics
from lab.model import Chart
from lab.sound import MEASURES
from lab.wording import unit_name
from utils.language import tr

VERSION = 1                     # of the spec; raise it when an old one would be read wrongly
GROUPS = "groups"               # instead of a track: the groups themselves
_POINTS = 2000                  # values along a curve; more can't be seen

SIZES = {                       # width and height in inches, size of the letters in points
    "column": (3.35, 2.6, 7), "wide": (6.9, 3.9, 8), "slide": (13.33, 7.5, 17),
    "poster": (23.4, 16.5, 30)}
SIZE_NAMES = {"column": tr("One column (85 mm)"), "wide": tr("Two columns (175 mm)"),
              "slide": tr("Slide (16:9)"), "poster": tr("Poster (A2)"), "own": tr("Own size")}
LOOKS = {"color": tr("Colour"), "grey": tr("Greyscale"), "dark": tr("Dark")}
PALETTES = {                    # beside that of the look, which is safe for colour-blind readers
    "bright": (tr("Bright"), ("#4477aa", "#ee6677", "#228833", "#ccbb44", "#66ccee", "#aa3377",
                          "#bbbbbb", "#222255")),
    "soft": (tr("Soft"), ("#88ccee", "#cc6677", "#ddcc77", "#117733", "#332288", "#aa4499",
                      "#44aa99", "#999933")),
    "warm": (tr("Warm"), ("#7a0403", "#c22f22", "#e8623a", "#f39c5b", "#f7c98b", "#8c5a3c",
                      "#5c3a2e", "#b98b73")),
    "cold": (tr("Cold"), ("#08306b", "#1f6aa5", "#4a9bc7", "#8cc3dd", "#2a7f62", "#66b38f",
                      "#5a5f8c", "#9aa0c7")),
    "reds": ("KinoVolume", ("#c05050", "#4a4a4a", "#e09a6a", "#8a8a8a", "#7a2c2c", "#d9b8a0",
                            "#2c5a6a", "#a8a8a8")),
}
LEGENDS = {"auto": tr("Where there is room"), "right": tr("At the right"), "below": tr("Below"),
           "none": tr("None")}
LETTERS, LINES = (0.6, 2.5), (0.4, 4.0)     # the least and the most, as factors
CENTIMETRES = (4.0, 120.0)
CLEAR = "none"                  # a ground that lets through what is behind


@dataclass(frozen=True)
class Option:
    """Something that can be set.  *choices* are ``(value, name)``, or where to find them:
    "feature", "measure", "track", "track or shots", "topics", "length or feature"; None is a
    yes or no."""

    name: str
    label: str
    default: object
    choices: object = None


@dataclass(frozen=True)
class Kind:
    title: str
    question: str
    options: tuple
    needs: tuple                # tables, see tables_for


_LOG = Option("log", tr("Logarithmic"), False)
_OF_GROUPS = Option("groups", tr("Mark the groups"), True)
_COMPARE = Option("of", tr("Lines for"), "films", (("films", tr("Films")),
                                               ("groups", tr("Sections of groups"))))
_TOPICS = Option("of", tr("What"), topics.NAMES, "topics")

KINDS = {
    "shot_lengths": Kind(
        tr("Shot lengths over time"), tr("Does the film speed up?"),
        (Option("x", tr("Along"), "time",
                (("time", tr("Time")), ("number", tr("Number of the shot")))),
         Option("window", tr("Average of"), 9, ((0, tr("No average")), *(
             (n, tr("{n} shots", n=n)) for n in (3, 5, 9, 15, 31, 61)))),
         Option("degree", tr("Trend"), 3, ((0, tr("No trend")), (1, tr("Straight")),
                                           (2, tr("One bend")),
                                       (3, tr("Two bends")), (6, tr("Up to five bends")))),
         _LOG, _OF_GROUPS), ("shots", "themes")),
    "lengths": Kind(
        tr("How long shots are"), tr("Is the editing regular or varied?"),
        (Option("bins", tr("Bars"), 0,
                ((0, tr("Automatic")), *((n, str(n)) for n in (10, 20, 40)))),
         _LOG), ("shots", "themes")),
    "groups": Kind(
        tr("Groups compared"), tr("How do two sections differ?"),
        (Option("y", tr("Measure"), "duration_s", "measure"),
         Option("of", tr("Dots are"), "shots", (("shots", tr("Shots inside")),
                                            ("sections", tr("The sections themselves")))),
         _LOG), ("shots", "themes")),
    "feature": Kind(
        tr("Measure over time"), tr("Where do brightness, colour or movement change?"),
        (Option("feature", tr("Measure"), "brightness", "feature"),
         Option("bands", tr("Show the shots"), True), _OF_GROUPS),
        ("shots", "themes", "timeseries")),
    "tones": Kind(
        tr("Tones over time"), tr("What does the film sound like?"),
        (Option("loudness", tr("Show the loudness"), True),
         Option("pitch", tr("Show the pitch"), False),
         Option("cuts", tr("Show the cuts"), False), _OF_GROUPS),
        ("shots", "themes", "tones")),
    "ribbon": Kind(
        tr("Colour ribbon"), tr("What is the palette through time?"),
        (Option("by", tr("One colour for"), "time", (
            ("time", tr("Each moment")), ("shot", tr("Each shot")))),),
        ("shots", "themes", "timeseries")),
    "categories": Kind(
        tr("Words over time, and their totals"), tr("How much screen time does each word have?"),
        (Option("track", tr("Track"), "", "track"),), ("observations", "themes", "codebook")),
    "together": Kind(
        tr("Words that occur together"), tr("Which words occur at the same time?"),
        (Option("value", tr("Numbers are"), "percent", (("percent", tr("% of the word in the row")),
                                                    ("seconds", tr("Seconds")))),),
        ("observations", "themes", "codebook")),
    "scatter": Kind(
        tr("Two measures against each other"), tr("Is shot length related to movement?"),
        (Option("unit", tr("Dots are"), "shot", "track or shots"),
         Option("x", tr("Across"), "duration_s", "measure"),
         Option("y", tr("Up"), "motion", "measure"),
         Option("log", tr("Logarithmic across"), False)), ("shots", "themes", "matrix")),
    "rhythm": Kind(
        tr("Rhythm of films of any length"), tr("How do films of different length compare?"),
        (_COMPARE, Option("parts", tr("Equal parts"), 20,
                          tuple((n, str(n)) for n in (4, 10, 20, 50))),
         Option("relative", tr("Relative to the own average"), False)), ("shots", "themes")),
}
KINDS |= {
    "amounts": Kind(
        tr("Bars of words, labels and groups"), tr("How much is there of each word, in each film?"),
        (_TOPICS,
         Option("measure", tr("Measure"), "count", (
             ("count", tr("How often")), ("rate", tr("How often per minute")),
             ("time", tr("Time together")), ("share", tr("Share of the film")),
             ("mean", tr("Mean length")))),
         Option("bars", tr("Bars"), "films", (
             ("films", tr("One for each film")), ("all", tr("All films in one")),
             ("topics", tr("Film by film, a bar for each word")),
             ("stacked", tr("Film by film, words on each other")),
             ("filled", tr("Film by film, words as parts of 100 %")))),
         Option("order", tr("Order"), "project", (
             ("project", tr("As in the project")), ("most", tr("The largest first")),
             ("least", tr("The smallest first")), ("name", tr("By name")))),
         Option("most", tr("How many"), 0, ((0, tr("All")), *((n, tr("The first {n}", n=n))
                                                       for n in (3, 5, 8, 12, 20)))),
         Option("upright", tr("Upright bars"), False), Option("numbers", tr("Numbers on them"),
                                                              True)),
        ("topics", "themes")),
    "connected": Kind(
        tr("The same words, connected"), tr("Where does each film have it?"),
        (_TOPICS,
         Option("how", tr("Connect"), topics.IN_ORDER, (
             (topics.IN_ORDER, tr("In order")), (topics.EVERY, tr("Every one")), ("none",
                                                                                  tr("Not")))),
         Option("scale", tr("Scale"), "time", (("time", tr("Seconds")),
                                               ("percent", tr("% of the film")))),
         Option("near", tr("Only the part with sections"), False),
         Option("words", tr("Names in the sections"), False)), ("topics", "themes")),
    "values": Kind(
        tr("A measure of the same word in several films"),
        tr("Are the close-ups of one film longer, darker or calmer?"),
        (_TOPICS, Option("y", tr("Measure"), "duration_s", "length or feature"), _LOG),
        ("topics", "themes")),
}
# How a chart looks.  A style can be given to other charts
STYLE = {"look": "color", "palette": "", "size": "wide", "cm": [16.0, 9.0], "font": "",
         "letters": 1.0, "lines": 1.0, "legend": "auto", "ground": "", "grid": True,
         "headed": True, "below": True}
# What every chart has, apart from its own options
_COMMON = {"version": VERSION, "title": "", "sources": [], "span": None, "group": "",
           "without": [],               # ids of topics that are left out
           "colors": {},                # name of what has a colour -> another colour
           "limits": [None, None],      # where the axis of the numbers begins and ends
           "x_title": "", "y_title": "", "note": "", **STYLE}
COMMON = tuple(name for name in _COMMON if name != "version")


def new_spec(kind, **values):
    """A complete spec, with the defaults for what isn't given."""
    return {"kind": kind, **copy.deepcopy(_COMMON),
            **{option.name: option.default for option in KINDS[kind].options}, **values}


def complete(spec):
    """The spec with defaults for what is missing or makes no sense.

    Fields that aren't known are kept, as everywhere in the file.
    """
    result = {**new_spec(spec["kind"]), **spec}
    for name, choices in (("look", LOOKS), ("size", SIZE_NAMES), ("legend", LEGENDS),
                          ("palette", ("", *PALETTES))):
        if result[name] not in choices:
            result[name] = _COMMON[name]
    for name, limits in (("letters", LETTERS), ("lines", LINES)):
        result[name] = _limited(result[name], limits, _COMMON[name])
    size = result["cm"] if isinstance(result["cm"], (list, tuple)) else ()
    result["cm"] = [_limited(value, CENTIMETRES, usual) for value, usual in zip(
        size if len(size) == 2 else _COMMON["cm"], _COMMON["cm"])]
    for name in ("grid", "headed", "below"):
        result[name] = bool(result[name])
    for name in ("title", "font", "x_title", "y_title", "note"):
        result[name] = str(result[name] or "")
    if not (result["ground"] in ("", CLEAR) or _is_color(result["ground"])):
        result["ground"] = ""
    limits = result["limits"] if isinstance(result["limits"], (list, tuple)) else ()
    low, high = (value if tables.is_number(value) else None for value in limits) if len(
        limits) == 2 else (None, None)
    result["limits"] = [low, high] if None in (low, high) or low < high else [None, None]
    colors = result["colors"] if isinstance(result["colors"], dict) else {}
    result["colors"] = {str(name): color for name, color in colors.items() if _is_color(color)}
    if not isinstance(result["without"], list):
        result["without"] = []
    for option in KINDS[spec["kind"]].options:
        value = result[option.name]
        if option.choices is None:
            result[option.name] = bool(value)
        elif isinstance(option.choices, tuple) and value not in [v for v, _ in option.choices]:
            result[option.name] = option.default
    if not isinstance(result["sources"], list):
        result["sources"] = []
    span = result["span"]
    if not (isinstance(span, (list, tuple)) and len(span) == 2 and len(result["sources"]) == 1
            and all(isinstance(value, int) for value in span) and span[0] < span[1]):
        result["span"] = None       # frames mean something in one film only
    return result


def _limited(value, limits, usual):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return usual
    return min(max(float(value), limits[0]), limits[1])


def _is_color(value):
    return isinstance(value, str) and re.fullmatch("#[0-9a-fA-F]{6}", value) is not None


def size_of(spec):
    """``(width, height, letters)`` in inches and points."""
    if spec.get("size") == "own":
        width, height = (side / 2.54 for side in spec["cm"])
        letters = min(max(4.4 * math.sqrt(math.sqrt(width * height)), 6), 40)
    else:
        width, height, letters = SIZES.get(spec.get("size"), SIZES["wide"])
    return width, height, letters * spec.get("letters", 1.0)


def style_of(spec):
    """How this chart looks, to give it to others."""
    return copy.deepcopy({name: spec[name] for name in STYLE if name in spec})


def title_of(chart):
    """What a :class:`~lab.model.Chart` is called in lists."""
    kind = KINDS.get(chart.spec.get("kind"))
    return chart.label or str(chart.spec.get("title") or "") or (
        kind.title if kind else tr("Chart"))


def new_chart(spec, label=""):
    return Chart(spec=dict(spec), label=label)


# -- what charts are drawn from -------------------------------------------------------


def tables_for(project, features=None, spec=None, sounds=None):
    """The tables that a chart needs, by name.  *features*: see ``tables.matrix``.

    *sounds* is film -> :class:`~lab.sound.Sound`, for the picture of the tones.
    """
    kind = KINDS.get((spec or {}).get("kind"))
    needs = kind.needs if kind else tuple({name for entry in KINDS.values()
                                           for name in entry.needs})
    makers = {
        "shots": lambda: tables.shots(project, features),
        "themes": lambda: tables.themes(project, features),
        "observations": lambda: tables.observations(project),
        "codebook": lambda: tables.codebook(project),
        "topics": lambda: tables.topics(project, (spec or {}).get("of", topics.NAMES), features),
        "tones": lambda: sounds or {},
        "timeseries": lambda: tables.timeseries(project, features or {}, _step(project, spec)),
        "matrix": lambda: _matrix(project, features, (spec or {}).get("unit", "shot"))}
    return {"films": tables.films(project), **{name: makers[name]() for name in needs}}


def _step(project, spec):
    """How many frames make one value of a curve."""
    chosen = (spec or {}).get("sources") or project.sources
    longest = max((project.sources[name].frame_count for name in chosen
                   if name in project.sources), default=1)
    span = (spec or {}).get("span")
    if span:
        longest = min(longest, span[1] - span[0])
    return max(1, math.ceil(longest / _POINTS))


def _matrix(project, features, unit):
    if unit != "shot" and unit not in project.tracks:
        unit = "shot"
    return tables.matrix(project, unit, features)


def measures(project, features=None):
    """``(name, title)`` of what can be compared: the length, features, words and groups."""
    empty = tables.matrix(project, "shot", features, sources=())
    return [(name, measure_title(name)) for name in empty.columns[5:]]


def measure_title(name):
    if name == "duration_s":
        return tr("Length (s)")
    if name in MEASURES:
        feature = MEASURES[name]
        return f"{feature.label} ({unit_name(feature.unit)})"
    if name.startswith("theme="):
        name = tr("Group: {name}", name=name[len("theme="):])
    return tr("{name} (share, 0 to 1)", name=name)
