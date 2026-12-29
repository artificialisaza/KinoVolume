"""What keys, buttons and menus do to the project.  Each is one step to undo."""

from lab import coding, shots, stats
from lab.model import Annotation, Measurement, Shot
from lab.tools import VIEWS, shifted


def delete_chosen(session):
    """Take out what is chosen.  Of a shot only its cut goes: the film stays covered."""
    items = session.selected()
    cuts = [item for item in items if isinstance(item, Shot)]
    others = [item.id for item in items if not isinstance(item, Shot)]
    if not items:
        session.message.emit("Nothing is chosen")
        return
    with session.history.group("Delete"):
        if others:
            session.history.delete(*others)
        for shot in cuts:
            session.attempt(shots.delete_cut, session.history, shot.id)


def cut_here(session):
    """Begin a new shot at the current frame."""
    if session.source is None:
        return
    shot = session.attempt(shots.add_cut, session.history, session.source_id,
                           session.cursor.frame)
    if shot is not None:
        session.select(shot.id)


def code(session, category_id):
    """Give what is chosen, the marked stretch or the shot here a word."""
    track = session.project.track_of(category_id)
    kind, items = session.goal() or ("", None)
    if kind == "chosen" and all(isinstance(item, Annotation) and item.track == track.id for item in items):
        with session.history.group("Change word"):      # not a second section over the first
            for item in items:
                session.attempt(session.history.change, item.id, category=category_id)
        return
    spans = session.selected_spans()
    if not spans:
        session.message.emit("Choose a shot, or mark a stretch with I and O")
        return
    session.attempt(coding.code_spans, session.history, track.id, spans, category_id)


def write(session, track_id, text=""):
    """Add a section of free text for what is chosen, marked or the shot here."""
    spans = session.selected_spans()
    if not spans:
        session.message.emit("Choose a shot, or mark a stretch with I and O")
        return
    made = session.attempt(coding.code_spans, session.history, track_id, spans, label=text)
    if made:
        session.select(*(item.id for item in made))


def key_of_track(session, key):
    """A digit gives a word of the active track.  Returns whether it has one."""
    word = coding.category_for_key(session.project, session.track_id, key)
    if word is None:
        return False
    code(session, word.id)
    return True


def put_in_theme(session, group_id):
    """Put what is chosen in a theme, or take it out if all of it is in there."""
    members = session.selected_members()
    if not members:
        session.message.emit("Choose sections, or mark a stretch with I and O")
        return
    group = session.project.groups[group_id]
    put = session.attempt(coding.toggle, session.history, group_id, members)
    if put is not None:
        what = "section" if len(members) == 1 else "sections"
        session.message.emit(f"{len(members)} {what} {'put in' if put else 'taken out of'} "
                             f"{group.name}")


def key_of_theme(session, key):
    """Shift and a letter: the theme with this code.  Returns whether there is one."""
    group = next((group for group in session.project.groups.values()
                  if key.upper() in (group.key.upper(), group.code.upper())), None)
    if group is None:
        return False
    put_in_theme(session, group.id)
    return True


def through_time(session, item_id):
    """Follow a region of one frame through the marked time, or through its shot."""
    item = session.project.find(item_id)
    if item is None or item.kind != "region":
        return None
    session.show_item(item)
    shape = {name: item.geometry[name] for name in ("x", "y", "width", "height")}
    start, end = session.time_for_box()
    return session.measure("region_time", {"start": start, "end": end, **shape}, item.label)


def new_theme(session, name=""):
    return session.attempt(coding.add_theme, session.history, name, session.selected_members())


def choose_marked(session):
    """Choose every shot that lies wholly in the marked stretch."""
    if not session.marks:
        session.message.emit("Mark a stretch with I and O first")
        return
    found = stats.select(session.project, session.source_id, *session.marks)
    session.select(*(shot.id for shot in found.shots))
    left = f", {len(found.left_out)} cut off by the marks left out" if found.left_out else ""
    session.message.emit(f"{len(found.shots)} shots chosen{left}")


def halves(session):
    """Two groups with the shots of the first and of the second half of the film."""
    source = session.source
    if source is None or not session.project.in_source("shots", source.id):
        session.message.emit("Find the shots of the film first")
        return None
    middle = source.frame_count // 2
    first, second = (stats.select(session.project, source.id, *part) for part in
                     ((0, middle), (middle, source.frame_count)))
    if not first.shots or not second.shots:
        session.message.emit("Each half needs a whole shot")
        return None
    with session.history.group("Groups from halves"):
        groups = [coding.add_theme(session.history, name,
                                   [coding.member_for(shot) for shot in part.shots])
                  for name, part in (("First half", first), ("Second half", second))]
    left = len({shot.id for part in (first, second) for shot in part.left_out})
    if left:
        session.message.emit(f"{left} shot{'s' * (left > 1)} left out: the middle of the film "
                             "divides it, or its length isn't known")
    return groups


def nudge(session, across, down, view, key):
    """Move what is chosen by frames or pixels, else the crosshair."""
    items = [item for item in session.selected() if getattr(item, "source", "") ==
             session.source_id]
    if not items:
        first, second = VIEWS[view]
        cursor = session.cursor
        values = {"t": cursor.frame, "x": cursor.x, "y": cursor.y}
        values[first] += across
        if second:
            values[second] += down
        session.go_to(values["t"], values["x"], values["y"])
        return
    place = session.place()
    for item in items:
        if isinstance(item, Measurement):
            session.reshape(item.id, shifted(item, view, across, down, place), key)
        elif isinstance(item, Annotation) and across:
            session.move_span(item.id, *shifted(item, view, across, 0, place), key=key)
        elif isinstance(item, Shot) and across:
            session.move_span(item.id, item.start + across, item.end, key=key)
