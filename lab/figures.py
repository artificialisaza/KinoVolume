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
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PolyCollection
from matplotlib.colors import Normalize, to_rgb
from matplotlib.figure import Figure
from matplotlib.ticker import FixedLocator, FuncFormatter, MaxNLocator, NullLocator
from matplotlib.transforms import ScaledTranslation

from lab import LabError, stats
from lab.charts import (
    GROUPS, KINDS, SIZES, VERSION, complete, measure_title)
from lab.features import FEATURES
from lab.measure import common, covered, merged
from lab.tables import is_number
from lab.units import percent, seconds
from lab.wording import number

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


@contextmanager
def _settings():
    known = {font.name for font in font_manager.fontManager.ttflist}
    with _lock, matplotlib.rc_context({
            "font.family": ["DejaVu Sans", *(name for name in _OTHER_FONTS if name in known)],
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
    with _settings():
        chart = _Chart(spec, tables)
        try:
            if not known:
                raise _NoChart("This chart was made by another version of KinoVolume, which "
                               "has more kinds of charts than this one")
            _DRAW[spec["kind"]](chart)
        except (_NoChart, LabError) as reason:
            chart.explain(str(reason))
        chart.finish()
    return chart.figure


def pixels(drawn, width):
    """The figure as an RGBA array that is *width* pixels wide."""
    with _settings():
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
        raise LabError("Charts are saved as PNG, SVG or PDF")
    data = io.BytesIO()
    with _settings():
        FigureCanvasAgg(drawn)
        drawn.savefig(data, format=ending, dpi=dpi if ending == "png" else 150,
                      metadata=about[ending])
    partial = path + ".partial"
    try:
        with open(partial, "wb") as file:
            file.write(data.getvalue())
        os.replace(partial, path)
    except OSError as error:
        raise LabError(f"The chart can't be saved: {error.strerror or error}") from None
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
        width, height, self.letters = SIZES.get(spec.get("size"), SIZES["wide"])
        self.line = self.letters / 8            # everything grows with the letters
        self.figure = Figure(figsize=(width, height), layout="constrained",
                             facecolor=self.paper)
        self.figure.get_layout_engine().set(w_pad=0.04 * self.line, h_pad=0.04 * self.line,
                                            hspace=0.03, wspace=0.03)
        self.figure.marks = []
        self.title = ""                         # better than that of the kind
        self.notes = []                         # under the chart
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
            raise _NoChart("There is no film to draw a chart of" if not self.films else
                           "The chosen group has no sections in these films")
        return wanted

    def few_sources(self):
        """No more films than can be read, with a note about the others."""
        wanted = self.sources()
        if len(wanted) > ROWS:
            self.notes.append(f"The first {ROWS} of {len(wanted)} films")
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
            self.notes.append(f"{_count(cut, 'shot')} that the section cuts off not counted")
        if partial:
            self.notes.append(f"{_count(partial, 'shot')} not counted: the film wasn't analysed "
                              "up to where they begin or end")
        if not any(rows.values()):
            raise _NoChart("This chart needs shots. Analyse the film to find its cuts, or add "
                           "them by hand" if not partial and not cut else
                           "There is no whole shot here")
        return rows

    # .. drawing ..

    def axes(self, rows=1, columns=1, **values):
        found = self.figure.subplots(rows, columns, squeeze=False, **values)
        for axes in found.flat:
            axes.set_facecolor(self.paper)
            axes.tick_params(colors=self.ink, labelsize=self.letters, width=0.6 * self.line,
                             length=3 * self.line)
            for name, side in axes.spines.items():
                side.set_visible(name in ("left", "bottom"))
                side.set_color(self.ink)
                side.set_linewidth(0.6 * self.line)
        return found

    def name(self, axes, text, color=None):
        """What a row shows, above it at the left."""
        axes.set_title(_shorter(text, self.columns(self.letters)), loc="left",
                       fontsize=self.letters, color=color or self.ink, pad=4 * self.line)

    def title_above(self, axes, source, text=""):
        """The film of a row, above the lines of its groups."""
        lanes = len(self.groups_in(source))
        axes.set_title(_shorter(self.films[source]["film_title"], 60) + text, loc="left",
                       fontsize=self.letters, color=self.ink,
                       pad=(4 * self.line + 0.95 * self.letters * lanes))

    def groups_in(self, source):
        if not self.spec.get("groups"):
            return []
        return [group for group in self.groups() if common(
            self.group_spans(group[0]).get(source, ()), [self.range_of(source)])]

    def label(self, axes, x=None, y=None):
        """Names of the axes.  Of several rows, *y* belongs to all."""
        if y is not None and isinstance(axes, np.ndarray):
            if len(axes) > 1:
                self.figure.supylabel(y, fontsize=self.letters, color=self.ink)
                return
            axes = axes[0]
        if x is not None:
            axes.set_xlabel(x, fontsize=self.letters, color=self.ink)
        if y is not None:
            axes.set_ylabel(y, fontsize=self.letters, color=self.ink)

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
        axes.grid(axis="y", color=self.faint, linewidth=0.5 * self.line)
        axes.set_axisbelow(True)

    def bars(self, axes, boxes, color, **values):
        """Many rectangles ``(x0, x1, y0, y1)`` as one thing, which is a lot faster."""
        corners = [((a, c), (b, c), (b, d), (a, d)) for a, b, c, d in boxes]
        axes.add_collection(PolyCollection(corners, facecolors=color, **{
            "edgecolors": "none", "linewidths": 0, **values}), autolim=False)

    def color_of(self, index, own=""):
        """The researcher's colour, or one of ours; in grey always ours."""
        return own if own and not self.grey else self.series[index % len(self.series)]

    def legend(self, axes, **values):
        found = axes.legend(fontsize=self.letters * 0.9, frameon=False, labelcolor=self.ink,
                            handlelength=2.4, borderaxespad=0.2, **values)
        return found

    def mark(self, axes, row, box, item="shot_id", **values):
        self.figure.marks.append(Mark(axes, (row[item],) if row[item] else (), row["source_id"],
                                      row["start_frame"], row["end_frame"], box, **values))

    def lanes(self, axes, source):
        """The groups of a film as thin lines above a chart, each with its letter."""
        if not self.spec.get("groups"):
            return
        first, last = self.range_of(source)
        place, height = 5 * self.line, self.letters * 0.95
        for index, (group_id, _, color, code) in enumerate(self.groups()):
            spans = common(self.group_spans(group_id).get(source, ()), [(first, last)])
            above = axes.get_xaxis_transform() + ScaledTranslation(
                0, place / 72, self.figure.dpi_scale_trans)
            for start, end in spans:
                axes.plot([self.time(start, source), self.time(end, source)], [1, 1],
                          transform=above, color=self.color_of(index, color), clip_on=False,
                          linewidth=2.4 * self.line, solid_capstyle="butt")
            if spans:
                axes.annotate(code or str(index + 1), (1, 1), xycoords="axes fraction",
                              xytext=(3 * self.line, place), textcoords="offset points",
                              va="center", fontsize=self.letters * 0.8, color=self.ink, annotation_clip=False)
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

    def where(self, sources):
        titles = [str(self.films[source]["film_title"]) for source in sources]
        text = titles[0] if len(titles) == 1 else f"{len(titles)} films"
        if len(sources) == 1:
            first, last = self.range_of(sources[0])
            text += (f", {_clock(self.time(first, sources[0]))} to "
                     f"{_clock(self.time(last, sources[0]))}")
        if self.spec["group"]:
            name = next(group[1] for group in self.groups() if group[0] == self.spec["group"])
            text += f", in the group “{name}”"
        self.notes.insert(1 if self.notes and self.notes[0].startswith("n =") else 0, text)

    def explain(self, text):
        """Say in the place of the chart why there is none."""
        self.figure.clear()
        self.figure.marks, self.notes = [], []
        self.figure.text(0.5, 0.5, textwrap.fill(text, min(52, self.columns(self.letters))),
                         ha="center", va="center", color=self.ink, fontsize=self.letters * 1.15,
                         linespacing=1.5)

    def finish(self):
        kind = KINDS.get(self.spec.get("kind"))
        title = str(self.spec.get("title") or "") or self.title or (kind.title if kind else "")
        if title:
            size = self.letters * 1.3
            self.figure.suptitle(textwrap.fill(title, self.columns(size)), x=0.01, ha="left",
                                 fontsize=size, fontweight="bold", color=self.ink)
        if self.notes:
            size = self.letters * 0.85
            self.figure.supxlabel(textwrap.fill(". ".join(self.notes) + ".", self.columns(size)),
                                  x=0.01, ha="left", fontsize=size, color=self.ink,
                                  linespacing=1.4)


def _count(count, what):
    return f"{number(count)} {what}{'' if count == 1 else 's'}"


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
                   chart.series[0] if not chart.grey else "#9a9a9a", alpha=0.8,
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
                      linewidth=1.2 * chart.line, label=f"Average of {spec['window']} shots")
        text = ""
        if spec["degree"] and len(shots) > spec["degree"] + 1:
            line = stats.trend(middles, lengths, spec["degree"])
            places = np.linspace(middles[0], middles[-1], 200)
            values = line(places)
            axes.plot(places, np.where(values > base, values, np.nan),
                      color=chart.ink if chart.grey else chart.series[1],
                      linewidth=1.6 * chart.line, linestyle=_DASHES[1],
                      label=f"Trend of degree {spec['degree']}")
            text = f"   trend R² {number(line.fit, 2)}"
        about = stats.describe(lengths)
        chart.upwards(axes, spec["log"], 5 if len(sources) < 4 else 3)
        if by_time:
            chart.lanes(axes, source)
        chart.title_above(axes, source,
                          f"   ASL {number(about.asl, 3)} s, MSL {number(about.msl, 3)} s{text}")
    chart.label(found[-1], "Time in the film" if by_time else "Number of the shot")
    chart.label(found, y="Length of the shot (s)")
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
               chart.series[0] if not chart.grey else "#9a9a9a", edgecolors=chart.paper,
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
    for value, title, dash in ((about.asl, "ASL", _DASHES[0]), (about.msl, "MSL", _DASHES[1])):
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
    chart.label(above, y="Shots")
    chart.label(below, "Length of the shot (s)")
    chart.notes.append("Box: the middle half and the median; lines reach to the last shot within "
                       "1.5 box lengths, dots lie beyond")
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
              color=chart.series[0], markersize=2.6 * chart.line, markeredgewidth=0, alpha=0.8,
              clip_on=False)
    for row in beyond:
        chart.mark(axes, row, (row["duration_s"],) * 2 + (place, place), is_dot=True)


