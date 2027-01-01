"""Tables back into a project: what would be new, what differs, and doing it.

Nothing is changed while reading.  :func:`plan` says what an import would do, so that it
can be shown first; :func:`apply` does it, as one step to undo.  Entries are recognised by
their id.  What is here and says something else is a :class:`Conflict`: it stays as it is
unless the user takes what the table says.  Nothing is ever deleted because a table doesn't
have it, except shots, which are taken over as a whole list or not at all.
"""

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

from lab import LabError, coding
from lab.model import (
    GEOMETRY, TRACK_KINDS, TRANSITIONS, Annotation, Category, Group, Measurement, Member, Shot,
    Track)
from lab.shot_lists import _number, _tags
from lab.shots import forget_detection
from lab.units import clock, parse_timecode
from utils.language import tr

# How each table is recognised, in the order in which one can refer to another
KINDS = {"codebook": {"kind", "name", "description"},
         "observations": {"type", "source_id", "track"},
         "shots": {"shot_id", "source_id"},
         "themes": {"theme_id", "source_id", "member_type"}}
# These are calculated from the others, so there is nothing to read in them
_CALCULATED = {"matrix": {"unit_id"}, "timeseries": {"source_id", "frame"},
               "topics": {"topic_id", "item_id", "source_id"},
               "films": {"source_id", "file_name", "frame_count"}}
_NAMES = {"start": "beginning", "end": "end", "category": "word", "source": "film",
          "note": "note", "more": tr("other values"), "found_at": tr("place where it was detected")}
_SHOWN = 60                     # letters of a value in a list of differences


@dataclass(frozen=True)
class Conflict:
    """Something that is here and in the table, but not the same."""

    id: str                             # of the item, or of the film whose shots differ
    title: str
    differences: tuple                  # (what, here, in the table), as text
    values: dict = field(default_factory=dict)
    shots: tuple | None = None          # instead of values: all shots of the film


@dataclass
class Plan:
    """What an import would do."""

    new: list = field(default_factory=list)         # items, each after those it refers to
    words: dict = field(default_factory=dict)       # track id -> ids of its new categories
    members: dict = field(default_factory=dict)     # group id -> its new members
    conflicts: list = field(default_factory=list)
    same: int = 0
    problems: list = field(default_factory=list)    # sentences for the user
    films: dict = field(default_factory=dict)       # unknown film id -> (title, rows)
    detected: bool = True               # the shots come from a project, not another program
    text: str = tr("Import table")      # what is undone

    def counts(self):
        """How many new items there are of each kind, by the name of the class."""
        return Counter(type(item).__name__ for item in self.new)

    def is_empty(self):
        return not (self.new or self.words or self.members or self.conflicts)


def kind_of(table):
    """Which of the project's tables this is, or "" for one of another program."""
    return next((kind for kind, needs in KINDS.items() if needs <= set(table.columns)), "")


def is_calculated(table):
    """Whether it is a table of the Lab that has nothing to import."""
    columns = set(table.columns)
    return not kind_of(table) and any(needs <= columns for needs in _CALCULATED.values())


def plan(project, tables, films=None):
    """What importing *tables* would do.  *films*: id in the table -> id in the project."""
    reader = _Reader(project, films or {})
    tables, order = list(tables), list(KINDS)
    unknown = [table.name for table in tables if not kind_of(table)]
    if unknown:
        raise LabError(tr("{unknown} isn't a table of a Lab project", unknown=unknown[0]))
    for table in sorted(tables, key=lambda table: order.index(kind_of(table))):
        getattr(reader, f"read_{kind_of(table)}")(table)
    return reader.finish()


def plan_shots(project, source_id, shots, problems=()):
    """What a list of shots from another program would do."""
    if not shots:
        raise LabError(tr("The list has no shots"))
    reader = _Reader(project, {})
    here = {(shot.start, shot.end): shot for shot in project.in_source("shots", source_id)}
    # A shot with the same frames stays the same one, with its note and its groups
    reader.take_shots(source_id, [
        replace(here[shot.start, shot.end],
                **{name: getattr(shot, name) for name in ("label", "note", "tags")
                   if getattr(shot, name)})
        if (shot.start, shot.end) in here else shot for shot in shots])
    result = reader.finish()
    result.problems[:0] = problems
    result.detected = False
    return result


