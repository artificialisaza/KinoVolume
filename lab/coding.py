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

SUBTITLES = "subtitles"         # tag of tracks whose texts are what is said, not names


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
                # Also one that a program found with this word: now a person says so
                result.append(history.change(same.id, origin="manual", confidence=1.0, **values))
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


def said_at(project, source_id, frame, hidden=()):
    """The subtitles at a frame, one for each track of them that isn't hidden."""
    said = {track.id for track in project.tracks.values() if SUBTITLES in track.tags
            and track.id not in hidden}
    return [item.label for item in project.in_source("annotations", source_id)
            if item.track in said and item.start <= frame < item.end] if said else []


def make_room(history, track_id, source_id, start, end, but=None):
    """Shorten, divide or remove the sections of a track between two frames.

    What is left of one that a program found is still only found: nobody looked at it.
    """
    for item in _in_track(history.project, track_id, source_id):
        if item.id == but or item.end <= start or item.start >= end:
            continue
        if item.start < start and item.end > end:
            history.change(item.id, end=start, origin=item.origin)
            history.add(Annotation(source=source_id, track=track_id, category=item.category,
                                   start=end, end=item.end, label=item.label, note=item.note,
                                   tags=item.tags, origin=item.origin,
                                   confidence=item.confidence))
        elif item.start < start:
            history.change(item.id, end=start, origin=item.origin)
        elif item.end > end:
            history.change(item.id, start=end, origin=item.origin)
        else:
            history.delete(item.id)


def found_track(history, tag, name, note, words, is_needed=True):
    """The track of what a program finds: ``(track id, {name inside: word id})``.

    It is recognised by *tag* and its words by theirs, so people can call them what they like.
    *words* are ``[(name inside, name, colour)]``.  What isn't there is made if *is_needed*;
    otherwise the answer can be ``(None, {})``.
    """
    project = history.project
    track = next((entry for entry in project.tracks.values() if tag in entry.tags), None)
    if not is_needed:
        return track.id if track else None, {}
    if track is None:
        track = add_track(history, name)
        history.change(track.id, tags=(tag,), note=note)
    ids = {}
    for inside, word, color in words:
        own = f"{tag}/{inside}"
        same = next((entry for entry in project.tracks[track.id].categories
                     if own in project.categories[entry].tags), None)
        if same is None:
            category = Category(name=word, color=color, key=free_key(project, track.id),
                                tags=(own,))
            history.add(category)
            history.change(track.id, categories=(*project.tracks[track.id].categories,
                                                 category.id))
            same = category.id
        ids[inside] = same
    return track.id, ids


def put_found(history, track_id, source_id, found):
    """Sections that a program found: ``(start, end, word id, how sure)``, in order.

    They replace those that were found before, unless somebody confirmed them, wrote about
    them or put them in a group.  Beside those they only fill what is free.  Returns how many
    there are now that nobody has looked at.
    """
    project = history.project
    grouped = {member.ref for group in project.groups.values() for member in group.members}
    old, taken = {}, []
    for item in _in_track(project, track_id, source_id):
        if item.origin == "auto" and not (item.note or item.tags or item.id in grouped):
            old[item.start, item.end, item.category] = item
        else:
            taken.append((item.start, item.end))
    new, stay = [], []
    for start, end, word, sure in found:
        for first, last in _free(start, end, sorted(taken)):
            same, sure = old.pop((first, last, word), None), round(float(sure), 3)
            if same is None:
                new.append(Annotation(source=source_id, track=track_id, category=word, start=first,
                                      end=last, origin="auto", confidence=sure))
            else:
                stay.append((same.id, sure))
    with history.group(tr("Sections found automatically")):
        history.delete(*(item.id for item in old.values()))
        for item_id, sure in stay:
            history.change(item_id, confidence=sure)
        history.add(*new)
    return len(new) + len(stay)


def _free(start, end, taken):
    """What is left of a stretch without those that are taken."""
    for first, last in taken:
        if last <= start or first >= end:
            continue
        if first > start:
            yield start, first
        start = last
    if start < end:
        yield start, end


def confirm(history, item_ids):
    """Say of sections that a program found that they are right."""
    with history.group(tr("Confirm")):
        for item_id in item_ids:
            history.change(item_id, origin="manual", confidence=1.0)


def to_check(project, item):
    """The sections of its track in its film that a program found and nobody confirmed.

    Those after *item* come first, so that the first one is the next to look at.
    """
    found = sorted((other for other in _in_track(project, item.track, item.source)
                    if other.origin == "auto" and other.id != item.id),
                   key=lambda other: (other.start < item.start, other.start))
    return [other.id for other in found]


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
