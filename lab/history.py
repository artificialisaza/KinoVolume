"""Every change to a project, and the way back.

An edit is the item before and after it, so undoing puts back exactly what was there,
in its old place in the list.
"""

from dataclasses import dataclass

from lab import LabError
from lab.model import COLLECTIONS, SourceRef, Track
from utils.language import tr

LIMIT = 500                             # steps kept
_PROJECT_FIELDS = ("title", "researcher", "analysis_settings")


@dataclass(frozen=True)
class Edit:
    """One item: *before* is None for an addition, *after* for a deletion."""

    before: object
    after: object
    index: int | None = None            # its place, for a deletion

    def apply(self, project):
        _swap(project, self.before, self.after, self.index)

    def revert(self, project):
        _swap(project, self.after, self.before, self.index)


@dataclass(frozen=True)
class ProjectEdit:
    """One field of the project itself."""

    name: str
    before: object
    after: object

    def apply(self, project):
        setattr(project, self.name, self.after)

    def revert(self, project):
        setattr(project, self.name, self.before)


@dataclass(frozen=True)
class Step:
    """What one press of Undo takes back."""

    text: str
    edits: tuple
    key: object = None


def _swap(project, old, new, index):
    items = project.collection(old if new is None else new)
    if new is None:
        del items[old.id]
    elif old is not None or index is None or index >= len(items):
        items[new.id] = new
    else:
        after = list(items.items())[index:]
        for item_id, _ in after:
            del items[item_id]
        items[new.id] = new
        items.update(after)


