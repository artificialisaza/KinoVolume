"""What can be laid beside each other: a group, what is chosen, the shots of a film, films."""

from dataclasses import dataclass

CHOSEN, FILMS = "chosen", "films"


@dataclass(frozen=True)
class Section:
    """A stretch of a film; *item* is the id of the entry behind it, if there is one."""

    source: str
    start: int
    end: int
    item: str = ""

    @property
    def span(self):
        return self.source, self.start, self.end


def choices(session, with_films=False):
    """``(title, key)`` of everything that can be looked at."""
    project = session.project
    result = [(f"{group.code}  {group.name}", group.id) for group in project.groups.values()]
    result.append(("What is chosen", CHOSEN))
    if with_films:
        result.append(("The whole films", FILMS))
    result += [(f"Shots of {source.title}", source.id) for source in project.sources.values()
               if project.in_source("shots", source.id)]
    return result


def sections_of(session, key):
    """The :class:`Section` s behind a key, in the order of the group or of time."""
    project = session.project
    if key in project.groups:
        return [Section(member.source, *project.span_of(member), member.ref)
                for member in project.groups[key].members]
    if key in project.sources:
        return [Section(key, shot.start, shot.end, shot.id)
                for shot in project.in_source("shots", key)]
    if key == FILMS:
        return [Section(source.id, 0, source.frame_count) for source in project.sources.values()]
    if key == CHOSEN:
        return [Section(item.source, item.start, item.end, item.id) for item in session.selected()
                if hasattr(item, "source")]
    return []


def groups_at(project, section):
    """The groups that have exactly this section, by item or by time."""
    return [group for group in project.groups.values() if any(
        member.ref == section.item if section.item or member.ref else
        (member.source, member.start, member.end) == section.span for member in group.members)]


def fill(box, entries, fallback=0):
    """Give a combo box these ``(title, key)``, keeping what was chosen if it is there."""
    old = [(box.itemText(index), box.itemData(index)) for index in range(box.count())]
    if old == entries:
        return
    before = box.currentData()
    box.blockSignals(True)
    box.clear()
    for title, key in entries:
        box.addItem(title, key)
    place = box.findData(before) if before is not None else -1
    box.setCurrentIndex(place if place >= 0 else min(fallback, box.count() - 1))
    box.blockSignals(False)


def open_section(session, section):
    """Show a section: its film, the time around it, and choose its item."""
    session.show_film(section.source)
    around = max(1, (section.end - section.start) // 4)
    session.set_window(section.start - around, section.end + around)
    if section.item:
        session.select(section.item)
    else:
        session.select()
        session.set_marks((section.start, section.end))
    session.go_to(section.start)