def plan_subtitles(project, source_id, sections, name, problems=()):
    """What the subtitles of a film would do.  *sections*: see ``lab.subtitles.sections``.

    They come into the track of that name if it holds subtitles and has none of this film yet.
    """
    if not sections:
        raise LabError(tr("No subtitle is inside the film"))
    if not name.strip():
        raise LabError(tr("A track needs a name"))
    result = Plan(problems=list(problems), text=tr("Import subtitles"))
    name, names = name.strip(), {track.name for track in project.tracks.values()}
    track = next((track for track in project.tracks.values()
                  if track.name == name and coding.SUBTITLES in track.tags), None)
    if track is not None:
        here = [(item.start, item.end, item.label) for item in project.in_source(
            "annotations", source_id) if item.track == track.id]
        if here == list(sections):
            result.same = len(here)
            return result
        if here:                                    # another language or version
            track = None
    if track is None:
        number, own = 2, name
        while name in names:
            name, number = f"{own} {number}", number + 1
        track = Track(name=name, kind="text", tags=(coding.SUBTITLES,))
        result.new.append(track)
    result.new += [Annotation(source=source_id, track=track.id, start=start, end=end, label=text)
                   for start, end, text in sections]
    return result


def apply(history, wanted, take=()):
    """Do what a plan says; *take* has the ids of conflicts where the table is right.

    Returns sentences about what couldn't be done.
    """
    problems = []

    def attempt(work, *args, **values):
        try:
            work(*args, **values)
        except LabError as error:
            problems.append(str(error))
    project = history.project
    with history.group(wanted.text):
        # Shots that are replaced go first, and groups take their members at the end
        for conflict in wanted.conflicts:
            if conflict.id in take and conflict.shots is not None:
                _replace_shots(history, conflict)
        films = {item.source for item in wanted.new if isinstance(item, Shot)}
        films |= {conflict.id for conflict in wanted.conflicts
                  if conflict.shots is not None and conflict.id in take}
        if not wanted.detected:
            for source_id in films:
                forget_detection(history, source_id)
        words = [item for item in wanted.new if isinstance(item, Category)]
        for item in words:
            attempt(history.add, item)
        for track_id, added in wanted.words.items():
            added = [entry for entry in added if entry in project.categories]
            attempt(history.change, track_id,
                    categories=(*project.tracks[track_id].categories, *added))
        for item in wanted.new[len(words):]:    # they come first in the list
            attempt(history.add, item)
        for conflict in wanted.conflicts:
            if conflict.id in take and conflict.shots is None:
                attempt(history.change, conflict.id, **conflict.values)
        for group_id, members in wanted.members.items():
            fitting = [member for member in members
                       if not member.ref or project.find(member.ref) is not None]
            if len(fitting) < len(members):
                problems.append(tr("{value} sections weren't put in {name}: their shots weren't "
                                   "taken", value=len(members) - len(fitting),
                                   name=project.groups[group_id].name))
            attempt(coding.put_in, history, group_id, fitting)
    return problems


def _replace_shots(history, conflict):
    """Give a film exactly these shots.  Those that stay keep their id, and so their groups."""
    here = {shot.id for shot in history.project.in_source("shots", conflict.id)}
    wanted = {shot.id: shot for shot in conflict.shots}
    history.delete(*(here - set(wanted)))
    for shot in conflict.shots:
        if shot.id in here:
            history.change(shot.id, **{name: getattr(shot, name) for name in _SHOT})
        else:
            history.add(shot)


_SHOT = ("start", "end", "transition", "origin", "confidence", "found_at", "label", "note",
         "tags")


