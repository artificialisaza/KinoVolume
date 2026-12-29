"""Giving sections of a film a word of a track, or a place in a theme.

In one track every moment has one word at most, like a tier in ELAN: a new section takes
the time it needs from those it covers.  Themes may overlap.
"""

from lab import LabError
from lab.model import Annotation, Category, Group, Member, Shot, Track
from utils.language import tr

#: Safe for the usual kinds of colour blindness (Okabe and Ito), lightened for grey
PALETTE = ("#e69f00", "#56b4e9", "#1fbf92", "#f0e442", "#4f8fd0", "#e8743b", "#cc79a7",
           "#b0b0b0", "#8c7ae6", "#a8d65c", "#6fd3d0", "#b98252", "#f4b8d4", "#7c9c4a")


def next_color(project):
    """A colour of the palette that is used least, also across tracks and themes."""
    used = [item.color.lower() for item in (*project.groups.values(),
                                            *project.categories.values())]
    return min(PALETTE, key=lambda color: used.count(color))


# -- tracks -------------------------------------------------------------------------


def add_track(history, name, kind="category"):
    names = {track.name for track in history.project.tracks.values()}
    number, unique = 1, name
    while unique in names:
        number += 1
        unique = f"{name} {number}"
    track = Track(name=unique, kind=kind)
    history.add(track, text=tr("Add track"))
    return track


def add_category(history, track_id, name, color="", key=""):
    """A new word at the end of a track's list."""
    project = history.project
    track = project.tracks[track_id]
    if track.kind != "category":
        raise LabError(tr("{name} has free text, not a list of words", name=track.name))
    if any(project.categories[other].name == name for other in track.categories):
        raise LabError(tr("{name} has “{name2}” already", name=track.name, name2=name))
    category = Category(name=name, color=color or next_color(project),
                        key=key or free_key(project, track_id))
    with history.group(tr("Add category")):
        history.add(category)
        history.change(track_id, categories=(*track.categories, category.id))
    return category


def free_key(project, track_id):
    """The first digit that no word of this track uses."""
    used = {project.categories[other].key for other in project.tracks[track_id].categories}
    return next((key for key in "1234567890" if key not in used), "")


def uses(project, category_id):
    """How many sections have a word."""
    return sum(item.category == category_id for item in project.annotations.values())


def category_for_key(project, track_id, key):
    track = project.tracks.get(track_id)
    if track is None or not key:
        return None
    return next((project.categories[entry] for entry in track.categories
                 if project.categories[entry].key == key), None)


# -- sections -----------------------------------------------------------------------


def code_spans(history, track_id, spans, category="", label="", text=None):
    """Give stretches of film a word.  *spans*: ``(source id, start, end)``.

    A stretch that has a section of exactly this length keeps it, with its note.
    Returns the sections.
    """
    project = history.project
    track = project.tracks[track_id]
    if track.kind == "shots":
        raise LabError(tr("Shots have cuts, not words"))
    word = project.categories[category].name if category else label or tr("a section")
    result = []
    with history.group(text or tr("Label “{word}”", word=word)):
        for source, start, end in spans:
            same = next((item for item in _in_track(project, track_id, source)
                         if (item.start, item.end) == (start, end)), None)
            if same is not None:
                values = {"category": category} if category else {"label": label}
                result.append(history.change(same.id, **values))
                continue
            make_room(history, track_id, source, start, end)
            item = Annotation(source=source, track=track_id, category=category, start=start,
                              end=end, label=label)
            history.add(item)
            result.append(item)
    return result


def _in_track(project, track_id, source_id):
    return [item for item in project.in_source("annotations", source_id)
            if item.track == track_id]