class History:
    """Changes *project*, checks every change, and can take it back.

    A function in :attr:`listeners` is called after each change, undo and redo.
    """

    def __init__(self, project):
        self.project = project
        self.listeners = []
        self._done, self._undone = [], []
        self._open = None               # the edits of a running group
        self._saved = None              # the last step when the file was written
        self._lost_saved = False        # that state can't be reached any more

    # -- changes ----------------------------------------------------------------

    def add(self, *items, text=tr("Add")):
        """Put new items in, in an order in which each can refer to earlier ones."""
        with self.group(text):
            for item in items:
                if self.project.find(item.id) is not None:
                    raise LabError(tr("{value} is already in the project",
                                      value=item.title or tr('This entry')))
                self._do(Edit(None, item))

    def change(self, item_id, text=tr("Change"), join=None, **values):
        """Give an item other values and return the new one.

        Changes with the same *join* directly after each other, such as those of an
        arrow key that is held down, are one step.
        """
        before = self._item(item_id)
        if all(getattr(before, name) == value for name, value in values.items()):
            return before
        with self.group(text, join):
            self._do(Edit(before, before.changed(**values)))
        return self.project.find(item_id)

    def complete(self, item_id, **values):
        """Fill in what follows from an item, such as the value of a measurement.

        That isn't a change of the user's, so there is no step to undo; undoing the
        change that made it necessary brings the old value back.
        """
        item = self._item(item_id)
        self.project.collection(item)[item_id] = item.changed(modified=item.modified, **values)
        self._tell()

    def delete(self, *item_ids, text=tr("Delete")):
        """Take items out, with everything that can't be without them.

        A film takes its data along and a track its sections.  A section whose
        category goes becomes uncoded; groups forget what is gone.
        """
        going = self.dependents(*item_ids)
        with self.group(text):
            for group in list(self.project.groups.values()):
                if group.id not in going:
                    self._forget_members(group, going)
            for track in list(self.project.tracks.values()):
                left = tuple(entry for entry in track.categories if entry not in going)
                if track.id not in going and left != track.categories:
                    self._uncode(track, going)
                    self._do(Edit(track, track.changed(categories=left)))
            for name in reversed(COLLECTIONS):  # what refers goes before what it refers to
                items = getattr(self.project, name)
                for index, item in reversed(list(enumerate(items.values()))):
                    if item.id in going:
                        self._do(Edit(item, None, index))

    def dependents(self, *item_ids):
        """The ids of these items and of everything that would go with them."""
        going = set(item_ids)
        for item_id in item_ids:
            item = self._item(item_id)
            if isinstance(item, SourceRef):
                for name in ("volumes", "annotations", "measurements", "shots"):
                    going.update(other.id for other in getattr(self.project, name).values()
                                 if other.source == item_id)
            elif isinstance(item, Track):
                going.update(other.id for other in self.project.annotations.values()
                             if other.track == item_id)
                going.update(item.categories)
        return going

    def set_project(self, name, value, text=tr("Change")):
        """Change the title, the researcher or the settings of the analysis."""
        if name not in _PROJECT_FIELDS:
            raise LabError(tr("“{name}” can't be changed", name=name))
        before = getattr(self.project, name)
        if before != value:
            with self.group(text):
                self._do(ProjectEdit(name, before, value))

    def group(self, text, key=None):
        """``with history.group("Merge shots"):`` makes one step of several changes.

        If anything in it fails, none of it happens.
        """
        return _Group(self, text, key)

    def _item(self, item_id):
        item = self.project.find(item_id)
        if item is None:
            raise LabError(tr("This entry isn't in the project any more"))
        return item

    def _do(self, edit):
        if isinstance(edit, Edit) and edit.after is not None:
            self.project.check(edit.after)
        edit.apply(self.project)
        self._open.append(edit)

    def _forget_members(self, group, going):
        left = tuple(member for member in group.members
                     if member.ref not in going and member.source not in going)
        if left != group.members:
            self._do(Edit(group, group.changed(members=left)))

    def _uncode(self, track, going):
        for item in list(self.project.annotations.values()):
            if item.track == track.id and item.category in going:
                self._do(Edit(item, item.changed(category="", origin=item.origin)))

    # -- back and forth ---------------------------------------------------------

    def undo(self):
        """Take the last step back; its text, or None if there is none."""
        self._not_inside_a_group()
        if not self._done:
            return None
        step = self._done.pop()
        for edit in reversed(step.edits):
            edit.revert(self.project)
        self._undone.append(step)
        self._tell()
        return step.text

    def redo(self):
        self._not_inside_a_group()
        if not self._undone:
            return None
        step = self._undone.pop()
        for edit in step.edits:
            edit.apply(self.project)
        self._done.append(step)
        self._tell()
        return step.text

    def undo_text(self):
        return self._done[-1].text if self._done else ""

    def redo_text(self):
        return self._undone[-1].text if self._undone else ""

    def _not_inside_a_group(self):
        if self._open is not None:
            raise RuntimeError("undo and redo can't be used inside a group")

    # -- saved or not -----------------------------------------------------------

    def mark_saved(self):
        self._saved = self._done[-1] if self._done else None
        self._lost_saved = False

    def lose_saved(self):
        """What the project holds now is in no file, for example after a recovery."""
        self._lost_saved = True

    def has_changes(self):
        """Whether the project differs from the file."""
        return self._lost_saved or self._saved is not (self._done[-1] if self._done else None)

    def _finish(self, text, key):
        edits, self._open = tuple(self._open), None
        if not edits:
            return
        last = self._done[-1] if self._done else None
        joins = (key is not None and last is not None and last.key == key
                 and not self._undone and last is not self._saved)
        if joins:
            self._done[-1] = Step(text, last.edits + edits, key)
        else:
            if any(step is self._saved for step in self._undone):
                self._lost_saved = True
            self._undone.clear()
            self._done.append(Step(text, edits, key))
            self._trim()
        self._tell()

    def _trim(self):
        while len(self._done) > LIMIT:
            gone = self._done.pop(0)
            # The state in the file was before this step or right after it
            if self._saved is None:
                self._lost_saved = True
            elif gone is self._saved:
                self._saved = None

    def _abort(self, mark, inner):
        """Take back what a group did; one inside another leaves the rest as it is."""
        while len(self._open) > mark:
            self._open.pop().revert(self.project)
        if not inner:
            self._open = None

    def _tell(self):
        for listener in list(self.listeners):
            listener()


class _Group:
    def __init__(self, history, text, key):
        self._history, self._text, self._key = history, text, key

    def __enter__(self):
        self._inner = self._history._open is not None  # part of a larger one
        if not self._inner:
            self._history._open = []
        self._mark = len(self._history._open)
        return self._history

    def __exit__(self, kind, _value, _trace):
        if kind is not None:
            self._history._abort(self._mark, self._inner)
        elif not self._inner:
            self._history._finish(self._text, self._key)
        return False