class _Reader:
    """Reads tables and compares them with the project."""

    def __init__(self, project, films):
        self.project = project
        self.result = Plan()
        self.films = films
        self.tracks, self.categories, self.groups = {}, {}, {}      # new ones, by id
        self.items = {}                 # new annotations and measurements
        self.shots = defaultdict(list)  # film -> its shots in the table
        self.shot_ids = {}
        self.seen = set()

    # -- the common part ----------------------------------------------------------------

    def rows(self, table):
        """``(what to call it, record)``."""
        for number, record in enumerate(table.records(), 2):
            yield tr("{name}, row {number}", name=table.name, number=number), record

    def problem(self, row, text):
        self.result.problems.append(f"{row}: {text}")

    def film(self, record):
        """The id of the film of a row; "" if it isn't known here."""
        name, title = record.get("source_id") or "", record.get("film_title") or ""
        sources = self.project.sources
        if name in self.films:
            return self.films[name] if self.films[name] in sources else ""
        if name in sources:
            return name
        same = [source.id for source in sources.values() if title and source.title == title]
        if len(same) == 1:
            return same[0]
        key = name or title
        if key in self.films and self.films[key] in sources:
            return self.films[key]
        _, rows = self.result.films.get(key, ("", 0))
        self.result.films[key] = title or name or tr("Without a name"), rows + 1
        return ""

    def span(self, row, record, source_id):
        """The first frame and the one after the last."""
        fps = self.project.sources[source_id].fps
        result = []
        for name in ("start", "end"):
            frame = record.get(f"{name}_frame")
            exact = record.get(f"{name}_s")
            if frame is not None:
                frame = _whole(frame, f"{name}_frame")
                if exact is not None and abs(float(_number(exact)) * float(fps) - frame) > 1:
                    self.problem(row, tr("the {names} is frame {frame}, but {exact} seconds is "
                                         "another one. The frame was used", names=_NAMES[name],
                                         frame=frame, exact=exact))
            elif exact is not None:
                frame = round(_number(exact) * fps)
            elif record.get(f"{name}_timecode"):
                frame = parse_timecode(record[f"{name}_timecode"], fps)
            else:
                raise LabError(tr("it has no {names}", names=_NAMES[name]))
            result.append(frame)
        return tuple(result)

    def compare(self, item, values):
        """Whether an item here says the same as the table; else it is a conflict."""
        different = tuple((_NAMES.get(name, name), self.show(name, getattr(item, name), item),
                           self.show(name, value, item))
                          for name, value in values.items()
                          if not _equal(getattr(item, name), value))
        if different:
            self.result.conflicts.append(Conflict(
                item.id, self.title_of(item), different, dict(values)))
        else:
            self.result.same += 1

    def title_of(self, item):
        project = self.project
        if not hasattr(item, "source"):
            return f"{type(item).__name__} “{item.title}”"
        category = project.categories.get(getattr(item, "category", ""))
        source = project.sources[item.source]
        name = item.label or (category.name if category else "") or item.title or tr("Section")
        return f"{name}, {source.title}, {clock(item.start, source.fps)}"

    def show(self, name, value, item):
        if name in ("start", "end") and hasattr(item, "source"):
            return tr("{clock} (frame {value})",
                      clock=clock(value, self.project.sources[item.source].fps), value=value)
        named = {"category": {**self.project.categories, **self.categories},
                 "track": {**self.project.tracks, **self.tracks}, "source": self.project.sources}
        found = named[name].get(value) if name in named else None
        text = found.title if found else "; ".join(value) if isinstance(value, tuple) else (
            "" if value is None else str(value))
        return (text if len(text) <= _SHOWN else text[:_SHOWN - 1] + "…") or "nothing"

    # -- the codebook -------------------------------------------------------------------

    def read_codebook(self, table):
        for row, record in self.rows(table):
            kind, name = record.get("kind"), record.get("name")
            try:
                if not name:
                    raise LabError(tr("it has no name"))
                if kind == "track":
                    self.track(record)
                elif kind == "category":
                    track_id = self.track({"id": record.get("track_id"),
                                           "name": record.get("track"),
                                           "track_kind": record.get("track_kind")}, True)
                    self.category(track_id, record)
                elif kind == "group":
                    self.group(record)
                else:
                    raise LabError(tr("“{kind}” isn't a track, category or group", kind=kind))
            except LabError as error:
                self.problem(row, error)

    def track(self, record, only_find=False):
        """The id of a track, new or known."""
        track_id, name = record.get("id"), record.get("name")
        known = {**self.project.tracks, **self.tracks}
        found = known.get(track_id) or next(
            (track for track in known.values() if track.name == name), None)
        if found is None:
            if not name:
                raise LabError(tr("it has no track"))
            kind = record.get("track_kind") or "category"
            if kind not in TRACK_KINDS:
                raise LabError(tr("“{kind}” isn't a kind of track", kind=kind))
            found = Track(name=name, kind=kind, **self.common(record, track_id))
            self.tracks[found.id] = found
        elif not only_find and found.id in self.project.tracks:
            self.compare(found, _given(record, {"name": "name", "note": "description"}))
        return found.id

    def category(self, track_id, record):
        track = self.project.tracks.get(track_id) or self.tracks[track_id]
        known = {**self.project.categories, **self.categories}
        own = [known[entry] for entry in (*track.categories,
                                          *self.result.words.get(track_id, ()))]
        found = next((entry for entry in own if entry.id == record.get("id")), None) or next(
            (entry for entry in own if entry.name == record["name"]), None)
        if found is None:
            if track.kind != "category":
                raise LabError(tr("{name} has free text, not a list of words", name=track.name))
            found = Category(name=record["name"], color=record.get("color") or "",
                             key=record.get("key") or "", **self.common(record, record.get("id")))
            self.categories[found.id] = found
            self.result.words.setdefault(track_id, []).append(found.id)
        elif found.id in self.project.categories:
            self.compare(found, _given(record, {"name": "name", "color": "color", "key": "key",
                                                "note": "description"}))
        return found.id

    def group(self, record):
        known = {**self.project.groups, **self.groups}
        found = known.get(record.get("id")) or next(
            (group for group in known.values() if group.name == record["name"]), None)
        if found is None:
            found = Group(name=record["name"], code=record.get("code") or "",
                          color=record.get("color") or "", key=record.get("key") or "",
                          **self.common(record, record.get("id")))
            self.groups[found.id] = found
        elif found.id in self.project.groups:
            self.compare(found, _given(record, {"name": "name", "code": "code", "color": "color",
                                                "key": "key", "note": "description"}))
        return found.id

    def common(self, record, item_id=None):
        """What all items have, with a new id if this one is taken or missing."""
        values = {"label": record.get("label") or "", "tags": _tags(record.get("tags")),
                  "note": record.get("note") or record.get("description") or ""}
        values |= {name: record[name] for name in ("created", "modified") if record.get(name)}
        if item_id and item_id not in self.seen and self.project.find(item_id) is None:
            values["id"] = item_id
            self.seen.add(item_id)
        return values

    # -- sections and measurements ------------------------------------------------------

    def read_observations(self, table):
        rows = defaultdict(list)        # a measurement has one for each value
        for row, record in self.rows(table):
            key = record.get("item_id")
            if not key or record.get("type") == "annotation":
                key = row               # copied rows of a section are new sections
            rows[key].append((row, record))
        worded = {record.get("track") for _, record in self.rows(table)
                  if record.get("category")}
        found = set()
        for entries in rows.values():
            row, record = entries[0]
            source_id = self.film(record)
            if not source_id:
                continue
            try:
                if record.get("type") == "annotation":
                    kind = "category" if record.get("track") in worded else "text"
                    self.annotation(row, {**record, "track_kind": kind}, source_id, found)
                else:
                    self.measurement(row, entries, source_id)
            except LabError as error:
                self.problem(row, error)

    def annotation(self, row, record, source_id, found):
        start, end = self.span(row, record, source_id)
        track_id = self.track({"id": record.get("track_id"), "name": record.get("track"),
                               "track_kind": record["track_kind"]}, True)
        category = self.word(row, record, track_id) if record.get("category") else ""
        values = {"source": source_id, "track": track_id, "category": category,
                  "start": start, "end": end,
                  **_given(record, {"label": "label", "note": "note", "tags": "tags"})}
        origin = {"origin": record.get("origin") or "manual",
                  "confidence": _amount(record.get("confidence") or "1")}
        item_id = record.get("item_id")
        here = self.project.annotations.get(item_id)
        if here is not None and item_id not in found:
            found.add(item_id)
            if record.get("origin") and origin["origin"] != here.origin:
                values |= origin        # else a word that was changed in it says who did it
            self.check(replace(here, **values))
            self.compare(here, values)
            return
        if item_id in found:
            self.problem(row, tr("its item_id was in an earlier row too. It becomes a new section"))
        elif not item_id and any(
                (item.source, item.track, item.category, item.start, item.end)
                == (source_id, track_id, category, start, end)
                for item in (*self.project.annotations.values(), *self.items.values())
                if isinstance(item, Annotation)):
            self.result.same += 1
            return
        found.add(item_id)
        item = Annotation(source=source_id, track=track_id, category=category, start=start,
                          end=end, **origin, **self.common(record, item_id))
        self.check(item)
        self.items[item.id] = item

    def word(self, row, record, track_id):
        """The category of a row.  Its name counts more than its id: names are edited."""
        name, category_id = record["category"], record.get("category_id")
        track = self.project.tracks.get(track_id) or self.tracks[track_id]
        known = {**self.project.categories, **self.categories}
        own = [known[entry] for entry in (*track.categories,
                                          *self.result.words.get(track_id, ()))]
        same = next((entry.id for entry in own if entry.name == name), None)
        if same is None:
            same = next((entry.id for entry in own if entry.id == category_id), None)
            if same is not None:
                self.problem(row, tr("{name} has no word “{name2}”. “{name3}” was used, which "
                                     "has the same category_id", name=track.name, name2=name,
                                     name3=known[same].name))
        return same or self.category(track_id, {"id": category_id, "name": name})

    def measurement(self, row, entries, source_id):
        record, kind = entries[0][1], entries[0][1].get("type")
        if kind not in GEOMETRY:
            raise LabError(tr("“{kind}” isn't a kind of measurement", kind=kind))
        main, more = record, {}
        for _, other in entries:
            name = other.get("measure") or kind
            if name == kind:
                main = other
            else:
                more[name.split(".", 1)[-1]] = [_amount(other.get("value")),
                                                other.get("unit") or "",
                                                _amount(other.get("uncertainty"))]
        values = {"source": source_id, "kind": kind,
                  "geometry": self.geometry(row, record, kind, source_id),
                  "value": _amount(main.get("value")), "unit": main.get("unit") or "",
                  "uncertainty": _amount(main.get("uncertainty")),
                  "method": main.get("method") or "",
                  **_given(record, {"label": "label", "note": "note", "tags": "tags"})}
        if more:
            values["more"] = more
        here = self.project.measurements.get(record.get("item_id"))
        if here is not None:
            self.check(replace(here, **values))
            self.compare(here, values)
            return
        item = Measurement(**{**values, **self.common(record, record.get("item_id"))})
        self.check(item)
        self.items[item.id] = item

    def geometry(self, row, record, kind, source_id):
        if record.get("geometry"):
            try:
                shape = json.loads(record["geometry"])
            except ValueError:
                shape = None
            if not isinstance(shape, dict):
                raise LabError(tr("its geometry can't be read"))
            return shape
        start, end = self.span(row, record, source_id)
        known = {"start": start, "end": end, "frame": start,
                 **{name: _amount(record.get(name)) for name in ("x", "y", "width", "height")}}
        if any(known.get(name) is None for name in GEOMETRY[kind]):
            raise LabError(tr("it doesn't say where it was measured"))
        return {name: known[name] for name in GEOMETRY[kind]}

    def check(self, item):
        """Complain if it doesn't fit its film.  Tracks may still be on their way."""
        source = self.project.sources[item.source]
        if item.end > source.frame_count:
            raise LabError(tr("it goes to frame {end}, but {title} has {frame_count}", end=item.end,
                              title=source.title, frame_count=source.frame_count))
        if isinstance(item, Measurement):
            self.project.check(item)

    # -- shots --------------------------------------------------------------------------

    def read_shots(self, table):
        partial = 0
        for row, record in self.rows(table):
            source_id = self.film(record)
            if not source_id:
                continue
            try:
                start, end = self.span(row, record, source_id)
                transition = record.get("transition") or "cut"
                here = self.project.shots.get(record.get("shot_id"))
                found = record.get("found_at_frame")
                common = self.common(record, record.get("shot_id"))
                if here is not None and here.id not in self.seen and here.source == source_id:
                    common = {**common, "id": here.id, "created": here.created,
                              "modified": here.modified}
                    self.seen.add(here.id)
                shot = Shot(source=source_id, start=start, end=end,
                            transition=transition if transition in TRANSITIONS else "cut",
                            origin=record.get("origin") or "manual",
                            confidence=_amount(record.get("confidence") or "1"),
                            found_at=None if found is None else _whole(found, "found_at_frame"),
                            **common)
                self.check(shot)
            except LabError as error:
                self.problem(row, error)
                continue
            partial += record.get("partial") == "yes"
            self.shots[source_id].append((row, shot))
            if record.get("shot_id"):
                self.shot_ids[record["shot_id"]] = shot.id
        settings = self.project.analysis_settings
        if partial and not settings:
            self.result.problems.append(
                tr("{partial} shots begin or end where the film wasn't analysed. This project "
                   "doesn't know that, and counts them as whole", partial=partial))
        for source_id, entries in self.shots.items():
            shots, last = [], 0
            for row, shot in sorted(entries, key=lambda entry: (entry[1].start, entry[1].end)):
                if shot.start < last:
                    self.problem(row, tr("it begins before the shot before it has ended"))
                    continue
                shots.append(shot)
                last = shot.end
            self.take_shots(source_id, shots)

    def take_shots(self, source_id, shots):
        here = self.project.in_source("shots", source_id)
        if not here:
            self.items.update({shot.id: shot for shot in shots})
            return
        known = {shot.id: shot for shot in here}
        added = sum(shot.id not in known for shot in shots)
        gone = len(set(known) - {shot.id for shot in shots})
        moved = sum(shot.id in known and any(
            not _equal(getattr(known[shot.id], name), getattr(shot, name)) for name in _SHOT)
            for shot in shots)
        if not (added or gone or moved):
            self.result.same += len(shots)
            return
        self.result.conflicts.append(Conflict(
            source_id, tr("The shots of {title}", title=self.project.sources[source_id].title),
            ((tr("number of shots"), str(len(here)), str(len(shots))),
             (tr("not in the other"), str(gone), str(added)),
             (tr("with differences"), str(moved), str(moved))), shots=tuple(shots)))

    # -- groups -------------------------------------------------------------------------

    def read_themes(self, table):
        for row, record in self.rows(table):
            source_id = self.film(record)
            if not source_id:
                continue
            try:
                if not record.get("theme"):
                    raise LabError(tr("it has no group"))
                group_id = record.get("theme_id")
                if group_id not in self.project.groups and group_id not in self.groups:
                    group_id = self.group({"id": group_id, "name": record["theme"],
                                           "code": record.get("code"),
                                           "color": record.get("color")})
                member = self.member(row, record, source_id)
            except LabError as error:
                self.problem(row, error)
                continue
            group = self.project.groups.get(group_id) or self.groups[group_id]
            if coding.is_in(group, member):
                self.result.same += 1
            else:
                self.result.members.setdefault(group_id, []).append(member)

    def member(self, row, record, source_id):
        start, end = self.span(row, record, source_id)
        kind, ref = record.get("member_type") or "span", record.get("item_id") or ""
        if kind != "span":
            ref = self.shot_ids.get(ref, ref)
            item = self.items.get(ref) or self.project.find(ref) or next(
                (shot for conflict in self.result.conflicts for shot in conflict.shots or ()
                 if shot.id == ref), None)
            if item is not None and getattr(item, "source", None) == source_id:
                return coding.member_for(item)
            self.problem(row, tr("what it refers to isn't in the project. Only its time was kept"))
        if end > self.project.sources[source_id].frame_count:
            raise LabError(tr("it goes on after the end of the film"))
        return coding.span_member(source_id, start, end)

    # -- the end ------------------------------------------------------------------------

    def finish(self):
        """Put new words in new tracks and new members in new groups."""
        result = self.result
        for track_id in list(self.tracks):
            added = result.words.pop(track_id, ())
            self.tracks[track_id] = replace(self.tracks[track_id], categories=tuple(added))
        for group_id in list(self.groups):
            members = tuple(dict.fromkeys(result.members.pop(group_id, ())))
            fitting = tuple(member for member in members if not member.ref or member.ref in
                            self.items or self.project.find(member.ref) is not None)
            self.groups[group_id] = replace(self.groups[group_id], members=fitting)
            waiting = [member for member in members if member not in fitting]
            if waiting:                 # shots that come only if the user takes them
                result.members[group_id] = waiting
        result.new = [*self.categories.values(), *self.tracks.values(), *self.items.values(),
                      *self.groups.values()]
        return result


# -- cells --------------------------------------------------------------------------------


def _given(record, names):
    """The fields that the table has a column for; the others stay as they are."""
    return {name: _tags(record[column]) if name == "tags" else record[column] or ""
            for name, column in names.items() if column in record}


def _whole(text, name):
    value = _number(text)
    if value != int(value):
        raise LabError(tr("{name} is {words}, which isn't a whole number", name=name, words=text))
    return int(value)


def _amount(text):
    return None if text is None else float(_number(text))


def _equal(first, second):
    """The same, apart from the last digits that a spreadsheet drops."""
    if isinstance(first, bool) or isinstance(second, bool):
        return first is second
    if isinstance(first, (int, float)) and isinstance(second, (int, float)):
        return math.isclose(first, second, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(first, dict) and isinstance(second, dict):
        return first.keys() == second.keys() and all(
            _equal(first[name], second[name]) for name in first)
    if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
        return len(first) == len(second) and all(map(_equal, first, second))
    return first == second
