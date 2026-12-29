"""Plain tables of a project, and CSV files that spreadsheets and R read alike.

Units are in the names of the columns.  Blank means "not known", never zero.
"""

import csv
import io
import json
import math
import os
import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from lab import LabError
from lab.measure import merged
from lab.shots import is_partial
from lab.topics import NAMES, topics as topics_of
from lab.units import percent, seconds, timecode
from utils.language import tr

# Words of the researcher: a spreadsheet must not run them as a formula
_FREE_TEXT = ("label", "note", "tags", "track", "category", "theme", "topic", "code", "name",
              "film_title", "file_name", "director", "archive", "description")
_FORMULA = re.compile(r"'*[=+@-]")

_FILM = ("source_id", "film_title")
_SPAN = ("start_frame", "end_frame", "start_s", "end_s", "duration_s",
         "start_timecode", "end_timecode")

OBSERVATIONS = (
    "item_id", "type", *_FILM, "track", "category", "track_id", "category_id", *_SPAN,
    "measure", "value", "unit",
    "uncertainty", "method", "x", "y", "width", "height", "origin", "confidence", "label",
    "note", "tags", "created", "modified", "geometry")
SHOTS = ("shot_id", *_FILM, "number", *_SPAN, "transition", "origin", "confidence",
         "partial", "label", "note", "tags", "created", "modified", "found_at_frame")
THEMES = ("theme_id", "theme", "code", "color", "member", "member_type", "item_id", *_FILM,
          *_SPAN, "share_of_film_percent", "label", "note")
TOPICS = ("topic_id", "topic", "code", "color", "item_id", *_FILM, *_SPAN,
          "share_of_film_percent", "origin")
FILMS = ("source_id", "film_title", "file_name", "director", "year", "archive", "fps",
         "frame_count", "duration_s", "width_px", "height_px", "pixel_aspect",
         "times_are_approximate", "fingerprint", "note")
CODEBOOK = ("kind", "id", "name", "code", "color", "key", "track_id", "track", "track_kind",
            "description", "tags", "created", "modified")

COMBINE = {"mean": np.mean, "median": np.median, "lowest": np.min, "highest": np.max,
           "variation": np.std}
SCALES = {"none": "", "0-1": " (0-1)", "z": " (z)"}
_PLACES = ("number", "start_s")         # say where a row is, not how it is


@dataclass
class Table:
    """Rows in a fixed order of columns."""

    name: str
    columns: tuple
    rows: list                     # each as long as columns

    @classmethod
    def of(cls, name, columns, records):
        return cls(name, tuple(columns),
                   [[record.get(column) for column in columns] for record in records])

    def records(self):
        return [dict(zip(self.columns, row)) for row in self.rows]

    def column(self, name):
        index = self.columns.index(name)
        return [row[index] for row in self.rows]


# -- the tables ---------------------------------------------------------------------


def _film(source):
    return {"source_id": source.id, "film_title": source.title}


def _span(start, end, source):
    fps = source.fps
    return {"start_frame": start, "end_frame": end, "start_s": seconds(start, fps),
            "end_s": seconds(end, fps), "duration_s": seconds(end - start, fps),
            "start_timecode": timecode(start, fps), "end_timecode": timecode(end, fps)}


def _common(item):
    return {"label": item.label, "note": item.note, "tags": "; ".join(item.tags),
            "created": item.created, "modified": item.modified}


def _by_film(project, *names):
    """Items with their film, film by film and in order of time."""
    for source in project.sources.values():
        items = [item for name in names for item in project.in_source(name, source.id)]
        for item in sorted(items, key=lambda item: (item.start, item.end)):
            yield source, item


