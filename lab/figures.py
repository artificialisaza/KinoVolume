"""Draws the charts of ``lab.charts``.

``figure(spec, tables)`` makes a matplotlib figure from plain tables, so a chart can be
drawn again from the exported files.  What can't be drawn becomes an explanation instead
of an error.  Each figure has ``marks``: which shots or sections are where in it.
"""

import colorsys
import io
import logging
import math
import os
import textwrap
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from types import SimpleNamespace

import matplotlib
import matplotlib.lines
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PolyCollection
from matplotlib.colors import Normalize, to_hex, to_rgb
from matplotlib.figure import Figure
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path
from matplotlib.ticker import FixedLocator, FuncFormatter, MaxNLocator, NullLocator
from matplotlib.transforms import ScaledTranslation

from lab import LabError, stats, topics
from lab.charts import (
    CLEAR, GROUPS, KINDS, PALETTES, VERSION, complete, measure_title, size_of)
from lab.measure import common, covered, merged
from lab.sound import HEARD, MEASURES, REACH, TONES, picture, tone_of
from lab.tables import is_number
from lab.units import percent, seconds
from lab.wording import number
from utils.language import counted, tr

ROWS = 8                        # films or groups beside each other; more can't be read
DPI = {"png": 300}
_REACH = 0.02                   # how far from a dot, as part of the width, still is on it
_TICKS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200)
_STEPS = [1, 2, 5, 10]          # between the numbers of an axis
_BOX = 1.5                      # whiskers go to values this many box lengths away (Tukey)
_SWARM = 45                     # rows of dots that one group is sorted into

# Okabe and Ito's colours, which can be told apart with any kind of colour vision.
# Shape and dashes always change too, so that nothing depends on the colour alone.
_LOOKS = {
    "color": {"paper": "#ffffff", "ink": "#222222", "faint": "#d9d9d9", "band": "#efefef",
              "map": "cividis", "series": ("#0072b2", "#d55e00", "#009e73", "#e69f00",
                                           "#56b4e9", "#cc79a7", "#000000", "#8c6d1f")},
    "grey": {"paper": "#ffffff", "ink": "#111111", "faint": "#d4d4d4", "band": "#eeeeee",
             "map": "Greys", "series": ("#3a3a3a", "#8c8c8c", "#5e5e5e", "#b0b0b0",
                                        "#1a1a1a", "#777777", "#9f9f9f", "#4c4c4c")},
    "dark": {"paper": "#1e1e1e", "ink": "#e6e6e6", "faint": "#444444", "band": "#2c2c2c",
             "map": "cividis", "series": ("#56b4e9", "#e8743b", "#1fbf92", "#f0c542",
                                          "#cc79a7", "#b0b0b0", "#4f8fd0", "#f0e442")}}
_SHAPES = "osD^vPX*"
_DASHES = ("-", (0, (5, 1.6)), (0, (1.2, 1.4)), (0, (6, 1.5, 1.2, 1.5)), (0, (9, 2)),
           (0, (3, 3)), (0, (1, 3)), (0, (8, 1.5, 1, 1.5, 1, 1.5)))
_HATCHES = ("", "////", "....", "\\\\\\\\", "xxxx", "----", "||||", "oo")
_OTHER_FONTS = ("Hiragino Sans", "Arial Unicode MS", "Yu Gothic", "Noto Sans CJK JP",
                "Microsoft YaHei", "Geeza Pro", "Segoe UI")     # for titles in other scripts
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)    # it only finds substitutes
_lock = threading.RLock()       # matplotlib's settings belong to the whole program


class _NoChart(Exception):
    """Says why there is nothing to draw."""


@dataclass(frozen=True)
class Mark:
    """Something in a chart that stands for shots, sections or measurements."""

    axes: object
    items: tuple                # ids
    source: str
    start: int                  # frames
    end: int
    box: tuple                  # x0, x1, y0, y1 in the numbers of the axes
    is_dot: bool = False
    is_bar: bool = False        # its whole column stands for it


# -- the outside ----------------------------------------------------------------------


def fonts():
    """The names of the fonts that charts can have."""
    return sorted({font.name for font in font_manager.fontManager.ttflist
                   if not font.name.startswith((".", "cm", "STIX", "DejaVu Sans Display"))},
                  key=str.casefold)


@contextmanager
def _settings(font=""):
    known = {font.name for font in font_manager.fontManager.ttflist}
    with _lock, matplotlib.rc_context({
            "font.family": [name for name in (font, "DejaVu Sans", *_OTHER_FONTS)
                            if name in known],
            "svg.fonttype": "none", "pdf.fonttype": 42,     # text stays text
            "svg.hashsalt": "kinovolume", "axes.unicode_minus": True,
            "path.simplify": True}):
        yield


def figure(spec, tables):
    """The chart that *spec* describes as a matplotlib figure, with its ``marks``."""
    spec = spec if isinstance(spec, dict) else {}
    known = spec.get("kind") in KINDS and spec.get("version", VERSION) == VERSION
    if known:
        spec = complete(spec)
    with _settings(spec.get("font", "")):
        chart = _Chart(spec, tables)
        try:
            if not known:
                raise _NoChart(tr("This chart was made by another version of KinoVolume, which "
                                  "has more kinds of charts than this one"))
            _DRAW[spec["kind"]](chart)
        except (_NoChart, LabError) as reason:
            chart.explain(str(reason))
        chart.finish()
    return chart.figure


def pixels(drawn, width):
    """The figure as an RGBA array that is *width* pixels wide."""
    with _settings(drawn.font):
        drawn.set_dpi(width / drawn.get_figwidth())
        canvas = FigureCanvasAgg(drawn)
        canvas.draw()
        drawn.places = None                 # they may have moved
        return np.asarray(canvas.buffer_rgba()).copy()


def save(drawn, path, dpi=300):
    """Write PNG, SVG or PDF, by the ending of *path*.  The same chart gives the same file."""
    ending = os.path.splitext(path)[1].lower().lstrip(".")
    about = {"png": {"Software": "KinoVolume"}, "svg": {"Creator": "KinoVolume", "Date": None},
             "pdf": {"Creator": "KinoVolume", "Producer": "KinoVolume", "CreationDate": None}}
    if ending not in about:
        raise LabError(tr("Charts are saved as PNG, SVG or PDF"))
    data = io.BytesIO()
    with _settings(drawn.font):
        FigureCanvasAgg(drawn)
        drawn.savefig(data, format=ending, dpi=dpi if ending == "png" else 150,
                      metadata=about[ending])
    partial = path + ".partial"
    try:
        with open(partial, "wb") as file:
            file.write(data.getvalue())
        os.replace(partial, path)
    except OSError as error:
        raise LabError(tr("The chart can't be saved: {value}",
                          value=error.strerror or error)) from None
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def places(drawn):
    """Where the marks are: left, top, right, bottom as parts of the figure, from its top left.

    One row for each mark.  Only right after the figure was drawn, and quick after that.
    """
    known = getattr(drawn, "places", None)
    if known is not None:
        return known
    result = np.zeros((len(drawn.marks), 4))
    boxes = np.array([mark.box for mark in drawn.marks], float).reshape(-1, 4)
    for axes in drawn.axes:
        own = [index for index, mark in enumerate(drawn.marks) if mark.axes is axes]
        if own:
            corners = [axes.transData.transform(boxes[own][:, columns]) / drawn.bbox.size
                       for columns in ((0, 2), (1, 3))]
            low, high = np.minimum(*corners), np.maximum(*corners)
            result[own] = np.column_stack([low[:, 0], 1 - high[:, 1], high[:, 0], 1 - low[:, 1]])
    drawn.places = result
    return result


def mark_at(drawn, x, y):
    """The mark under a point, given as parts of the figure from its top left; or None.

    A bar is hit in its whole column, because that of a short shot can hardly be seen.
    """
    if not drawn.marks:
        return None
    left, top, right, bottom = places(drawn).T
    dots = np.array([mark.is_dot for mark in drawn.marks])
    bars = np.array([mark.is_bar for mark in drawn.marks])
    near = np.zeros(len(dots), bool)
    for axes in drawn.axes:
        around = axes.bbox.transformed(drawn.transFigure.inverted())
        if (around.x0 - _REACH <= x <= around.x1 + _REACH
                and around.y0 - _REACH <= 1 - y <= around.y1 + _REACH):
            near |= np.array([mark.axes is axes for mark in drawn.marks])
    shape = drawn.get_figheight() / drawn.get_figwidth()
    away = np.hypot((left + right) / 2 - x, ((top + bottom) / 2 - y) * shape)
    away[~(dots & near)] = np.inf
    if away.min() < _REACH:
        return drawn.marks[int(away.argmin())]
    hit = near & ~dots & (left <= x) & (x <= right) & (bars | (top <= y) & (y <= bottom))
    return drawn.marks[int(hit.argmax())] if hit.any() else None


# -- what charts share ----------------------------------------------------------------