def _groups(chart):
    spec, name = chart.spec, chart.spec["y"]
    groups = chart.groups()
    if not groups:
        raise _NoChart("This chart needs groups. Choose shots or sections and put them in a "
                       "group with the panel on the right")
    if len(groups) > ROWS:
        chart.notes.append(f"The first {ROWS} of {len(groups)} groups")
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
        raise _NoChart(f"“{measure_title(name)}” isn't known for these. Analyse the films "
                       "first")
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
                     f"n = {number(len(own))}" + (f", {films} films" if films > 1 else ""))
        for row in own:
            used.setdefault(row["source_id"], []).append(row)
        if not own:
            continue
        values = np.array([float(row[name]) for row in own])
        every.append((place, own, values, chart.color_of(place, color)))
    if not every:
        raise _NoChart("The groups have no whole shot with this measure. Choose “The sections "
                       "themselves”, or analyse the films" if is_shots else
                       "This measure isn't known for the sections of the groups")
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
    chart.label(axes, y=measure_title(name).replace("Length", "Length of the shot")
                if is_shots else measure_title(name))
    what = "shot that lies wholly in the group" if is_shots else "section"
    chart.notes.append(f"A dot is a {what}; the line and number are the median")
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
    feature = FEATURES.get(name)
    if feature is None:
        raise _NoChart(f"There is no measure called “{name}”")
    chart.title = f"{feature.label} over time"
    _by_source(chart)
    curves = {source: _curve(chart, source, name) for source in chart.few_sources()}
    curves = {source: curve for source, curve in curves.items() if np.isfinite(curve[1]).any()}
    if not curves:
        raise _NoChart(f"“{feature.label}” isn't known yet. Analyse the film first" +
                       (", with movement" if name == "motion" else ""))
    shots = _bands(chart, curves)
    found = chart.axes(len(curves), 1, sharey=True)[:, 0]
    every = np.concatenate([values for _, values in curves.values()])
    low, high = np.nanmin(every), np.nanmax(every)
    if feature.unit != "a*" and feature.unit != "b*":
        low = 0.0
    room = (high - low or 1) * 0.05
    for axes, (source, (places, values)) in zip(found, curves.items()):
        axes.set_ylim(low - room if low < 0 else low, high + room)
        bottom, top = axes.get_ylim()
        if chart.spec["bands"]:
            chart.bars(axes, [(row["start_s"], row["end_s"], bottom, top)
                              for row in shots[source][::2]], chart.band, zorder=0)
        for row in shots[source]:
            chart.mark(axes, row, (row["start_s"], row["end_s"], bottom, top), is_bar=True)
        axes.plot(places, values, color=chart.series[0], linewidth=0.9 * chart.line)
        if low < 0:
            axes.axhline(0, color=chart.ink, linewidth=0.5 * chart.line)
        chart.across(axes, *(chart.time(frame, source) for frame in chart.range_of(source)))
        chart.upwards(axes, ticks=5 if len(curves) < 4 else 3)
        chart.lanes(axes, source)
        chart.title_above(axes, source)
    chart.label(found[-1], "Time in the film")
    chart.label(found, y=f"{feature.label} ({feature.unit})")
    step = _step_of(curves)
    if step:
        chart.notes.append(f"Each value is the average of {number(step, 2)} s")
    if chart.spec["bands"] and any(shots.values()):
        chart.notes.append("Every second shot is shaded")
    if any(shots.values()):
        chart.count(shots)
    else:
        chart.where(list(curves))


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
        raise _NoChart("The colours aren't known yet. Analyse the film first")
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
    chart.label(found[-1], "Time in the film")
    chart.notes.append("Average colour of the whole picture, which is duller than the colours in it"
                       + ("; in grey" if chart.grey else "")
                       + (". Lines below: cuts" if any(shots.values()) else ""))
    chart.count(shots) if any(shots.values()) else chart.where(list(strips))