def observations(project):
    """One row per value: a section has one row, a measurement one for each result.

    Rows with the same ``item_id`` belong together.
    """
    records = []
    for source, item in _by_film(project, "annotations", "measurements"):
        base = {"item_id": item.id, **_film(source), **_span(item.start, item.end, source),
                **_common(item)}
        if hasattr(item, "track"):
            category = project.categories.get(item.category)
            records.append({**base, "type": "annotation",
                            "track": project.tracks[item.track].name,
                            "category": category.name if category else None,
                            "track_id": item.track, "category_id": item.category or None,
                            "origin": item.origin, "confidence": item.confidence})
            continue
        shape = item.geometry
        base |= {"type": item.kind, "method": item.method,
                 "geometry": json.dumps(shape, sort_keys=True),
                 **{name: shape.get(name) for name in ("x", "y", "width", "height")}}
        records.append({**base, "measure": item.kind, "value": item.value, "unit": item.unit,
                        "uncertainty": item.uncertainty})
        for name, (value, unit, uncertainty) in item.more.items():
            records.append({**base, "measure": f"{item.kind}.{name}", "value": value,
                            "unit": unit, "uncertainty": uncertainty})
    return Table.of("observations", OBSERVATIONS, records)


def films(project):
    return Table.of("films", FILMS, [
        {"source_id": s.id, "film_title": s.title, "file_name": s.name, "director": s.director,
         "year": s.year, "archive": s.archive, "fps": float(s.fps),
         "frame_count": s.frame_count, "duration_s": seconds(s.frame_count, s.fps),
         "width_px": s.width, "height_px": s.height, "pixel_aspect": float(s.pixel_aspect),
         "times_are_approximate": s.variable_rate, "fingerprint": s.fingerprint,
         "note": s.note} for s in project.sources.values()])


def codebook(project):
    """What every track, category and group means."""
    def words(kind, item, **values):
        return {**_common(item), "kind": kind, "id": item.id, "name": item.name,
                "description": item.note, **values}
    records = []
    for track in project.tracks.values():
        own = {"track_id": track.id, "track": track.name, "track_kind": track.kind}
        records.append(words("track", track, **own))
        records += [words("category", entry, color=entry.color, key=entry.key, **own)
                    for entry in map(project.categories.get, track.categories)]
    records += [words("group", group, code=group.code, color=group.color, key=group.key)
                for group in project.groups.values()]
    return Table.of("codebook", CODEBOOK, records)


def shots(project, features=None):
    """One row per shot, with the mean of each feature.  *features*: see :func:`matrix`.

    A *partial* shot begins or ends where the film wasn't analysed: it may be longer.
    """
    names = _feature_names(features)
    records, numbers = [], defaultdict(int)
    for source, shot in _by_film(project, "shots"):
        numbers[source.id] += 1
        records.append({
            "shot_id": shot.id, **_film(source), "number": numbers[source.id],
            **_span(shot.start, shot.end, source), "transition": shot.transition,
            "origin": shot.origin, "confidence": shot.confidence,
            "partial": is_partial(project, shot), "found_at_frame": shot.found_at,
            **_common(shot),
            **means(features, names, source.id, shot.start, shot.end)})
    return Table.of("shots", (*SHOTS, *names), records)


def themes(project, features=None):
    """One row for each section of each theme, across all films, with the mean features."""
    names = _feature_names(features)
    records = []
    for group in project.groups.values():
        for number, member in enumerate(group.members, 1):
            source = project.sources[member.source]
            start, end = project.span_of(member)
            item = project.find(member.ref) if member.ref else None
            records.append({
                "theme_id": group.id, "theme": group.name, "code": group.code,
                "color": group.color, "member": number, "member_type": member.type,
                "item_id": member.ref or None, **_film(source), **_span(start, end, source),
                "share_of_film_percent": percent(end - start, source.frame_count),
                "label": item.label if item else "", "note": item.note if item else "",
                **means(features, names, source.id, start, end)})
    return Table.of("themes", (*THEMES, *names), records)


def topics(project, key=NAMES, features=None):
    """One row for each section of each topic: what has the same name, in all films.

    *key*: see ``lab.topics.topics``.
    """
    names = _feature_names(features)
    records = []
    for topic in topics_of(project, key):
        for part in topic.stretches:
            source = project.sources[part.source]
            section = project.annotations.get(part.item)
            records.append({
                "topic_id": topic.id, "topic": topic.name, "code": topic.code,
                "color": topic.color, "item_id": part.item or None, **_film(source),
                **_span(part.start, part.end, source),
                "share_of_film_percent": percent(part.end - part.start, source.frame_count),
                "origin": section.origin if section else None,
                **means(features, names, source.id, part.start, part.end)})
    return Table.of("topics", (*TOPICS, *names), records)