class _Chart:
    """A figure in the making, and the rows that belong in it."""

    def __init__(self, spec, tables):
        self.spec, self.tables = spec, tables
        look = _LOOKS.get(spec.get("look"), _LOOKS["color"])
        self.paper, self.ink, self.faint = look["paper"], look["ink"], look["faint"]
        self.band, self.map, self.series = look["band"], look["map"], look["series"]
        self.grey = spec.get("look") == "grey"
        if spec.get("palette") in PALETTES and not self.grey:
            self.series = PALETTES[spec["palette"]][1]
        ground = spec.get("ground") or self.paper
        if ground not in (CLEAR, self.paper):
            self.paper = ground
            self.ink = _ink_on(ground)
            self.faint, self.band = (_mixed(ground, self.ink, part) for part in (0.17, 0.08))
        width, height, self.letters = size_of(spec)
        self.gap = self.letters / 8             # everything grows with the letters
        self.line = self.gap * spec.get("lines", 1.0)
        self.figure = Figure(figsize=(width, height), layout="constrained", facecolor=ground)
        self.figure.get_layout_engine().set(w_pad=0.04 * self.gap, h_pad=0.04 * self.gap,
                                            hspace=0.03, wspace=0.03)
        self.figure.marks = []
        self.figure.font = spec.get("font", "")
        self.figure.colors = {}                 # name of what has a colour -> the colour
        self.scaled = []                        # axes with numbers, "x" or "y", if logarithmic
        self.named = set()                      # which of them the researcher named
        self.explained = False
        self.keys = None                        # a legend below: handles, columns, style
        self.title = ""                         # better than that of the kind
        self.notes = []                         # under the chart
        self.unseen = set()                     # sections in it that nobody has confirmed
        self.films = {film["source_id"]: film for film in self.records("films")}

    def records(self, name):
        table = self.tables.get(name)
        return table.records() if table is not None else []

    # .. which films and shots ..

    def sources(self):
        """The films that the chart is about, in the order of the project."""
        wanted = [name for name in self.spec["sources"] if name in self.films] or list(self.films)
        if self.spec["group"]:
            wanted = [name for name in wanted if name in self.group_spans(self.spec["group"])]
        if not wanted:
            raise _NoChart(tr("There is no film to draw a chart of") if not self.films else
                           tr("The chosen group has no sections in these films"))
        return wanted

    def few_sources(self):
        """No more films than can be read, with a note about the others."""
        wanted = self.sources()
        if len(wanted) > ROWS:
            self.notes.append(tr("The first {rows} of {wanted} films", rows=ROWS,
                                 wanted=len(wanted)))
        return wanted[:ROWS]

    def group_spans(self, group_id):
        """Film -> its sections in a group, without overlaps."""
        spans = {}
        for row in self.records("themes"):
            if row["theme_id"] == group_id:
                spans.setdefault(row["source_id"], []).append(
                    (row["start_frame"], row["end_frame"]))
        return {name: merged(parts) for name, parts in spans.items()}

    def groups(self):
        """``(id, name, color, code)`` of each group with sections, in order."""
        found = {}
        for row in self.records("themes"):
            found.setdefault(row["theme_id"], (row["theme"], row["color"], row["code"]))
        return [(group_id, *values) for group_id, values in found.items()]

    def range_of(self, source):
        """The frames of a film that the chart is about."""
        return tuple(self.spec["span"]) if self.spec["span"] else (
            0, self.films[source]["frame_count"])

    def time(self, frame, source):
        return seconds(frame, self.films[source]["fps"])

    def within(self, source, start, end):
        """Whether a section lies wholly in what the chart is about."""
        first, last = self.range_of(source)
        if start < first or end > last:
            return False
        if not self.spec["group"]:
            return True
        return any(a <= start and end <= b
                   for a, b in self.group_spans(self.spec["group"]).get(source, ()))

    def shots(self, sources):
        """The rows of whole shots, by film.  Notes how many are left out, and why."""
        rows = {source: [] for source in sources}
        partial = cut = 0
        spans = self.group_spans(self.spec["group"]) if self.spec["group"] else None
        for row in self.records("shots"):
            source, start, end = row["source_id"], row["start_frame"], row["end_frame"]
            if source not in rows:
                continue
            around = [self.range_of(source)]
            if spans is not None:
                around = common(around, spans.get(source, ()))
            if not common(around, [(start, end)]):
                continue
            if not any(a <= start and end <= b for a, b in around):
                cut += 1
            elif row.get("partial"):
                partial += 1
            else:
                rows[source].append(row)
        if cut:
            self.notes.append(tr("{count} that the section cuts off not counted",
                                 count=_count(cut, 'shot')))
        if partial:
            self.notes.append(tr("{count} not counted: the film wasn't analysed up to where they "
                                 "begin or end", count=_count(partial, 'shot')))
        if not any(rows.values()):
            raise _NoChart(tr("This chart needs shots. Analyse the film to find its cuts, or add "
                              "them by hand") if not partial and not cut else
                           tr("There is no whole shot here"))
        return rows

    # .. drawing ..

    def axes(self, rows=1, columns=1, **values):
        found = self.figure.subplots(rows, columns, squeeze=False, **values)
        for axes in found.flat:
            axes.set_facecolor("none")
            axes.tick_params(colors=self.ink, labelsize=self.letters, width=0.6 * self.line,
                             length=3 * self.gap)
            for name, side in axes.spines.items():
                side.set_visible(name in ("left", "bottom"))
                side.set_color(self.ink)
                side.set_linewidth(0.6 * self.line)
        return found

    def name(self, axes, text, color=None):
        """What a row shows, above it at the left."""
        axes.set_title(_shorter(text, self.columns(self.letters)), loc="left",
                       fontsize=self.letters, color=color or self.ink, pad=4 * self.gap)

    def title_above(self, axes, source, text=""):
        """The film of a row, above the lines of its groups."""
        lanes = len(self.groups_in(source))
        axes.set_title(_shorter(self.films[source]["film_title"], 60) + text, loc="left",
                       fontsize=self.letters, color=self.ink,
                       pad=(4 * self.gap + 0.95 * self.letters * lanes))

    def groups_in(self, source):
        if not self.spec.get("groups"):
            return []
        return [group for group in self.groups() if common(
            self.group_spans(group[0]).get(source, ()), [self.range_of(source)])]

    def label(self, axes, x=None, y=None):
        """Names of the axes.  Of several rows, *y* belongs to all."""
        x, y = self.own_title("x", x), self.own_title("y", y)
        if y is not None and isinstance(axes, np.ndarray):
            if len(axes) > 1:
                self.figure.supylabel(y, fontsize=self.letters, color=self.ink)
                return
            axes = axes[0]
        if x is not None:
            axes.set_xlabel(x, fontsize=self.letters, color=self.ink)
        if y is not None:
            axes.set_ylabel(y, fontsize=self.letters, color=self.ink)

    def own_title(self, axis, title):
        """The name that the researcher gave to an axis, for the first one with a name."""
        own = self.spec.get(f"{axis}_title")
        if title is None or not own or axis in self.named:
            return title
        self.named.add(axis)
        return own

    def across(self, axes, first, last, share=0.9):
        """An axis of time in seconds from the start of the film, *share* of the width long."""
        axes.set_xlim(first, last)
        ticks = _round_times(first, last, max(2, round(
            share * self.figure.get_figwidth() * 72 / (7 * self.letters))))
        axes.xaxis.set_major_locator(FixedLocator(ticks))
        tenths = len(ticks) > 1 and ticks[1] - ticks[0] < 1
        axes.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _clock(value, tenths)))

    def upwards(self, axes, log=False, ticks=5):
        if log:
            axes.set_yscale("log")
            axes.yaxis.set_minor_locator(NullLocator())
            axes.yaxis.set_major_locator(FixedLocator(_round_numbers(*axes.get_ylim())))
        else:
            axes.yaxis.set_major_locator(MaxNLocator(ticks, steps=_STEPS))
        axes.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
        self.scaled.append((axes, "y", log))
        self.grid(axes, "y")

    def grid(self, axes, axis):
        if self.spec.get("grid", True):
            axes.grid(axis=axis, color=self.faint, linewidth=0.5 * self.line)
            axes.set_axisbelow(True)

    def bars(self, axes, boxes, color, **values):
        """Many rectangles ``(x0, x1, y0, y1)`` as one thing, which is a lot faster."""
        corners = [((a, c), (b, c), (b, d), (a, d)) for a, b, c, d in boxes]
        axes.add_collection(PolyCollection(corners, facecolors=color, **{
            "edgecolors": "none", "linewidths": 0, **values}), autolim=False)

    def color_of(self, index, own="", name=""):
        """The researcher's colour, or one of ours; in grey always ours.

        *name*: what has it.  Another colour can be chosen for it, in this chart only.
        """
        if own and not self.grey and not self.spec.get("palette"):
            color = own
        else:
            color = _varied(self.series[index % len(self.series)], index // len(self.series))
        chosen = self.spec.get("colors", {}).get(name)
        if chosen:
            color = _grey(chosen) if self.grey else chosen
        if name:
            self.figure.colors[name] = to_hex(color)
        return color

    def main(self, name="Bars"):
        """The colour of a chart that has only one."""
        found = self.color_of(0, name=name)
        return "#9a9a9a" if self.grey and name == "Bars" and name not in self.spec.get(
            "colors", {}) else found

    def style(self, place, color):
        """How something is filled that must be told apart without colours too."""
        hatch = _HATCHES[place % len(_HATCHES)] if self.grey else ""
        return {"hatch": hatch, "edgecolors": self.paper if hatch else "none", "linewidths": 0}

    def key(self, text, place, color):
        """A patch for the legend."""
        look = self.style(place, color)
        return Patch(facecolor=color, label=_shorter(text, 40), hatch=look["hatch"],
                     edgecolor=look["edgecolors"], linewidth=0)

    def legend(self, axes, handles=None, above=False, **values):
        """In the axes or above them, unless the researcher wants it elsewhere."""
        where = self.spec.get("legend", "auto")
        if where == "none":
            return
        if handles is None:
            handles, _ = axes.get_legend_handles_labels()
        letters = self.letters * 0.9
        style = {"fontsize": letters, "frameon": False, "labelcolor": self.ink,
                 "handlelength": 1.4 if above else 2.4}
        longest = max(len(handle.get_label()) for handle in handles) + 5
        fitting = max(1, min(len(handles), int(0.94 * self.columns(letters) / longest)))
        if where == "right":
            self.figure.legend(handles=handles, loc="outside right upper", **style)
        elif where == "below":
            self.keys = (handles, fitting, style)       # above the notes, which come last
        elif above:
            is_tight = self.spec["limits"] != [None, None]      # numbers can stand at the edge
            axes.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1), ncols=fitting,
                        borderaxespad=1.4 if is_tight else 0.2, columnspacing=1.4, **style)
        else:
            axes.legend(handles=handles, borderaxespad=0.2, **values, **style)

    def mark(self, axes, row, box, item="shot_id", **values):
        self.figure.marks.append(Mark(axes, (row[item],) if row[item] else (), row["source_id"],
                                      row["start_frame"], row["end_frame"], box, **values))

    def lanes(self, axes, source):
        """The groups of a film as thin lines above a chart, each with its letter."""
        if not self.spec.get("groups"):
            return
        first, last = self.range_of(source)
        place, height = 5 * self.gap, self.letters * 0.95
        for index, (group_id, name, color, code) in enumerate(self.groups()):
            spans = common(self.group_spans(group_id).get(source, ()), [(first, last)])
            above = axes.get_xaxis_transform() + ScaledTranslation(
                0, place / 72, self.figure.dpi_scale_trans)
            for start, end in spans:
                axes.plot([self.time(start, source), self.time(end, source)], [1, 1],
                          transform=above, color=self.color_of(index, color, name), clip_on=False,
                          linewidth=2.4 * self.line, solid_capstyle="butt")
            if spans:
                axes.annotate(code or str(index + 1), (1, 1), xycoords="axes fraction",
                              xytext=(3 * self.gap, place), textcoords="offset points",
                              va="center", fontsize=self.letters * 0.8, color=self.ink,
                              annotation_clip=False)
                place += height

    # .. words ..

    def columns(self, letters):
        """How many letters fit side by side."""
        return int(self.figure.get_figwidth() * 72 / (letters * 0.6))

    def count(self, rows, what="shot"):
        """The number of items and where they are from."""
        sources = [source for source in rows if rows[source]]
        total = sum(map(len, rows.values()))
        self.notes.insert(0, f"n = {_count(total, what)}")
        self.where(sources)

    def was_found(self, rows):
        """Remember which of these sections only a program has seen, to say so below."""
        self.unseen.update(row["item_id"] for row in rows if row.get("origin") == "auto")

    def where(self, sources):
        titles = [str(self.films[source]["film_title"]) for source in sources]
        text = titles[0] if len(titles) == 1 else tr("{titles} films", titles=len(titles))
        if len(sources) == 1:
            first, last = self.range_of(sources[0])
            text += (tr(", {clock} to {clock2}", clock=_clock(self.time(first, sources[0])),
                        clock2=_clock(self.time(last, sources[0]))))
        if self.spec["group"]:
            name = next(group[1] for group in self.groups() if group[0] == self.spec["group"])
            text += tr(", in the group “{name}”", name=name)
        self.notes.insert(1 if self.notes and self.notes[0].startswith("n =") else 0, text)

    def explain(self, text):
        """Say in the place of the chart why there is none."""
        self.figure.clear()
        self.figure.marks, self.notes, self.figure.colors = [], [], {}
        self.scaled, self.keys, self.explained = [], None, True
        self.figure.text(0.5, 0.5, textwrap.fill(text, min(52, self.columns(self.letters))),
                         ha="center", va="center", color=self.ink, fontsize=self.letters * 1.15,
                         linespacing=1.5)

    def limit(self):
        """Begin and end the axes of the numbers where the researcher wants."""
        low, high = self.spec.get("limits") or (None, None)
        if low is None and high is None:
            return
        hidden = 0
        for axes, axis, log in self.scaled:
            get, put, side = ((axes.get_ylim, axes.set_ylim, axes.yaxis) if axis == "y" else
                              (axes.get_xlim, axes.set_xlim, axes.xaxis))
            before = get()
            put(None if log and low is not None and low <= 0 else low, high)
            first, last = sorted(get())
            if log:
                side.set_major_locator(FixedLocator(_round_numbers(first, last)))
            for mark in self.figure.marks:
                value = mark.box[3 if axis == "y" else 1]
                if mark.axes is axes and value not in before:       # else it is a whole column
                    hidden += not first <= value <= last
        if hidden:
            self.notes.append(tr("{number} reaching beyond the ends of the axis",
                                 number=number(hidden)))

    def finish(self):
        kind = KINDS.get(self.spec.get("kind"))
        self.limit()
        for axis in "xy":                   # those that had no name before
            own = self.spec.get(f"{axis}_title")
            if own and axis not in self.named and not self.explained:
                if axis == "x":
                    self.label(self.figure.axes[-1], x="")
                else:
                    self.figure.supylabel(own, fontsize=self.letters, color=self.ink)
        self.figure.usual_title = self.title or (kind.title if kind else "")
        title = str(self.spec.get("title") or "") or self.figure.usual_title
        if title and self.spec.get("headed", True):
            size = self.letters * 1.3
            self.figure.suptitle(textwrap.fill(title, self.columns(size)), x=0.01, ha="left",
                                 fontsize=size, fontweight="bold", color=self.ink)
        size = self.letters * 0.85
        if self.unseen and not self.explained:
            self.notes.append(counted(
                len(self.unseen), "1 section was found automatically and isn't confirmed",
                "{n} sections were found automatically and aren't confirmed"))
        lines = [". ".join(self.notes) + "."] if self.notes and self.spec.get("below", True) else []
        if not self.explained:
            lines += filter(None, str(self.spec.get("note") or "").splitlines())
        text = "\n".join(textwrap.fill(line, self.columns(size)) for line in lines)
        if self.keys:                       # empty lines keep the place of the legend
            handles, columns, style = self.keys
            rows = math.ceil(len(handles) / columns)
            tall = (text.count("\n") + 1) * 1.45 * size + 4 * self.gap if text else 0
            self.figure.legend(handles=handles, loc="lower left", ncols=columns, **style,
                               bbox_to_anchor=(0, tall / 72 / self.figure.get_figheight()))
            text = "\n" * (math.ceil(rows * 1.6 * style["fontsize"] / (1.4 * size)) + 1) + (
                text or " ")
        if text:
            self.figure.supxlabel(text, x=0.01, ha="left", fontsize=size, color=self.ink,
                                  linespacing=1.4)