def _words(chart):
    """``(id, name, color)`` of the categories of the chosen track, or of the groups."""
    track, book = chart.spec["track"], chart.records("codebook")
    if track == GROUPS:
        return "Groups", [(row["id"], f"{row['code'] or ''}  {row['name']}".strip(), row["color"])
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
        raise _NoChart("This chart needs a track with words, and sections that have one. Make a "
                       "track on the left, and code shots with the keys of its words")
    sections = _sections(chart, words)
    sources = [source for source in chart.few_sources() if source in sections and any(
        common(_spans(rows), _range(chart, source)) for rows in sections[source].values())]
    if not sources:
        raise _NoChart(f"Nothing here has a word of “{track}” yet" if track != "Groups" else
                       "No group has a section here")
    found = chart.axes(len(sources), 2, width_ratios=(3, 1), sharey=True)
    total, rows = 0, {}
    for (left, right), source in zip(found, sources):
        around = _range(chart, source)
        whole = covered(around)
        fps = chart.films[source]["fps"]
        for place, (word, _, own) in enumerate(words):
            color = chart.color_of(place, own)
            hatch = _HATCHES[place % len(_HATCHES)] if chart.grey else ""
            here = sections[source].get(word, [])
            parts = common(_spans(here), around)
            style = {"hatch": hatch, "edgecolors": chart.paper if hatch else "none",
                     "linewidths": 0}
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
                           (time, place), xytext=(2 * chart.line, 0), textcoords="offset points",
                           va="center", fontsize=chart.letters * 0.8, color=chart.ink)
        chart.across(left, *(chart.time(frame, source) for frame in chart.range_of(source)), 0.55)
        left.set_ylim(len(words) - 0.45, -0.55)
        left.set_yticks(range(len(words)), [_shorter(name, 20) for _, name, _ in words])
        left.tick_params(axis="y", length=0)
        right.tick_params(axis="y", length=0, labelleft=False)
        left.grid(axis="x", color=chart.faint, linewidth=0.5 * chart.line)
        left.set_axisbelow(True)
        chart.name(left, chart.films[source]["film_title"])
    is_small = chart.spec["size"] == "column"
    for _, right in found:
        right.set_xlim(0, total * 1.9)
        right.xaxis.set_major_locator(MaxNLocator(2 if is_small else 3, steps=_STEPS))
        right.xaxis.set_major_formatter(FuncFormatter(lambda value, _: _tick(value)))
    chart.label(found[-1, 0], "Time in the film")
    chart.label(found[-1, 1], "Total (s)")
    chart.notes.append(("Groups" if track == "Groups" else f"Track “{track}”")
                       + ". Time in several sections of one word counts once; % of the time that is drawn")
    chart.count(rows, "section")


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
    words = [word for word in words if word[0] in spans]
    if len(words) < 2:
        raise _NoChart("This chart needs sections with at least two different words, best in "
                       "two tracks, for example the scale of the shot and the place")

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
        raise _NoChart("No word occurs in this section")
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
    bar.set_label("% of the time of the row" if percents else "Seconds together",
                  fontsize=chart.letters, color=chart.ink)
    bar.ax.tick_params(colors=chart.ink, labelsize=chart.letters * 0.9)
    bar.outline.set_visible(False)
    chart.notes.append("On the diagonal: the total time of the word. "
                       + ("Read along the row: of the time of this word, how much also has the "
                          "word of the column" if percents else "Elsewhere: the time in both"))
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
            raise _NoChart(f"“{measure_title(name)}” isn't known yet. Analyse the films first" +
                           (", with movement" if name == "motion" else ""))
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
        raise _NoChart("No shot or section has both measures")
    axes = chart.axes()[0, 0]
    few = list(rows)[:ROWS]
    for index, source in enumerate(rows):
        x = [float(row[spec["x"]]) for row in rows[source]]
        y = [float(row[spec["y"]]) for row in rows[source]]
        axes.plot(x, y, _SHAPES[index % len(_SHAPES)], color=chart.color_of(index),
                  markersize=3.8 * chart.line, markeredgecolor=chart.paper,
                  markeredgewidth=0.3 * chart.line, alpha=0.8,
                  label=_shorter(chart.films[source]["film_title"], 40)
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
    if spec["x"] == "duration_s" or spec["x"] in FEATURES:
        along = along[:1].lower() + along[1:]
    chart.title = f"{up} and {along}"
    if len(rows) > 1:
        chart.legend(axes, loc="best")
    every = [row for own in rows.values() for row in own]
    related = rank_correlation([row[spec["x"]] for row in every], [row[spec["y"]] for row in every])
    if related is not None:
        chart.notes.append(f"Rank correlation (Spearman) {number(related, 2)}, which says "
                           "something about these only")
    if left_out:
        chart.notes.append(f"{left_out} without both measures, or of unknown length, left out")
    chart.count(rows, "shot" if spec["unit"] == "shot" else "section")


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
            raise _NoChart("There is no group with a section. Make groups of long sections, for "
                           "example the two halves of a film")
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
            chart.notes.append(f"The first {ROWS} with shots")
            break
        parts = stats.equal_parts(
            [SimpleNamespace(start=row["start_frame"], end=row["end_frame"]) for row in shots],
            spec["parts"], chart.films[source]["fps"], start, end)
        own = stats.describe([row["duration_s"] for row in shots]).asl
        values = np.array([np.nan if part.asl is None else
                           part.asl / (own if spec["relative"] else 1) for part in parts])
        places = (np.arange(len(parts)) + 0.5) * 100 / len(parts)
        shade = chart.color_of(drawn, color)
        axes.plot(places, values, color=shade, linewidth=1.5 * chart.line,
                  linestyle=_DASHES[drawn % len(_DASHES)], marker=_SHAPES[drawn % len(_SHAPES)],
                  markersize=3.4 * chart.line, markeredgecolor=chart.paper,
                  markeredgewidth=0.3 * chart.line,
                  label=f"{_shorter(title, 60)}   n = {len(shots)}, ASL {number(own, 3)} s")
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
        raise _NoChart("This chart needs films or sections with at least two whole shots")
    axes.set_xlim(0, 100)
    axes.set_ylim(0, None)
    chart.upwards(axes)
    if spec["relative"]:
        axes.axhline(1, color=chart.ink, linewidth=0.5 * chart.line)
    axes.xaxis.set_major_locator(MaxNLocator(10, steps=_STEPS))
    chart.label(axes, f"Part of the {'section' if spec['of'] == 'groups' else 'film'} (%)",
                "Average shot length / that of the whole" if spec["relative"]
                else "Average shot length (s)")
    chart.legend(axes, loc="best")
    chart.notes.append(f"Each divided into {spec['parts']} equal parts; a shot across a border "
                       "counts in both, with its share")
    chart.count({source: list({row["shot_id"]: row for row in shots}.values())
                 for source, shots in used.items()})


_DRAW = {"shot_lengths": _shot_lengths, "lengths": _lengths, "groups": _groups,
         "feature": _feature, "ribbon": _ribbon, "categories": _categories,
         "together": _together, "scatter": _scatter, "rhythm": _rhythm}