def make_room(history, track_id, source_id, start, end, but=None):
    """Shorten, divide or remove the sections of a track between two frames."""
    for item in _in_track(history.project, track_id, source_id):
        if item.id == but or item.end <= start or item.start >= end:
            continue
        if item.start < start and item.end > end:
            history.change(item.id, end=start)
            history.add(Annotation(source=source_id, track=track_id, category=item.category,
                                   start=end, end=item.end, label=item.label, note=item.note,
                                   tags=item.tags))
        elif item.start < start:
            history.change(item.id, end=start)
        elif item.end > end:
            history.change(item.id, start=end)
        else:
            history.delete(item.id)


def room_for(project, item, start, end):
    """The part of ``(start, end)`` that a section can have without touching others.

    Dragging an edge stops at the neighbour: nothing disappears by accident.
    """
    others = [other for other in _in_track(project, item.track, item.source)
              if other.id != item.id]
    before = max((other.end for other in others if other.end <= item.start), default=0)
    after = min((other.start for other in others if other.start >= item.end),
                default=project.sources[item.source].frame_count)
    start, end = max(start, before), min(end, after)
    return (start, end) if end > start else (item.start, item.end)


# -- themes -------------------------------------------------------------------------


def next_code(project):
    """A, B, C ... AA, AB: the first that no theme has."""
    used = {group.code for group in project.groups.values()}
    number = 0
    while True:
        code, rest = "", number
        while True:
            code = chr(65 + rest % 26) + code
            rest = rest // 26 - 1
            if rest < 0:
                break
        if code not in used:
            return code
        number += 1


def add_theme(history, name="", members=()):
    project = history.project
    code = next_code(project)
    group = Group(name=name or tr("Group {code}", code=code), code=code, color=next_color(project),
                  members=tuple(members))
    history.add(group, text=tr("Add group"))
    return group


def member_for(item):
    """How a group refers to an item."""
    kind = ("shot" if isinstance(item, Shot)
            else "annotation" if isinstance(item, Annotation) else "measurement")
    return Member(kind, item.source, item.id, item.start, item.end)


def span_member(source_id, start, end):
    return Member("span", source_id, "", start, end)


def put_in(history, group_id, members):
    """Add sections to a theme; those that are in it already stay as they are."""
    group = history.project.groups[group_id]
    known = {_mark(member) for member in group.members}
    new = [member for member in dict.fromkeys(members) if _mark(member) not in known]
    if new:
        history.change(group_id, text=tr("Put in {name}",
                                         name=group.name), members=(*group.members, *new))
    return len(new)


def take_out(history, group_id, members):
    group = history.project.groups[group_id]
    gone = {_mark(member) for member in members}
    left = tuple(member for member in group.members if _mark(member) not in gone)
    history.change(group_id, text=tr("Take out of {name}", name=group.name), members=left)
    return len(group.members) - len(left)


def toggle(history, group_id, members):
    """Put sections in a theme, or take them out if all of them are in it.  True: put in."""
    known = {_mark(member) for member in history.project.groups[group_id].members}
    if all(_mark(member) in known for member in members):
        take_out(history, group_id, members)
        return False
    put_in(history, group_id, members)
    return True


def _mark(member):
    return ((member.type, member.ref) if member.ref
            else (member.source, member.start, member.end))


def is_in(group, member):
    """Whether a group has this section already."""
    return any(_mark(other) == _mark(member) for other in group.members)


def themes_of(project, item):
    """The themes that an item is in."""
    return [group for group in project.groups.values()
            if any(member.ref == item.id for member in group.members)]


def no_word(track_id):
    """What stands for the sections of a track that have no word, where ids are hidden."""
    return track_id + ":none"


def is_hidden(item, hidden):
    """Whether *hidden*, a set of ids, has an item, its track or its word."""
    if not hidden:
        return False
    track = getattr(item, "track", "")
    return item.id in hidden or bool(track) and (
        track in hidden or (item.category or no_word(track)) in hidden)


def theme_spans(project, source_id, groups=None):
    """``(group, start, end)`` for each section of the themes in a film, by time."""
    result = [(group, *project.span_of(member)) for group in project.groups.values()
              if groups is None or group.id in groups
              for member in group.members if member.source == source_id]
    return sorted(result, key=lambda entry: entry[1:])