def _mixed(first, second, part):
    """A colour between two: *part* of the second."""
    return to_hex(np.array(to_rgb(first)) * (1 - part) + np.array(to_rgb(second)) * part)


def _light(color):
    """How light a colour looks, 0 to 1."""
    return float(np.dot(to_rgb(color), (0.299, 0.587, 0.114)))


def _grey(color):
    return to_hex((_light(color),) * 3)


def _ink_on(color):
    """Letters that can be read on a colour."""
    return "#1a1a1a" if _light(color) > 0.55 else "#f2f2f2"


def _varied(color, turn):
    """The same colours again, but lighter or darker, when there are more things than colours."""
    if not turn:
        return color
    lighter = turn % 2 or _light(color) < 0.15
    return _mixed(color, "#ffffff" if lighter else "#000000", min(0.2 + 0.2 * turn, 0.7))


_THINGS = {"shot": ("shot", "shots"), "section": ("section", "sections"),
           "mark": ("mark", "marks"), "film": ("film", "films")}


def _count(count, what):
    return f"{number(count)} " + counted(count, *_THINGS[what])


def _shorter(text, room):
    text = str(text)
    return text if len(text) <= room else text[:max(1, room - 1)] + "…"


def _clock(value, tenths=False):
    whole = round(value * 10) if tenths else round(value) * 10
    minutes, rest = divmod(whole, 600)
    text = f"{minutes // 60}:{minutes % 60:02d}:{rest // 10:02d}"
    return f"{text}.{rest % 10}" if tenths else text


def _round_times(first, last, most):
    length = last - first
    step = next((step for step in (0.1, 0.2, 0.5, *_TICKS) if length / step <= most), None)
    step = step or 3600 * math.ceil(length / 3600 / most)
    return [index * step for index in range(math.ceil(first / step - 1e-9),
                                            math.floor(last / step + 1e-9) + 1)]


def _round_numbers(low, high):
    """1, 2, 5, 10, 20 … for a logarithmic axis."""
    return [factor * 10.0 ** power for power in range(math.floor(math.log10(low)),
                                                      math.ceil(math.log10(high)) + 1)
            for factor in (1, 2, 5) if low <= factor * 10.0 ** power <= high]


def _tick(value):
    return f"{value:.6g}".replace("-", "−")


# -- the charts -------------------------------------------------------------------------


def _shot_lengths(chart):
    spec = chart.spec
    sources = chart.few_sources()
    rows = chart.shots(sources)
    sources = [source for source in sources if rows[source]]
    by_time = spec["x"] == "time"
    if not by_time:
        spec["groups"] = False              # they are stretches of time
    found = chart.axes(len(sources), 1, sharex=False, sharey=True)[:, 0]
    top = max(row["duration_s"] for source in sources for row in rows[source])
    low = min(row["duration_s"] for source in sources for row in rows[source])
    for axes, source in zip(found, sources):
        shots = rows[source]
        lengths = np.array([row["duration_s"] for row in shots])
        edges = ([(row["start_s"], row["end_s"]) for row in shots] if by_time else
                 [(row["number"] - 0.45, row["number"] + 0.45) for row in shots])
        middles = np.array([(a + b) / 2 for a, b in edges])
        base = low / 2 if spec["log"] else 0
        room = chart.figure.get_figwidth() * 60 / len(shots)        # points for each bar
        chart.bars(axes, [(a, b, base, length) for (a, b), length in zip(edges, lengths)],
                   chart.main(), alpha=0.8,
                   **({"edgecolors": chart.paper, "linewidths": 0.4 * chart.line}
                      if room > 2 * chart.line else {}))
        for row, (a, b), length in zip(shots, edges, lengths):
            chart.mark(axes, row, (a, b, base, length), is_bar=True)
        # Some room for the names of the lines
        axes.set_ylim(base, top * (1.22 if (spec["window"] or spec["degree"]) and not spec["log"]
                                   else 1.05))
        if by_time:
            chart.across(axes, *(chart.time(frame, source) for frame in chart.range_of(source)))
        else:
            axes.set_xlim(edges[0][0] - 0.5, edges[-1][1] + 0.5)
            axes.xaxis.set_major_locator(MaxNLocator(8, steps=_STEPS, integer=True))
        if spec["window"] and len(shots) > 2:
            axes.plot(middles, stats.moving_average(lengths, spec["window"]), color=chart.ink,
                      linewidth=1.2 * chart.line, label=tr("Average of {spec} shots",
                                                           spec=spec['window']))
        text = ""
        if spec["degree"] and len(shots) > spec["degree"] + 1:
            line = stats.trend(middles, lengths, spec["degree"])
            places = np.linspace(middles[0], middles[-1], 200)
            values = line(places)
            trend_color = chart.color_of(1, name="Trend") if not chart.grey else chart.ink
            axes.plot(places, np.where(values > base, values, np.nan),
                      color=trend_color, linewidth=1.6 * chart.line, linestyle=_DASHES[1],
                      label=tr("Trend of degree {spec}", spec=spec['degree']))
            text = tr("   trend R² {number}", number=number(line.fit, 2))
        about = stats.describe(lengths)
        chart.upwards(axes, spec["log"], 5 if len(sources) < 4 else 3)
        if by_time:
            chart.lanes(axes, source)
        chart.title_above(axes, source,
                          tr("   ASL {number} s, MSL {number2} s{words}",
                             number=number(about.asl, 3), number2=number(about.msl, 3), words=text))
    chart.label(found[-1], tr("Time in the film") if by_time else tr("Number of the shot"))
    chart.label(found, y=tr("Length of the shot (s)"))
    if found[0].get_legend_handles_labels()[0]:
        chart.legend(found[0], loc="upper right", ncols=2)
    chart.count(rows)


def _lengths(chart):
    """How often each length occurs, and below it a box for each film."""
    spec = chart.spec
    sources = chart.few_sources()
    rows = chart.shots(sources)
    sources = [source for source in sources if rows[source]]
    every = [row for source in sources for row in rows[source]]
    lengths = np.array([row["duration_s"] for row in every])
    share = 0.8 + 0.45 * len(sources)
    above, below = chart.axes(2, 1, sharex=True, height_ratios=(3.2, share))[:, 0]
    values = np.log10(lengths) if spec["log"] else lengths
    low, high = (values.min(), values.max()) if spec["log"] else (0.0, values.max())
    bins = spec["bins"] or min(60, max(5, len(np.histogram_bin_edges(
        values, "auto", (low, max(high, low + 1e-6)))) - 1))
    edges = np.linspace(low, high if high > low else low + 1, bins + 1)
    counts, _ = np.histogram(values, edges)
    places = 10 ** edges if spec["log"] else edges
    chart.bars(above, [(a, b, 0, n) for a, b, n in zip(places, places[1:], counts) if n],
               chart.main(), edgecolors=chart.paper,
               linewidths=0.5 * chart.line)
    which = np.clip(np.searchsorted(edges, values, "right") - 1, 0, bins - 1)
    for index in np.unique(which):
        inside = [row for row, place in zip(every, which) if place == index]
        first = inside[0]
        chart.figure.marks.append(Mark(
            above, tuple(row["shot_id"] for row in inside), first["source_id"],
            first["start_frame"], first["end_frame"],
            (places[index], places[index + 1], 0, counts[index]), is_bar=True))
    about = stats.describe(lengths)
    for value, title, dash in ((about.asl, tr("ASL"), _DASHES[0]), (about.msl, "MSL", _DASHES[1])):
        above.axvline(value, color=chart.ink, linewidth=1.1 * chart.line, linestyle=dash,
                      label=f"{title} {number(value, 3)} s")
    above.set_ylim(0, counts.max() * 1.08)
    if spec["log"]:
        above.set_xscale("log")
        above.xaxis.set_minor_locator(NullLocator())
        above.xaxis.set_major_locator(FixedLocator(_round_numbers(places[0], places[-1])))
        above.set_xlim(places[0], places[-1])
    else:
        above.set_xlim(0, places[-1] * 1.01)
        above.xaxis.set_major_locator(MaxNLocator(8, steps=_STEPS))
    above.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
    chart.upwards(above)
    above.yaxis.set_major_locator(MaxNLocator(5, steps=_STEPS, integer=True))
    above.tick_params(labelbottom=False)
    chart.legend(above, loc="upper right")
    for place, source in enumerate(sources):
        _box(chart, below, place, rows[source])
    below.set_ylim(len(sources) - 0.45, -0.55)
    below.set_yticks(range(len(sources)), [_shorter(chart.films[source]["film_title"], 22)
                                           for source in sources])
    below.spines["left"].set_visible(False)
    below.tick_params(axis="y", length=0)
    chart.label(above, y=tr("Shots"))
    chart.label(below, tr("Length of the shot (s)"))
    chart.notes.append(tr("Box: the middle half and the median; lines reach to the last shot "
                          "within 1.5 box lengths, dots lie beyond"))
    chart.count(rows)