def timeseries(project, features, step=1):
    """One row per *step* frames of each film, one column per feature (its mean)."""
    if step < 1:
        raise LabError(tr("A time step is at least one frame"))
    names = _feature_names(features)
    records = []
    for source in project.sources.values():
        if source.id not in (features or {}):
            continue
        columns = [_binned(features[source.id].get(name), source.frame_count, step)
                   for name in names]
        for number, values in enumerate(zip(*columns)):
            start = number * step
            records.append({
                **_film(source), "frame": start, "time_s": seconds(start, source.fps),
                **dict(zip(names, values))})
    return Table.of("timeseries", (*_FILM, "frame", "time_s", *names), records)


def _binned(values, count, step):
    """The mean of every *step* values, None where nothing is known."""
    padded = np.full(-(-count // step) * step, np.nan)
    if values is not None:
        padded[:min(count, len(values))] = values[:count]
    bins = padded.reshape(-1, step)
    known = ~np.isnan(bins)
    number = known.sum(axis=1)
    total = np.where(known, bins, 0.0).sum(axis=1)
    return [float(t / n) if n else None for t, n in zip(total, number)]


# -- matrix -------------------------------------------------------------------------


def matrix(project, unit="shot", features=None, yes_no=False, sources=None, combine="mean"):
    """One row per unit of analysis, one column per feature, category and theme.

    *unit* is "shot", the id of a track (one row for each of its sections) or a
    number of seconds.  *features* is source id -> name -> one value per frame, with
    NaN where there is none; *combine* (see COMBINE) makes one value of those in a unit.

    A cell of a category is the share of the unit that it covers, 0 to 1, or with
    *yes_no* whether it occurs.  It stays blank if the track has nothing in the
    whole unit: nobody has coded it.  A theme is blank in films where it has no
    section at all.
    """
    names = _feature_names(features)
    coded = _category_spans(project)
    themed = _theme_spans(project)
    columns = [*names, *(name for _, name, _ in coded), *(name for name, _ in themed)]
    records = []
    for source in project.sources.values():
        if sources is not None and source.id not in sources:
            continue
        units = _units(project, source, unit)
        bounds = np.array([span for _, *span in units], np.int64).reshape(-1, 2)
        shares = []
        for track_spans, name, spans in coded:
            seen = _shares(track_spans.get(source.id, ()), bounds) > 0
            shares.append((name, seen, _shares(spans.get(source.id, ()), bounds).tolist()))
        for name, spans in themed:
            if source.id in spans:
                shares.append((name, np.ones(len(units), bool),
                               _shares(spans[source.id], bounds).tolist()))
        for place, (item_id, start, end) in enumerate(units):
            record = {"unit_id": item_id, **_film(source), "number": place + 1,
                      "start_s": seconds(start, source.fps),
                      "duration_s": seconds(end - start, source.fps),
                      **means(features, names, source.id, start, end, combine)}
            for name, seen, values in shares:
                if seen[place]:
                    record[name] = values[place] > 0 if yes_no else values[place]
            records.append(record)
    return Table.of("matrix", ("unit_id", *_FILM, "number", "start_s", "duration_s", *columns),
                    records)


def _units(project, source, unit):
    if unit == "shot":
        return [(shot.id, shot.start, shot.end) for shot in project.in_source("shots", source.id)]
    if unit in project.tracks:
        return [(item.id, item.start, item.end)
                for item in project.in_source("annotations", source.id) if item.track == unit]
    if isinstance(unit, (int, float)) and unit > 0:
        result, number, start = [], 1, 0
        while start < source.frame_count:
            # From the start each time, so that rounding doesn't add up
            end = max(start + 1, min(source.frame_count, round(number * unit * source.fps)))
            result.append((f"{source.id}:{number}", start, end))
            start, number = end, number + 1
        return result
    raise LabError(tr("“{unit}” can't be a row of the matrix", unit=unit))


def _category_spans(project):
    """For each category: spans of its whole track and its own, by film."""
    result, taken = [], set()
    for track in project.tracks.values():
        whole, single = defaultdict(list), defaultdict(lambda: defaultdict(list))
        for item in project.annotations.values():
            if item.track == track.id and item.category:
                whole[item.source].append((item.start, item.end))
                single[item.category][item.source].append((item.start, item.end))
        for category in track.categories:
            name = _unique(f"{track.name}={project.categories[category].name}", taken)
            result.append((whole, name, single[category]))
    return result


def _theme_spans(project):
    result, taken = [], set()
    for group in project.groups.values():
        spans = defaultdict(list)
        for member in group.members:
            spans[member.source].append(project.span_of(member))
        result.append((_unique(f"theme={group.name}", taken), spans))
    return result


def _unique(name, taken):
    """Two themes may have the same name, two columns not."""
    number, result = 1, name
    while result in taken:
        number += 1
        result = f"{name} ({number})"
    taken.add(result)
    return result


def _shares(spans, bounds):
    """How much of each unit the spans cover, 0 to 1.  *bounds*: a start and end per unit."""
    known = np.array(merged(spans), np.int64).reshape(-1, 2)
    if not len(known):
        return np.zeros(len(bounds))
    before = np.concatenate([[0], np.cumsum(known[:, 1] - known[:, 0])])

    def until(frames):
        """Frames in the spans before each of these."""
        place = np.searchsorted(known[:, 0], frames, "right")
        inside = np.maximum(place - 1, 0)
        over = np.maximum(known[inside, 1] - frames, 0)
        return before[place] - np.where(place > 0, over, 0)
    return (until(bounds[:, 1]) - until(bounds[:, 0])) / (bounds[:, 1] - bounds[:, 0])


def _feature_names(features):
    names = []
    for series in (features or {}).values():
        names += [name for name in series if name not in names]
    return names


def means(features, names, source_id, start, end, combine="mean"):
    """``name -> value`` of a section, None for what isn't known of any of its frames."""
    if combine not in COMBINE:
        raise LabError(tr("“{combine}” isn't a way to combine values", combine=combine))
    series = (features or {}).get(source_id, {})
    return {name: _combined(series.get(name), start, end, COMBINE[combine]) for name in names}


def _combined(values, start, end, work):
    """Of the known values.  Every frame lasts equally long, so this weighs by time."""
    if values is None:
        return None
    part = np.asarray(values[start:end], dtype=np.float64)
    part = part[~np.isnan(part)]
    return float(work(part)) if len(part) else None


def scaled(table, scale, rename=True):
    """The numbers of each column on a common scale, so that columns can be compared.

    "0-1": from the lowest to the highest value of the column.  "z": how many standard
    deviations (of the population) above its mean.  Blank cells stay blank and don't
    count.  A column without differences becomes 0.  *rename* adds the scale to the
    names of the columns, whose units don't hold any more.
    """
    if scale not in SCALES:
        raise LabError(tr("“{scale}” isn't a scale", scale=scale))
    if scale == "none":
        return table
    columns, names = list(zip(*table.rows)), list(table.columns)
    for index, (name, cells) in enumerate(zip(table.columns, columns)):
        known = [float(cell) for cell in cells if is_number(cell)]
        if name in _PLACES or not known or any(isinstance(cell, str) for cell in cells):
            continue
        low, size = ((min(known), max(known) - min(known)) if scale == "0-1"
                     else (float(np.mean(known)), float(np.std(known))))
        flat = size <= 1e-12 * max(map(abs, known))
        columns[index] = [None if not is_number(cell) else 0.0 if flat else
                          (float(cell) - low) / size for cell in cells]
        names[index] += SCALES[scale] if rename else ""
    return Table(table.name, tuple(names), [list(row) for row in zip(*columns)])


def is_number(value):
    """Whether a cell can be calculated with: not blank, not a word."""
    return isinstance(value, (bool, int, float, np.number)) and value == value


# -- files --------------------------------------------------------------------------


def to_csv(table, delimiter=","):
    """The table as text; numbers are written in full."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow([_text(name, True) for name in table.columns])
    free = [column in _FREE_TEXT for column in table.columns]
    for row in table.rows:
        writer.writerow([_text(value, is_free) for value, is_free in zip(row, free)])
    return out.getvalue()


def write_csv(table, path, delimiter=","):
    """UTF-8 with a mark at the start, without which Excel spoils accents."""
    _write(path, to_csv(table, delimiter), "utf-8-sig")


def write_json(table, path):
    """The table as a list of objects, with null where nothing is known."""
    rows = [{name: value.item() if isinstance(value, np.generic) else
             None if value != value else value for name, value in record.items()}
            for record in table.records()]
    _write(path, json.dumps({"table": table.name, "columns": table.columns, "rows": rows},
                            ensure_ascii=False, indent=1) + "\n", "utf-8")


def write(table, path):
    """CSV, TSV or JSON, by the ending of *path*."""
    ending = os.path.splitext(path)[1].lower()
    if ending == ".json":
        write_json(table, path)
    elif ending in (".csv", ".tsv"):
        write_csv(table, path, "\t" if ending == ".tsv" else ",")
    else:
        raise LabError(tr("Tables are saved as CSV, TSV or JSON"))


def _write(path, text, encoding):
    partial = path + ".partial"
    try:
        with open(partial, "w", encoding=encoding, newline="") as file:
            file.write(text)
        os.replace(partial, path)
    except OSError as error:
        raise LabError(tr("The table can't be saved: {value}",
                          value=error.strerror or error)) from None
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def _text(value, free):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, (float, np.floating)):
        return repr(float(value))
    text = str(value)
    return "'" + text if free and _FORMULA.match(text) else text


def read_csv(path, delimiter=None):
    """A table from a CSV or TSV file.  Every cell is text; blank ones are None."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as file:
            text = file.read()
    except UnicodeDecodeError:          # from an older spreadsheet
        with open(path, encoding="cp1252", errors="replace", newline="") as file:
            text = file.read()
    except OSError as error:
        raise LabError(tr("The table can't be opened: {value}",
                          value=error.strerror or error)) from None
    if delimiter is None:
        first = text.split("\n", 1)[0]
        delimiter = max(",;\t", key=first.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not rows:
        raise LabError(tr("The table is empty"))
    columns = tuple(_untext(name, True) or "" for name in rows[0])
    free = [column in _FREE_TEXT for column in columns]
    result = []
    for row in rows[1:]:
        if not any(row):
            continue
        row += [""] * (len(columns) - len(row))
        result.append([_untext(value, is_free) for value, is_free in zip(row, free)])
    return Table(os.path.splitext(os.path.basename(path))[0], columns, result)


def read(path):
    """A table from a file, by its ending.  Every cell is text, as in :func:`read_csv`."""
    return read_json(path) if path.lower().endswith(".json") else read_csv(path)


def read_json(path):
    """A table that :func:`write_json` made, or any list of objects."""
    try:
        with open(path, encoding="utf-8-sig") as file:
            document = json.load(file)
    except OSError as error:
        raise LabError(tr("The table can't be opened: {value}",
                          value=error.strerror or error)) from None
    except ValueError:
        raise LabError(tr("The table is damaged and can't be read")) from None
    rows = document.get("rows") if isinstance(document, dict) else document
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise LabError(tr("The file has no table that can be read"))
    columns = tuple(dict.fromkeys(str(name) for row in rows for name in row))
    return Table(os.path.splitext(os.path.basename(path))[0], columns,
                 [[_text(row.get(name), False) or None for name in columns] for row in rows])


def _untext(text, free):
    if free and text.startswith("'") and _FORMULA.match(text):
        text = text[1:]
    return text or None