def _box(chart, axes, place, rows):
    values = np.array([row["duration_s"] for row in rows])
    low, middle, high = np.percentile(values, (25, 50, 75))
    reach = _BOX * (high - low)
    inside = values[(values >= low - reach) & (values <= high + reach)]
    line = {"color": chart.ink, "linewidth": 0.9 * chart.line}
    axes.plot([inside.min(), low], [place, place], **line)
    axes.plot([high, inside.max()], [place, place], **line)
    chart.bars(axes, [(low, high, place - 0.26, place + 0.26)], chart.band,
               edgecolors=chart.ink, linewidths=0.8 * chart.line)
    axes.plot([middle, middle], [place - 0.26, place + 0.26], color=chart.ink,
              linewidth=2 * chart.line)
    beyond = [row for row, value in zip(rows, values)
              if not low - reach <= value <= high + reach]
    axes.plot([row["duration_s"] for row in beyond], [place] * len(beyond), "o",
              color=chart.main("Dots"), markersize=2.6 * chart.line, markeredgewidth=0, alpha=0.8,
              clip_on=False)
    for row in beyond:
        chart.mark(axes, row, (row["duration_s"],) * 2 + (place, place), is_dot=True)


def _groups(chart):
    spec, name = chart.spec, chart.spec["y"]
    groups = chart.groups()
    if not groups:
        raise _NoChart(tr("This chart needs groups. Choose shots or sections and put them in a "
                          "group with the panel on the right"))
    if len(groups) > ROWS:
        chart.notes.append(tr("The first {rows} of {groups} groups", rows=ROWS, groups=len(groups)))
    groups = groups[:ROWS]
    sources = chart.sources()
    is_shots = spec["of"] == "shots"
    item = "shot_id" if is_shots else "item_id"
    if is_shots:
        table = chart.shots(sources)
        rows = [row for source in sources for row in table[source]]
    else:
        rows = [row for row in chart.records("themes") if row["source_id"] in sources
                and chart.within(row["source_id"], row["start_frame"], row["end_frame"])]
    if rows and name not in rows[0]:
        raise _NoChart(tr("“{measure_title}” isn't known for these. Analyse the films first",
                          measure_title=measure_title(name)))
    axes = chart.axes()[0, 0]
    ticks, used, every = [], {}, []
    for place, (group_id, title, color, code) in enumerate(groups):
        spans = chart.group_spans(group_id)
        own = [row for row in rows if (
            any(a <= row["start_frame"] and row["end_frame"] <= b
                for a, b in spans.get(row["source_id"], ())) if is_shots
            else row["theme_id"] == group_id)]
        own = [row for row in own if is_number(row[name])
               and (row[name] > 0 or not spec["log"])]
        films = len({row["source_id"] for row in own})
        ticks.append(f"{textwrap.fill(f'{code}  {title}'.strip(), 18)}\n"
                     f"n = {number(len(own))}" + (tr(", {films} films",
                                                     films=films) if films > 1 else ""))
        for row in own:
            used.setdefault(row["source_id"], []).append(row)
        if not own:
            continue
        values = np.array([float(row[name]) for row in own])
        every.append((place, own, values, chart.color_of(place, color, title)))
    if not every:
        raise _NoChart(tr("The groups have no whole shot with this measure. Choose “The sections "
                          "themselves”, or analyse the films") if is_shots else
                       tr("This measure isn't known for the sections of the groups"))
    low = min(values.min() for _, _, values, _ in every)
    high = max(values.max() for _, _, values, _ in every)
    for place, own, values, color in every:
        axes.plot(places := place + _swarm(values, low, high, spec["log"]), values,
                  _SHAPES[place % len(_SHAPES)], color=color, markersize=3.6 * chart.line,
                  markeredgecolor=chart.paper, markeredgewidth=0.3 * chart.line, alpha=0.85)
        for row, x, value in zip(own, places, values):
            chart.mark(axes, row, (x, x, value, value), item, is_dot=True)
        middle = float(np.median(values))
        axes.plot([place - 0.36, place + 0.36], [middle, middle], color=chart.ink,
                  linewidth=2 * chart.line, solid_capstyle="butt", zorder=1.5)
        axes.annotate(number(middle, 3), (place + 0.38, middle), va="center",
                      fontsize=chart.letters * 0.9, color=chart.ink)
    room = (high - low or abs(high) or 1) * 0.06
    axes.set_ylim(*((low / 1.15, high * 1.15) if spec["log"] else (
        max(0, low - room) if low >= 0 else low - room, high + room)))
    axes.set_xlim(-0.6, len(groups) - 0.25)
    axes.set_xticks(range(len(groups)), ticks)
    axes.tick_params(axis="x", length=0)
    chart.upwards(axes, spec["log"])
    chart.label(axes, y=tr("Length of the shot (s)") if is_shots and name == "duration_s"
                else measure_title(name))
    chart.notes.append(
        tr("A dot is a shot that lies wholly in the group; the line and number are the median")
        if is_shots else tr("A dot is a section; the line and number are the median"))
    chart.count(used, "shot" if is_shots else "section")


def _swarm(values, low, high, log=False):
    """How far each dot moves aside, so that equal values lie next to each other."""
    if log:
        values, low, high = np.log(values), math.log(low), math.log(high)
    rows = np.zeros(len(values), int) if high <= low else (
        (values - low) / (high - low) * _SWARM).astype(int)
    result = np.zeros(len(values))
    most = max(np.bincount(rows).max(), 1)
    step = min(0.05, 0.6 / most)
    for row in np.unique(rows):
        here = np.flatnonzero(rows == row)
        offsets = (np.arange(len(here)) - (len(here) - 1) / 2) * step
        result[here] = offsets
    return result


def _curve(chart, source, name):
    """``(places in seconds, values)`` of a feature inside the range."""
    first, last = (chart.time(frame, source) for frame in chart.range_of(source))
    rows = [row for row in chart.series_rows.get(source, ()) if first <= row["time_s"] < last]
    values = np.array([row[name] if is_number(row.get(name)) else np.nan for row in rows])
    return np.array([row["time_s"] for row in rows]), values.astype(float)


def _by_source(chart):
    found = {}
    for row in chart.records("timeseries"):
        found.setdefault(row["source_id"], []).append(row)
    chart.series_rows = found


def _bands(chart, sources):
    """The shots of each film for orientation; that they are partial doesn't matter here."""
    rows = {source: [] for source in sources}
    for row in chart.records("shots"):
        if row["source_id"] in rows and common([chart.range_of(row["source_id"])],
                                               [(row["start_frame"], row["end_frame"])]):
            rows[row["source_id"]].append(row)
    return rows


def _feature(chart):
    name = chart.spec["feature"]
    feature = MEASURES.get(name)
    if feature is None:
        raise _NoChart(tr("There is no measure called “{name}”", name=name))
    chart.title = tr("{label} over time", label=feature.label)
    _by_source(chart)
    curves = {source: _curve(chart, source, name) for source in chart.few_sources()}
    curves = {source: curve for source, curve in curves.items() if np.isfinite(curve[1]).any()}
    if not curves:
        raise _NoChart(
            _not_heard() if name in HEARD else
            tr("“{label}” isn't known yet. Analyse the film first", label=feature.label) +
            (tr(", with movement") if name == "motion" else ""))
    shots = _bands(chart, curves)
    found = chart.axes(len(curves), 1, sharey=True)[:, 0]
    every = np.concatenate([values for _, values in curves.values()])
    low, high = np.nanmin(every), np.nanmax(every)
    log = feature.unit == "Hz"                  # an octave is the same step everywhere
    if feature.unit not in ("a*", "b*", "LUFS", "Hz"):
        low = 0.0
    room = (high - low or 1) * 0.05
    for axes, (source, (places, values)) in zip(found, curves.items()):
        if log:
            axes.set_ylim(low / 1.1, high * 1.1)
        else:
            axes.set_ylim(low - room if low < 0 else low, high + room)
        bottom, top = axes.get_ylim()
        if chart.spec["bands"]:
            chart.bars(axes, [(row["start_s"], row["end_s"], bottom, top)
                              for row in shots[source][::2]], chart.band, zorder=0)
        for row in shots[source]:
            chart.mark(axes, row, (row["start_s"], row["end_s"], bottom, top), is_bar=True)
        axes.plot(places, values, color=chart.main("Curve"), linewidth=0.9 * chart.line)
        if low < 0 < high:
            axes.axhline(0, color=chart.ink, linewidth=0.5 * chart.line)
        chart.across(axes, *(chart.time(frame, source) for frame in chart.range_of(source)))
        chart.upwards(axes, log, ticks=5 if len(curves) < 4 else 3)
        chart.lanes(axes, source)
        chart.title_above(axes, source)
    chart.label(found[-1], tr("Time in the film"))
    chart.label(found, y=measure_title(name))
    step = _step_of(curves)
    if step:
        chart.notes.append(tr("Each value is the average of {number} s", number=number(step, 2)))
    if chart.spec["bands"] and any(shots.values()):
        chart.notes.append(tr("Every second shot is shaded"))
    if any(shots.values()):
        chart.count(shots)
    else:
        chart.where(list(curves))


def _not_heard():
    return tr("Nobody has listened to the film yet: “Analyse”, “Loudness and pitch”")


_SHARPEST = 1600                # columns of the picture of the tones


def _tones(chart):
    """The strength of each semitone through time, and how loud all of them are together."""
    sounds = chart.tables.get("tones") or {}
    sources = [source for source in chart.few_sources() if source in sounds]
    if not sources:
        raise _NoChart(_not_heard())
    shots = _bands(chart, sources)
    loud = chart.spec["loudness"]
    found = chart.axes((1 + loud) * len(sources), 1,
                       gridspec_kw={"height_ratios": [4, 1][:1 + loud] * len(sources)})[:, 0]
    for place, source in enumerate(sources):
        axes, *below = found[(1 + loud) * place:(1 + loud) * (place + 1)]
        first, last = chart.range_of(source)
        start, end = (chart.time(frame, source) for frame in (first, last))
        sound = sounds[source]
        axes.imshow(picture(sound.tones, first, last, _SHARPEST), cmap=chart.map, vmin=0, vmax=1,
                    aspect="auto", interpolation="bilinear" if last - first < 400 else "none",
                    extent=(start, end, -0.5, TONES - 0.5), zorder=0)
        for row in shots[source]:
            chart.mark(axes, row, (row["start_s"], row["end_s"], -0.5, TONES - 0.5), is_bar=True)
            if chart.spec["cuts"] and start < row["start_s"] < end:
                for each in (axes, *below):
                    each.axvline(row["start_s"], color=chart.ink, linewidth=0.4 * chart.line)
        for each in (axes, *below):
            chart.across(each, start, end)
        if chart.spec["pitch"]:
            places, values = _sound_curve(chart, source, sound.values["pitch"], 400)
            for size, color in ((7, chart.paper), (3.2, chart.main("Curve"))):
                axes.plot(places, tone_of(values), ".", color=color, markeredgewidth=0,
                          markersize=size * chart.line)
        for each in below:
            places, values = _sound_curve(chart, source, sound.values["loudness"], 800)
            each.fill_between(places, _QUIET, np.maximum(values, _QUIET), linewidth=0,
                              color=chart.main("Curve"))
            each.set_ylim(_QUIET, 0)
            each.yaxis.set_major_locator(FixedLocator([_QUIET, _QUIET / 2, 0]))
            axes.tick_params(labelbottom=False)
            axes.spines["bottom"].set_visible(False)
        axes.set_ylim(-0.5, TONES - 0.5)
        steps = _OCTAVES if len(sources) < 3 else _OCTAVES[::2]
        axes.yaxis.set_major_locator(FixedLocator([float(tone_of(hertz)) for hertz in steps]))
        axes.yaxis.set_major_formatter(FuncFormatter(
            lambda _, place, steps=steps: number(steps[place or 0], 0)))
        chart.lanes(axes, source)
        chart.title_above(axes, source)
    chart.label(found[-1], tr("Time in the film"))
    for axes, name in zip(found, (tr("Hz"), "LUFS")[:1 + loud] * len(sources)):
        chart.label(axes, y=name)
    chart.figure.align_ylabels(found)
    chart.notes.append(tr("One row for each semitone; the colour is its strength, over {reach} "
                          "decibels", reach=round(REACH)))
    if chart.spec["pitch"]:
        chart.notes.append(tr("The dots are the pitch of the clearest tone"))
    if any(shots.values()):
        chart.count(shots)
    else:
        chart.where(sources)


_OCTAVES = (100, 200, 400, 800, 1600, 3200, 6400)
_QUIET = -60                    # LUFS at the bottom of the loudness


def _sound_curve(chart, source, values, columns):
    """The times and means of so many equal parts of the film, NaN where nothing is known."""
    first, last = chart.range_of(source)
    edges = np.linspace(first, last, min(columns, last - first) + 1).astype(int)
    part = np.asarray(values[first:last], float)
    known = np.isfinite(part)
    sums, counts = (np.add.reduceat(data, edges[:-1] - first)
                    for data in (np.where(known, part, 0), known.astype(int)))
    middles = [chart.time(frame, source) for frame in (edges[:-1] + edges[1:]) / 2]
    return middles, np.divide(sums, counts, out=np.full(len(sums), np.nan), where=counts > 0)


def _step_of(curves):
    return next((float(places[1] - places[0]) for places, _ in curves.values()
                 if len(places) > 1), None)


_LAB = ("lightness", "green_red", "blue_yellow")


def lab_to_rgb(colors):
    """CIELAB (D65) to sRGB, 0 to 1."""
    light, a, b = np.asarray(colors, float).T
    fy = (light + 16) / 116
    cubes = np.stack([fy + a / 500, fy, fy - b / 200])
    xyz = np.where(cubes > 6 / 29, cubes ** 3, 3 * (6 / 29) ** 2 * (cubes - 4 / 29))
    xyz *= np.array([[0.95047], [1.0], [1.08883]])
    linear = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560],
                       [0.0556434, -0.2040259, 1.0572252]]) @ xyz
    linear = np.clip(linear, 0, 1)
    return np.where(linear <= 0.0031308, 12.92 * linear,
                    1.055 * linear ** (1 / 2.4) - 0.055).T


def _ribbon(chart):
    by_shot = chart.spec["by"] == "shot"
    sources = chart.few_sources()
    _by_source(chart)
    shots = _bands(chart, sources)
    strips = {}
    for source in sources:
        if by_shot:
            known = [row for row in shots[source] if all(is_number(row.get(n)) for n in _LAB)]
            if known:
                strips[source] = ([(row["start_s"], row["end_s"]) for row in known],
                                  lab_to_rgb([[row[n] for n in _LAB] for row in known]))
            continue
        curves = [_curve(chart, source, name) for name in _LAB]
        places = curves[0][0]
        values = np.stack([values for _, values in curves], axis=1)
        whole = np.isfinite(values).all(axis=1)
        if whole.any():
            step = places[1] - places[0] if len(places) > 1 else chart.time(1, source)
            last = chart.time(chart.range_of(source)[1], source)
            strips[source] = ([(place, min(place + step, last)) for place in places[whole]],
                              lab_to_rgb(values[whole]))
    if not strips:
        raise _NoChart(tr("The colours aren't known yet. Analyse the film first"))
    found = chart.axes(len(strips), 1)[:, 0]
    for axes, (source, (edges, colors)) in zip(found, strips.items()):
        first, last = (chart.time(frame, source) for frame in chart.range_of(source))
        if chart.grey:
            colors = np.repeat((colors @ [0.299, 0.587, 0.114])[:, None], 3, axis=1)
        chart.bars(axes, [(a, b, 0, 1) for a, b in edges], np.clip(colors, 0, 1),
                   edgecolors="face", linewidths=0.2, antialiaseds=False)
        cuts = [row["start_s"] for row in shots[source] if row["start_s"] > first]
        if cuts:
            axes.vlines(cuts, -0.16, -0.05, color=chart.ink, linewidth=0.4 * chart.line)
        for row in shots[source]:
            chart.mark(axes, row, (row["start_s"], row["end_s"], 0, 1), is_bar=True)
        chart.across(axes, first, last)
        axes.set_ylim(-0.2 if cuts else 0, 1)
        axes.set_yticks([])
        axes.spines["left"].set_visible(False)
        chart.name(axes, chart.films[source]["film_title"])
    chart.label(found[-1], tr("Time in the film"))
    chart.notes.append(tr("Average colour of the whole picture, which is duller than the colours "
                          "in it")
                       + (tr("; in grey") if chart.grey else "")
                       + (tr(". Lines below: cuts") if any(shots.values()) else ""))
    chart.count(shots) if any(shots.values()) else chart.where(list(strips))


def _words(chart):
    """``(id, name, color)`` of the categories of the chosen track, or of the groups."""
    track, book = chart.spec["track"], chart.records("codebook")
    if track == GROUPS:
        return tr("Groups"), [
            (row["id"], f"{row['code'] or ''}  {row['name']}".strip(), row["color"])
                          for row in book if row["kind"] == "group"]
    tracks = [row["id"] for row in book if row["kind"] == "track"]
    with_words = [row["track_id"] for row in book if row["kind"] == "category"]
    if track not in tracks:
        used = [row["track_id"] for row in chart.records("observations") if row["category_id"]]
        track = next((entry for entry in tracks if entry in used), next(iter(with_words), None))
    name = next((row["name"] for row in book if row["id"] == track), "")
    return name, [(row["id"], row["name"], row["color"]) for row in book
                  if row["kind"] == "category" and row["track_id"] == track]


def _sections(chart, words):
    """Film -> word -> rows, inside the range; and what of each track is coded at all."""
    ids = {word for word, _, _ in words}
    grouped = chart.spec.get("track") == GROUPS
    result = {}
    for row in chart.records("themes" if grouped else "observations"):
        word = row["theme_id"] if grouped else row["category_id"]
        if word in ids and row["source_id"] in chart.films:
            result.setdefault(row["source_id"], {}).setdefault(word, []).append(row)
    return result


def _categories(chart):
    track, words = _words(chart)
    if not words:
        raise _NoChart(tr("This chart needs a track with words, and sections that have one. Make a "
                          "track on the left, and code shots with the keys of its words"))
    sections = _sections(chart, words)
    sources = [source for source in chart.few_sources() if source in sections and any(
        common(_spans(rows), _range(chart, source)) for rows in sections[source].values())]
    if not sources:
        raise _NoChart(tr("Nothing here has a word of “{track}” yet",
                          track=track) if chart.spec["track"] != GROUPS else
                       tr("No group has a section here"))
    found = chart.axes(len(sources), 2, width_ratios=(3, 1), sharey=True)
    total, rows = 0, {}
    for (left, right), source in zip(found, sources):
        around = _range(chart, source)
        whole = covered(around)
        fps = chart.films[source]["fps"]
        for place, (word, title, own) in enumerate(words):
            color = chart.color_of(place, own, title)
            here = sections[source].get(word, [])
            parts = common(_spans(here), around)
            style = chart.style(place, color)
            chart.bars(left, [(seconds(a, fps), seconds(b, fps), place - 0.36, place + 0.36)
                              for a, b in parts], color, **style)
            for row in here:
                if common([(row["start_frame"], row["end_frame"])], around):
                    chart.mark(left, row, (row["start_s"], row["end_s"], place - 0.36,
                                           place + 0.36), "item_id")
                    rows.setdefault(source, []).append(row)
            time = seconds(covered(parts), fps)
            total = max(total, time)
            chart.bars(right, [(0, time, place - 0.36, place + 0.36)], color, **style)
            right.annotate(f"{number(time, 3)} s, {number(percent(covered(parts), whole), 2)} %",
                           (time, place), xytext=(2 * chart.gap, 0), textcoords="offset points",
                           va="center", fontsize=chart.letters * 0.8, color=chart.ink)
        chart.across(left, *(chart.time(frame, source) for frame in chart.range_of(source)), 0.55)
        left.set_ylim(len(words) - 0.45, -0.55)
        left.set_yticks(range(len(words)), [_shorter(name, 20) for _, name, _ in words])
        left.tick_params(axis="y", length=0)
        right.tick_params(axis="y", length=0, labelleft=False)
        chart.grid(left, "x")
        chart.name(left, chart.films[source]["film_title"])
    is_small = chart.spec["size"] == "column"
    for _, right in found:
        right.set_xlim(0, total * 1.9)
        right.xaxis.set_major_locator(MaxNLocator(2 if is_small else 3, steps=_STEPS))
        right.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
    chart.label(found[-1, 0], tr("Time in the film"))
    chart.label(found[-1, 1], tr("Total (s)"))
    chart.notes.append((track if chart.spec["track"] == GROUPS
                        else tr("Track “{track}”", track=track))
                       + tr(". Time in several sections of one word counts once; % of the time "
                            "that is drawn"))
    chart.count(rows, "section")
    chart.was_found(row for here in rows.values() for row in here)


def _spans(rows):
    return [(row["start_frame"], row["end_frame"]) for row in rows]


def _range(chart, source):
    """The time of a film that counts: its range, and in that the group."""
    here = [chart.range_of(source)]
    if chart.spec["group"]:
        here = common(here, chart.group_spans(chart.spec["group"]).get(source, ()))
    return here


def _together(chart):
    """How long two words apply at once.  Rows and columns are the words of all tracks."""
    book = chart.records("codebook")
    words = [(row["id"], row["name"], row["track_id"], row["track"]) for row in book
             if row["kind"] == "category"]
    sources = chart.sources()
    spans = {}
    for row in chart.records("observations"):
        if row["category_id"] and row["source_id"] in sources:
            spans.setdefault(row["category_id"], {}).setdefault(row["source_id"], []).append(
                (row["start_frame"], row["end_frame"]))
            if common([(row["start_frame"], row["end_frame"])], _range(chart, row["source_id"])):
                chart.was_found([row])
    words = [word for word in words if word[0] in spans]
    if len(words) < 2:
        raise _NoChart(tr("This chart needs sections with at least two different words, best in "
                          "two tracks, for example the scale of the shot and the place"))

    def shared(first, second):
        total = 0.0
        for source in sources:
            both = common(spans[first].get(source, ()), spans[second].get(source, ()))
            total += seconds(covered(common(both, _range(chart, source))),
                             chart.films[source]["fps"])
        return total
    times = np.array([[shared(one[0], two[0]) for two in words] for one in words])
    own = times.diagonal().copy()
    if not own.any():
        raise _NoChart(tr("No word occurs in this section"))
    cells = times
    if chart.spec["value"] == "percent":
        cells = np.divide(100 * times, own[:, None], out=np.full_like(times, np.nan),
                          where=own[:, None] > 0)
    apart = ~np.eye(len(words), dtype=bool)
    top = max(np.nanmax(cells[apart]), 1e-9)
    axes = chart.axes()[0, 0]
    shown = np.where(apart, cells, np.nan)
    colors = matplotlib.colormaps[chart.map].with_extremes(bad=chart.band)
    image = axes.imshow(shown, cmap=colors, norm=Normalize(0, top), aspect="auto",
                        interpolation="nearest")
    small = chart.letters * min(1, 9 / len(words) + 0.25)
    for i in range(len(words)):
        for j in range(len(words)):
            value = own[i] if i == j else cells[i, j]
            if not np.isfinite(value):
                continue
            text = f"{number(float(value), 3)} s" if i == j else "0" if value == 0 else (
                number(float(value), 2))
            back = to_rgb(chart.band) if i == j else colors(value / top)[:3]
            axes.text(j, i, text, ha="center", va="center", fontsize=small,
                      color="#101010" if colorsys.rgb_to_hls(*back)[1] > 0.5 else "#ffffff")
    names = [f"{_shorter(track, 14)}: {_shorter(name, 16)}" for _, name, _, track in words]
    axes.set_yticks(range(len(words)), names)
    axes.set_xticks(range(len(words)), names, rotation=35, ha="right", rotation_mode="anchor")
    axes.tick_params(length=0)
    for side in axes.spines.values():
        side.set_visible(False)
    bar = chart.figure.colorbar(image, ax=axes, shrink=0.8, pad=0.02)
    percents = chart.spec["value"] == "percent"
    bar.set_label(tr("% of the time of the row") if percents else tr("Seconds together"),
                  fontsize=chart.letters, color=chart.ink)
    bar.ax.tick_params(colors=chart.ink, labelsize=chart.letters * 0.9)
    bar.outline.set_visible(False)
    chart.notes.append(tr("On the diagonal: the total time of the word. ")
                       + (tr("Read along the row: of the time of this word, how much also has the "
                             "word of the "
                             "column") if percents else tr("Elsewhere: the time in both")))
    chart.count({source: [span for word in spans.values() for span in common(
        word.get(source, ()), _range(chart, source))] for source in sources}, "section")


def _scatter(chart):
    spec = chart.spec
    sources = chart.sources()
    partial = {row["shot_id"] for row in chart.records("shots") if row.get("partial")}
    rows, left_out = {}, 0
    table = chart.tables.get("matrix")
    columns = table.columns if table is not None else ()
    for name in (spec["x"], spec["y"]):
        if name not in columns:
            raise _NoChart(tr("“{measure_title}” isn't known yet. Analyse the films first",
                              measure_title=measure_title(name)) +
                           (tr(", with movement") if name == "motion" else ""))
    for row in chart.records("matrix"):
        if row["source_id"] not in sources:
            continue
        fps = chart.films[row["source_id"]]["fps"]
        start = round(row["start_s"] * _exact(fps))
        row |= {"start_frame": start, "end_frame": start + round(row["duration_s"] * _exact(fps))}
        if not chart.within(row["source_id"], row["start_frame"], row["end_frame"]):
            continue
        x, y = row[spec["x"]], row[spec["y"]]
        if not (is_number(x) and is_number(y)) or spec["log"] and x <= 0 or (
                row["unit_id"] in partial and "duration_s" in (spec["x"], spec["y"])):
            left_out += 1
            continue
        rows.setdefault(row["source_id"], []).append(row)
    if not rows:
        raise _NoChart(tr("No shot or section has both measures"))
    axes = chart.axes()[0, 0]
    few = list(rows)[:ROWS]
    for index, source in enumerate(rows):
        title = chart.films[source]["film_title"]
        x = [float(row[spec["x"]]) for row in rows[source]]
        y = [float(row[spec["y"]]) for row in rows[source]]
        axes.plot(x, y, _SHAPES[index % len(_SHAPES)], color=chart.color_of(index, name=title),
                  markersize=3.8 * chart.line, markeredgecolor=chart.paper,
                  markeredgewidth=0.3 * chart.line, alpha=0.8,
                  label=_shorter(title, 40)
                  if source in few else None)
        for row, a, b in zip(rows[source], x, y):
            chart.mark(axes, row, (a, a, b, b), "unit_id", is_dot=True)
    chart.upwards(axes)
    if spec["log"]:
        axes.set_xscale("log")
        axes.xaxis.set_minor_locator(NullLocator())
        axes.xaxis.set_major_locator(FixedLocator(_round_numbers(*axes.get_xlim())))
    else:
        axes.xaxis.set_major_locator(MaxNLocator(7, steps=_STEPS))
    axes.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
    chart.label(axes, measure_title(spec["x"]), measure_title(spec["y"]))
    up, along = (measure_title(spec[name]).rsplit(" (", 1)[0] for name in "yx")
    if spec["x"] == "duration_s" or spec["x"] in MEASURES:
        along = along[:1].lower() + along[1:]
    chart.title = tr("{up} and {along}", up=up, along=along)
    if len(rows) > 1:
        chart.legend(axes, loc="best")
    every = [row for own in rows.values() for row in own]
    related = rank_correlation([row[spec["x"]] for row in every], [row[spec["y"]] for row in every])
    if related is not None:
        chart.notes.append(tr("Rank correlation (Spearman) {number}, which says something about "
                              "these only", number=number(related, 2)))
    if left_out:
        chart.notes.append(tr("{left_out} without both measures, or of unknown length, left out",
                              left_out=left_out))
    chart.count(rows, "shot" if spec["unit"] == "shot" else "section")


# -- the same words in several films -----------------------------------------------------


def _topics(chart, sources):
    """What the chart is about: each topic with its sections, clipped to what is drawn.

    ``rows``: film -> its rows, each with ``whole`` and ``spans``, the frames that are drawn.
    """
    around = {source: _range(chart, source) for source in sources}
    found, taken = {}, {}
    for row in chart.records("topics"):
        topic_id = row["topic_id"]
        if topic_id not in found:
            name = " ".join(str(row["topic"]).split()) or tr("Without a name")
            if name in taken:                       # a group can be called like a word
                name = f"{name} ({taken[name]})"
            taken[name] = taken.get(name, 1) + 1
            found[topic_id] = SimpleNamespace(
                id=topic_id, name=name, place=len(found), color=row["color"], rows={})
        if row["source_id"] not in around:
            continue
        span = (row["start_frame"], row["end_frame"])
        spans = common([span], around[row["source_id"]])
        if spans:
            found[topic_id].rows.setdefault(row["source_id"], []).append(
                {**row, "spans": spans, "whole": covered(spans) == span[1] - span[0]})
    if not found:
        raise _NoChart(tr("This chart needs words, labels or groups. Give shots or sections a word "
                          "of a track, write a label, or put them in a group"))
    result = [topic for topic in found.values()
              if topic.rows and topic.id not in chart.spec["without"]]
    if not result:
        raise _NoChart(tr("Nothing of this is in the films or the section that you chose"))
    chart.was_found(row for topic in result for rows in topic.rows.values() for row in rows)
    return result, {source: covered(spans) for source, spans in around.items()}


def _amount(chart, topic, sources, whole):
    """How much there is of a topic in some films together, in the unit of the chart."""
    rows = [row for source in sources for row in topic.rows.get(source, ())]
    measure = chart.spec["measure"]
    if measure == "count":
        return len(rows)
    if measure == "mean":
        lengths = [row["duration_s"] for row in rows if row["whole"]]
        return float(np.mean(lengths)) if lengths else None
    time = sum(seconds(whole[source], chart.films[source]["fps"]) for source in sources)
    if not time:
        return None
    if measure == "rate":
        return float(60 * len(rows) / time)
    own = sum(seconds(covered(merged([span for row in topic.rows.get(source, ())
                                      for span in row["spans"]])), chart.films[source]["fps"])
              for source in sources)
    return float(own if measure == "time" else 100 * own / time)


def _amounts(chart):
    spec = chart.spec
    bars, measure = spec["bars"], spec["measure"]
    sources = chart.sources() if bars == "all" else chart.few_sources()
    found, whole = _topics(chart, sources)
    is_piled = bars in ("stacked", "filled")
    if is_piled and measure == "mean":
        chart.notes.append(tr("Mean lengths can't be put on each other, so they are side by side"))
        is_piled = False
    by_film = bars in ("topics", "stacked", "filled")
    values = {topic.id: _amount(chart, topic, sources, whole) for topic in found}
    if spec["order"] in ("most", "least"):
        found.sort(key=lambda topic: -(values[topic.id] or 0) if spec["order"] == "most"
                   else values[topic.id] or 0)
    elif spec["order"] == "name":
        found.sort(key=lambda topic: topic.name.casefold())
    along = chart.figure.get_figwidth() if spec["upright"] else chart.figure.get_figheight()
    room = along * 72 * 0.7                             # points for all bars
    side = 1 if bars == "all" or is_piled else len(found) if by_film else len(sources)
    fits = max(2, int(room / (max(1.25 * chart.letters, 0 if by_film else 3.5 * side))))
    if by_film:
        fits = max(2, int(room / len(sources) / 3.5)) if not is_piled else 24
    shown = found[:min(spec["most"] or len(found), fits)]
    others = found[len(shown):]
    if others:
        reason = "" if spec["most"] and len(shown) == spec["most"] else \
            tr(". The others don't fit: choose a larger size")
        chart.notes.append(tr("{shown} of {found} words", shown=len(shown),
                              found=len(found)) + reason)
    minutes = measure == "time" and not is_piled | (bars == "filled") and max(
        (_amount(chart, topic, [source], whole) or 0) for topic in shown
        for source in sources) >= 600
    factor = 1 / 60 if minutes else 1
    axes = chart.axes()[0, 0]
    handles, pieces = {}, []        # pieces: place, thickness, from, to, topic, sources
    lines = sources if by_film else shown
    for place, line in enumerate(lines):
        if is_piled:
            own = [(topic, _amount(chart, topic, [line], whole) or 0) for topic in shown]
            rest = sum(_amount(chart, topic, [line], whole) or 0 for topic in others)
            total = sum(value for _, value in own) + rest
            scale = 100 / total if bars == "filled" and total else factor
            reached = 0.0
            for topic, value in [*own, (None, rest)]:
                if value:
                    pieces.append((place, 0.72, reached, reached + value * scale, topic, [line]))
                    reached += value * scale
            continue
        groups = ([(topic, [line]) for topic in shown] if by_film else
                  [(line, sources)] if bars == "all" else [(line, [source]) for source in sources])
        thick = 0.8 / len(groups) if len(groups) > 1 else 0.68
        for index, (topic, films) in enumerate(groups):
            value = _amount(chart, topic, films, whole)
            pieces.append((place + (index - (len(groups) - 1) / 2) * thick, thick * 0.94, 0.0,
                           None if value is None else value * factor, topic, films))
    by_topic = by_film or bars == "all" or len(sources) == 1
    top = max((end for *_, end, _, _ in pieces if end is not None), default=0)
    letters = min(chart.letters * 0.85, 0.95 * room / len(lines) * pieces[0][1])
    for place, thick, start, end, topic, films in pieces:
        if topic is None:
            name, color, order = tr("Others"), chart.faint, 0
            chart.figure.colors.setdefault(name, to_hex(color))
            color = spec["colors"].get(name, color)
        elif by_topic:
            name, order = topic.name, topic.place
            color = chart.color_of(order, topic.color, name)
        else:
            order = sources.index(films[0])
            name = chart.films[films[0]]["film_title"]
            color = chart.color_of(order, name=name)
        style = chart.style(order, color)
        if name not in handles:
            handles[name] = chart.key(name, order, color)
        if end is None:
            continue
        a, b = place - thick / 2, place + thick / 2
        box = (a, b, start, end) if spec["upright"] else (start, end, a, b)
        if is_piled:                                    # a line between the pieces
            style |= {"edgecolors": chart.paper, "linewidths": 0.6 * chart.line}
        if end > start:
            chart.bars(axes, [box], color, **style)
        rows = [row for own in ([topic] if topic else others) for film in films
                for row in own.rows.get(film, ())]
        if rows:
            chart.figure.marks.append(Mark(
                axes, tuple(dict.fromkeys(row["item_id"] for row in rows if row["item_id"])),
                rows[0]["source_id"], rows[0]["start_frame"], rows[0]["end_frame"], box,
                is_bar=spec["upright"] and not is_piled))
        if spec["numbers"] and letters > 4:
            _number_on(chart, axes, box, end - start, top, letters, color, is_piled)
    _bar_axes(chart, axes, [_shorter(chart.films[line]["film_title"], 28) for line in lines]
              if by_film else [_shorter(line.name, 28) for line in lines], top)
    what = {topics.GROUPS: tr("group"), topics.LABELS: tr("label", sense="field")}.get(
        spec["of"], tr("word"))
    chart.title = {"count": tr("How often each {what} occurs", what=what),
                   "rate": tr("How often each {what} occurs in a minute", what=what),
                   "time": tr("Time with each {what}", what=what),
                   "share": tr("Share of the time with each {what}", what=what),
                   "mean": tr("Mean length of the sections with each {what}", what=what)}[measure]
    share = tr("Share of the film (%)") if not spec["span"] and not spec["group"] else \
        tr("Share of the part that is drawn (%)")
    title = {"count": tr("Number of sections"), "rate": tr("Sections per minute"), "share": share,
             "time": tr("Time (min)") if minutes else tr("Time (s)"),
             "mean": tr("Mean length (s)")}[measure]
    if is_piled and bars == "filled":
        title = {"count": tr("Part of all sections (%)"),
                 "rate": tr("Part of all sections (%)")}.get(
            measure, tr("Part of the time of all words together (%)"))
    chart.label(axes, **{"y" if spec["upright"] else "x": title})
    if len(handles) > 1 and (by_film or not by_topic):
        chart.legend(axes, list(handles.values()), above=True)
    rows = {source: [row for topic in found for row in topic.rows.get(source, ())]
            for source in sources}
    cut = sum(not row["whole"] for own in rows.values() for row in own)
    if cut:
        chart.notes.append(tr("{count} cut off by the ends: ", count=_count(cut, 'section')) + (
            tr("not in the mean") if measure == "mean" else "counted" if measure in (
                "count", "rate") else tr("only the part inside counts")))
    if measure in ("time", "share"):
        chart.notes.append(tr("What overlaps in one word counts once") + (
            tr(". Different words can overlap") if is_piled else ""))
    if bars == "all" and len(sources) > 1:
        chart.notes.append(tr("All films as if they were one: a long film weighs more"))
    chart.count(rows, "section")


def _number_on(chart, axes, box, value, top, letters, color, is_inside):
    """The number of a bar at its end, or in the middle of a piece if there is room."""
    upright = chart.spec["upright"]
    whole = chart.spec["measure"] == "count" and chart.spec["bars"] != "filled"
    text = number(round(value)) if whole or not value else number(value, 3)
    if not is_inside:
        place = ((box[0] + box[1]) / 2, box[3]) if upright else (box[1], (box[2] + box[3]) / 2)
        axes.annotate(text, place, xytext=(0, 1.5 * chart.gap) if upright else (2 * chart.gap, 0),
                      textcoords="offset points", fontsize=letters, color=chart.ink,
                      ha="center" if upright else "left", va="bottom" if upright else "center")
        return
    length = 72 * 0.75 * (chart.figure.get_figheight() if upright
                          else chart.figure.get_figwidth()) * value / top
    if length < letters * (1.3 if upright else 0.62 * len(text) + 0.4):
        return
    behind = {"bbox": {"facecolor": chart.paper, "edgecolor": "none", "pad": 1}} \
        if chart.grey else {}
    axes.text((box[0] + box[1]) / 2, (box[2] + box[3]) / 2, text, ha="center", va="center",
              fontsize=letters, color=chart.ink if chart.grey else _ink_on(color), **behind)


def _bar_axes(chart, axes, names, top):
    """Names on one axis, numbers on the other."""
    upright, count = chart.spec["upright"], len(names)
    end = (top or 1) * (1.12 if chart.spec["numbers"] and chart.spec["bars"] not in (
        "stacked", "filled") else 1.03)
    if chart.spec["bars"] == "filled" and chart.spec["measure"] != "mean":
        end = 100
    places, whole = range(count), chart.spec["measure"] == "count" and (
        chart.spec["bars"] != "filled")
    locator = MaxNLocator(6, steps=_STEPS, integer=whole)
    if upright:
        axes.set_xlim(-0.6, count - 0.4)
        axes.set_ylim(0, end)
        room = int(chart.columns(chart.letters) * 0.85 / count)
        longest = max(len(word) for name in names for word in name.split() or [""])
        if longest <= room:
            axes.set_xticks(places, [textwrap.fill(name, room) for name in names])
        else:
            axes.set_xticks(places, [_shorter(name, 22) for name in names], rotation=35,
                            ha="right", rotation_mode="anchor")
        axes.tick_params(axis="x", length=0)
        chart.upwards(axes)
        axes.yaxis.set_major_locator(locator)
        return
    axes.set_ylim(count - 0.4, -0.6)
    axes.set_xlim(0, end)
    axes.set_yticks(places, [textwrap.fill(name, 18) for name in names])
    axes.tick_params(axis="y", length=0)
    axes.xaxis.set_major_locator(locator)
    axes.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
    chart.scaled.append((axes, "x", False))
    chart.grid(axes, "x")


def _values(chart):
    """A dot for each section of a topic, film beside film."""
    spec, name = chart.spec, chart.spec["y"]
    sources = chart.few_sources()
    found, _ = _topics(chart, sources)
    if name not in next(iter(found[0].rows.values()))[0]:
        raise _NoChart(tr("“{measure_title}” isn't known yet. Analyse the films first",
                          measure_title=measure_title(name)) +
                       (tr(", with movement") if name == "motion" else ""))
    cut, columns, used = 0, [], {}      # columns: topic, film, rows, values
    for topic in found:
        for source in sources:
            rows = topic.rows.get(source, [])
            cut += sum(not row["whole"] for row in rows)
            rows = [row for row in rows if row["whole"] and is_number(row[name])
                    and (row[name] > 0 or not spec["log"])]
            if rows:
                columns.append((topic, source, rows, np.array([float(r[name]) for r in rows])))
                used.setdefault(source, []).extend(rows)
    if not columns:
        raise _NoChart(tr("No whole section here has this measure"))
    shown = list(dict.fromkeys(topic.id for topic, *_ in columns))
    fits = max(1, int(chart.figure.get_figwidth() * 72 * 0.85 / (chart.letters * 5)))
    if len(shown) > fits:
        chart.notes.append(tr("The first {fits} of {shown} words. The others don't fit: choose a "
                              "larger size", fits=fits, shown=len(shown)))
        shown = shown[:fits]
        columns = [column for column in columns if column[0].id in shown]
    axes = chart.axes()[0, 0]
    low = min(values.min() for *_, values in columns)
    high = max(values.max() for *_, values in columns)
    films = [source for source in sources if any(source == column[1] for column in columns)]
    wide, handles, counts = 0.84 / len(films), {}, {}
    small = min(chart.letters * 0.85,
                chart.figure.get_figwidth() * 72 * 0.85 / len(shown) * wide / 2.2)
    for topic, source, rows, values in columns:
        title, order = chart.films[source]["film_title"], sources.index(source)
        alone = len(films) == 1
        color = chart.color_of(topic.place, topic.color, topic.name) if alone else \
            chart.color_of(order, name=title)
        shape = _SHAPES[(topic.place if alone else order) % len(_SHAPES)]
        middle = shown.index(topic.id) + (films.index(source) - (len(films) - 1) / 2) * wide
        places = middle + _swarm(values, low, high, spec["log"]) * wide
        axes.plot(places, values, shape, color=color, markersize=3.6 * chart.line,
                  markeredgecolor=chart.paper, markeredgewidth=0.3 * chart.line, alpha=0.85)
        handles.setdefault(source, matplotlib.lines.Line2D(
            [], [], linestyle="none", marker=shape, color=color, markersize=4.5 * chart.gap,
            label=_shorter(title, 40)))
        for row, x, value in zip(rows, places, values):
            chart.mark(axes, row, (x, x, value, value), "item_id", is_dot=True)
        half = float(np.median(values))
        axes.plot([middle - 0.4 * wide, middle + 0.4 * wide], [half, half], color=chart.ink,
                  linewidth=2 * chart.line, solid_capstyle="butt", zorder=1.5)
        if small > 4:
            axes.annotate(number(half, 3), (middle, half), xytext=(0, 1.5 * chart.gap),
                          textcoords="offset points", ha="center", va="bottom", fontsize=small,
                          color=chart.ink, bbox={"facecolor": chart.paper, "edgecolor": "none",
                                                 "alpha": 0.75, "pad": 0.5})
        counts.setdefault(topic.id, []).append(len(rows))
    names = {topic.id: topic.name for topic, *_ in columns}
    room = max(6, int(chart.columns(chart.letters) * 0.85 / len(shown)))
    axes.set_xticks(range(len(shown)), [
        f"{textwrap.fill(_shorter(names[topic], 40), room)}\nn = {number(sum(counts[topic]))}"
        for topic in shown])
    axes.tick_params(axis="x", length=0)
    for place in range(1, len(shown)):
        axes.axvline(place - 0.5, color=chart.faint, linewidth=0.5 * chart.line)
    room = (high - low or abs(high) or 1) * 0.08
    axes.set_ylim(*((low / 1.2, high * 1.25) if spec["log"] else (
        max(0, low - room) if low >= 0 else low - room, high + room)))
    axes.set_xlim(-0.5, len(shown) - 0.5)
    chart.upwards(axes, spec["log"])
    title = measure_title(name)
    chart.label(axes, y=tr("Length of the section (s)") if name == "duration_s" else title)
    chart.title = tr("{value} of the same words in ", value=title.rsplit(' (', 1)[0]) + (
        tr("{films} films", films=len(films)) if len(films) > 1 else tr("one film"))
    if len(films) > 1:
        chart.legend(axes, [handles[source] for source in films], above=True)
    chart.notes.append(tr("A dot is a section; the line and number are the median"))
    if cut:
        chart.notes.append(tr("{count} cut off by the ends not counted",
                              count=_count(cut, 'section')))
    chart.count(used, "section")


def _connected(chart):
    """Films as strips below each other, and bands between what they have in common."""
    spec = chart.spec
    sources = chart.few_sources()
    found, _ = _topics(chart, sources)
    if len(found) > 24:
        chart.notes.append(tr("The first 24 of {found} words", found=len(found)))
        found = found[:24]
    percents = spec["scale"] == "percent"
    axes = chart.axes()[0, 0]
    ranges = {source: chart.range_of(source) for source in sources}

    def place_of(source, frame):
        first, last = ranges[source]
        return 100 * (frame - first) / (last - first) if percents else float(
            chart.time(frame, source))
    lanes = _lanes_of(found)
    count = max(lanes.values()) + 1
    pitch = 1.0 if len(sources) == 1 else 2.0           # how far the strips are apart
    tall = {source: place * pitch for place, source in enumerate(sources)}
    letters = chart.letters * 0.85
    first = min(place_of(source, ranges[source][0]) for source in sources)
    last = max(place_of(source, ranges[source][1]) for source in sources)
    if spec["near"]:                                    # only as much as has sections
        ends = [place_of(source, frame) for topic in found for source, own in topic.rows.items()
                for row in own for span in row["spans"] for frame in span]
        room = 0.03 * (max(ends) - min(ends))
        first, last = max(first, min(ends) - room), min(last, max(ends) + room)
    for source, top in tall.items():
        begin, end = (place_of(source, frame) for frame in ranges[source])
        chart.bars(axes, [(begin, end, top, top + 1)], chart.band, edgecolors=chart.faint,
                   linewidths=0.6 * chart.line, zorder=1)
        axes.annotate(_shorter(chart.films[source]["film_title"], 60), (max(begin, first), top),
                      xytext=(0, 2.5 * chart.gap), textcoords="offset points", va="bottom",
                      fontsize=chart.letters, color=chart.ink, zorder=6,
                      bbox={"facecolor": chart.paper, "edgecolor": "none", "alpha": 0.8,
                            "pad": 0.8})
    points = chart.figure.get_figwidth() * 72 * 0.9 / (last - first)
    handles, rows = [], {}
    for topic in found:
        color = chart.color_of(topic.place, topic.color, topic.name)
        style = chart.style(topic.place, color)
        handles.append(chart.key(topic.name, topic.place, color))
        places = {}
        for source, own in topic.rows.items():
            low = tall[source] + (lanes[topic.id] + 0.08) / count
            high = tall[source] + (lanes[topic.id] + 0.92) / count
            for row in own:
                rows.setdefault(source, []).append(row)
                boxes = [(place_of(source, a), place_of(source, b), low, high)
                         for a, b in row["spans"]]
                chart.bars(axes, boxes, color, zorder=3, **style)
                # A short section must not vanish
                axes.vlines([box[0] for box in boxes], low, high, color=color, zorder=3,
                            linewidth=0.7 * chart.line)
                chart.mark(axes, row, (boxes[0][0], boxes[-1][1], low, high), "item_id")
                places[source, row["start_frame"], row["end_frame"], row["item_id"]] = (
                    boxes[0][0], boxes[-1][1])
                room = int((boxes[0][1] - boxes[0][0]) * points / (letters * 0.62))
                if spec["words"] and room >= min(len(topic.name), 6) and not chart.grey:
                    axes.text(sum(boxes[0][:2]) / 2, (low + high) / 2,
                              _shorter(topic.name, room), ha="center", va="center",
                              fontsize=letters, color=_ink_on(color), zorder=5)
        if spec["how"] != "none":
            for here, there in topics.links(_whole_topic(chart, topic, sources), spec["how"]):
                if tuple(here) in places and tuple(there) in places:
                    _band(chart, axes, places[tuple(here)], places[tuple(there)],
                          tall[here.source] + 1, tall[there.source], color)
    bottom = tall[sources[-1]] + 1.06
    above = (1.4 * chart.letters + 2.5 * chart.gap) / (chart.figure.get_figheight() * 72 * 0.7)
    axes.set_ylim(bottom, -bottom * above / (1 - above))        # room for the first title
    if percents:
        axes.set_xlim(first, last)
        axes.xaxis.set_major_locator(MaxNLocator(10, steps=_STEPS))
        axes.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
        chart.label(axes, tr("Part of the section (%)") if spec["span"]
                    else tr("Part of the film (%)"))
    else:
        chart.across(axes, first, last)
        chart.label(axes, tr("Time in the film"))
    axes.set_yticks([])
    axes.spines["left"].set_visible(False)
    chart.legend(axes, handles, above=True)
    if spec["how"] != "none" and len(sources) > 1:
        chart.notes.append(tr("Bands connect sections with the same name") + (
            tr(": the first with the first, the second with the second")
            if spec["how"] == topics.IN_ORDER else "") + tr(". They don't say that the pictures "
                                                            "are alike"))
    chart.count(rows, "section")


def _lanes_of(found):
    """Topic -> its lane.  Those that overlap in any film get different ones."""
    lanes, result = [], {}
    for topic in found:
        spans = {source: merged([span for row in rows for span in row["spans"]])
                 for source, rows in topic.rows.items()}
        for index, lane in enumerate(lanes):
            if not any(common(lane.get(source, ()), own) for source, own in spans.items()):
                break
        else:
            index = len(lanes)
            lanes.append({})
        for source, own in spans.items():
            lanes[index][source] = merged([*lanes[index].get(source, ()), *own])
        result[topic.id] = index
    return result


def _whole_topic(chart, topic, sources):
    """The topic with everything it has in these films, also outside of what is drawn, so that
    the third section is still the third."""
    order = {source: place for place, source in enumerate(sources)}
    parts = [topics.Stretch(row["source_id"], row["start_frame"], row["end_frame"],
                            row["item_id"])
             for row in chart.records("topics")
             if row["topic_id"] == topic.id and row["source_id"] in order]
    parts.sort(key=lambda part: (order[part.source], part.start, part.end))
    return topics.Topic(topic.id, topic.name, "", "", tuple(parts))


def _band(chart, axes, above, below, top, bottom, color):
    middle = (top + bottom) / 2
    path = Path([(above[0], top), (above[0], middle), (below[0], middle), (below[0], bottom),
                 (below[1], bottom), (below[1], middle), (above[1], middle), (above[1], top),
                 (above[0], top)],
                [Path.MOVETO, *[Path.CURVE4] * 3, Path.LINETO, *[Path.CURVE4] * 3,
                 Path.CLOSEPOLY])
    axes.add_patch(PathPatch(path, facecolor=color, alpha=0.28, linewidth=0, zorder=2))
    for index in (0, 1):
        edge = Path([(above[index], top), (above[index], middle), (below[index], middle),
                     (below[index], bottom)], [Path.MOVETO, *[Path.CURVE4] * 3])
        axes.add_patch(PathPatch(edge, facecolor="none", edgecolor=color, alpha=0.6,
                                 linewidth=0.6 * chart.line, zorder=2))


def _exact(fps):
    return float(1 / seconds(1, fps))


def rank_correlation(first, second):
    """Spearman's: whether one rises when the other does, -1 to 1.  None for under three."""
    first, second = (_ranks(np.asarray(values, float)) for values in (first, second))
    if len(first) < 3 or np.ptp(first) == 0 or np.ptp(second) == 0:
        return None
    return float(np.corrcoef(first, second)[0, 1])


def _ranks(values):
    """1 for the lowest; equal values share the average of their places."""
    _, which, count = np.unique(values, return_inverse=True, return_counts=True)
    last = np.cumsum(count)
    return ((last - count + 1 + last) / 2)[which]


def _rhythm(chart):
    spec = chart.spec
    curves = []             # title, code, color, source, start, end
    if spec["of"] == "groups":
        for group_id, title, color, code in chart.groups():
            own = [(source, *span) for source, spans in chart.group_spans(group_id).items()
                   for span in spans if source in chart.sources()]
            curves += [(f"{code}  {_shorter(title, 20)}" + (
                f", {_shorter(chart.films[source]['film_title'], 14)} "
                f"{_clock(chart.time(start, source))}" if len(own) > 1 else ""),
                color, source, start, end) for source, start, end in own]
        if not curves:
            raise _NoChart(tr("There is no group with a section. Make groups of long sections, for "
                              "example the two halves of a film"))
    else:
        curves = [(chart.films[source]["film_title"], "", source, *chart.range_of(source))
                  for source in chart.sources()]
    rows = _bands(chart, chart.sources())
    axes, drawn, used = chart.axes()[0, 0], 0, {}
    for title, color, source, start, end in curves:
        shots = [row for row in rows[source] if start <= row["start_frame"]
                 and row["end_frame"] <= end and not row.get("partial")]
        if len(shots) < 2:
            continue
        if drawn == ROWS:
            chart.notes.append(tr("The first {rows} with shots", rows=ROWS))
            break
        parts = stats.equal_parts(
            [SimpleNamespace(start=row["start_frame"], end=row["end_frame"]) for row in shots],
            spec["parts"], chart.films[source]["fps"], start, end)
        own = stats.describe([row["duration_s"] for row in shots]).asl
        values = np.array([np.nan if part.asl is None else
                           part.asl / (own if spec["relative"] else 1) for part in parts])
        places = (np.arange(len(parts)) + 0.5) * 100 / len(parts)
        shade = chart.color_of(drawn, color, title)
        axes.plot(places, values, color=shade, linewidth=1.5 * chart.line,
                  linestyle=_DASHES[drawn % len(_DASHES)], marker=_SHAPES[drawn % len(_SHAPES)],
                  markersize=3.4 * chart.line, markeredgecolor=chart.paper,
                  markeredgewidth=0.3 * chart.line,
                  label=tr("{shorter}   n = {shots}, ASL {number} s", shorter=_shorter(title, 60),
                           shots=len(shots), number=number(own, 3)))
        width = (end - start) / len(parts)
        for index, (place, value) in enumerate(zip(places, values)):
            if np.isfinite(value):
                a, b = round(start + index * width), round(start + (index + 1) * width)
                inside = tuple(row["shot_id"] for row in shots
                               if row["start_frame"] < b and row["end_frame"] > a)
                chart.figure.marks.append(Mark(axes, inside, source, a, max(b, a + 1),
                                               (place, place, value, value), is_dot=True))
        used.setdefault(source, []).extend(shots)
        drawn += 1
    if not drawn:
        raise _NoChart(tr("This chart needs films or sections with at least two whole shots"))
    axes.set_xlim(0, 100)
    axes.set_ylim(0, None)
    chart.upwards(axes)
    if spec["relative"]:
        axes.axhline(1, color=chart.ink, linewidth=0.5 * chart.line)
    axes.xaxis.set_major_locator(MaxNLocator(10, steps=_STEPS))
    chart.label(axes, tr("Part of the section (%)") if spec["of"] == "groups"
                else tr("Part of the film (%)"),
                tr("Average shot length / that of the whole") if spec["relative"]
                else tr("Average shot length (s)"))
    chart.legend(axes, loc="best")
    chart.notes.append(tr("Each divided into {spec} equal parts; a shot across a border counts "
                          "in both, with its share", spec=spec['parts']))
    chart.count({source: list({row["shot_id"]: row for row in shots}.values())
                 for source, shots in used.items()})


_DRAW = {"shot_lengths": _shot_lengths, "lengths": _lengths, "groups": _groups,
         "feature": _feature, "tones": _tones, "ribbon": _ribbon, "categories": _categories,
         "together": _together, "scatter": _scatter, "rhythm": _rhythm,
         "amounts": _amounts, "connected": _connected, "values": _values}
