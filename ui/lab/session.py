"""The open Lab project: what it holds, what is chosen, and the work in the background.

Views read from here and ask for changes here; they never change the project themselves.
All numbers come from ``lab/``.
"""

import logging
import math
import os
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal

from lab import LabError, coding, shots, store
from lab.features import AnalysisSettings, FeatureCache
from lab.films import describe_film, find_film
from lab.history import History
from lab.measure import summary
from lab.model import Annotation, LabProject, Measurement, Shot, VolumeRef
from lab.sound import HEARD, SoundCache
from lab.tools import Place, needs, value_of
from lab.units import clock, seconds
from models.video_source import VideoSource
from processing.analysis_job import analyse
from processing.export_job import ExportQueue
from processing.region_job import measure_region
from processing.sound_reader import listen
from ui.lab.cursor import LabCursor
from ui.preview.known_cuts import KnownCuts
from utils import preferences
from utils.language import tr

logger = logging.getLogger(__name__)

_AUTOSAVE_LOOK_MS = 5000
_CALCULATE_AFTER_MS = 250       # when a region has been still for so long
_BLANK = {"value": None, "unit": "", "uncertainty": None, "method": "", "more": {}}


class LabSession(QObject):
    replaced = Signal()             # another project
    changed = Signal()              # anything in it
    film_changed = Signal()         # another film is shown
    films_changed = Signal()        # a film came, went or was found
    selection_changed = Signal()
    window_changed = Signal()       # the stretch of film that is shown
    marks_changed = Signal()
    highlight_changed = Signal()    # themes shown alone
    features_changed = Signal()
    shots_changed = Signal()        # known cuts of the film that is shown
    saved_changed = Signal()        # path, or whether there are changes
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cursor = LabCursor(self)
        self.jobs = ExportQueue(self)
        self.exports = ExportQueue(self)    # files don't wait for a long analysis
        self.view_state = dict      # the workspace says what to remember
        self.path = None
        self.source_id = ""
        self.selection = ()         # ids, the one chosen last at the end
        self.window = (0, 1)
        self.marks = None           # (start, end) that was marked
        self._marks_last = False    # marked after something was chosen
        self.highlight = frozenset()
        self.track_id = ""          # the track that number keys write in
        self.shown = None           # (source id, frame, picture) on screen
        self.curves = {}            # measurement id -> (geometry, frames, rows)
        self._paths = {}
        self._features = {}
        self._sounds = {}           # film -> Sound, None if nobody listened to it
        self._series = {}
        self._known = {}            # results by film, kind and geometry
        self._asked = {}            # regions being measured
        self._readers = {}
        self._last_shots = None
        self._autosave = store.Autosave()
        self._timer = QTimer(self)
        self._timer.setInterval(_AUTOSAVE_LOOK_MS)
        self._timer.timeout.connect(self._autosave_now)
        self._calculate = QTimer(self)
        self._calculate.setSingleShot(True)
        self._calculate.setInterval(_CALCULATE_AFTER_MS)
        self._calculate.timeout.connect(self._measure_regions)
        self._use(LabProject(), None)

    # -- the project ------------------------------------------------------------------

    def _use(self, project, path):
        self.jobs.cancel_all()
        self.project, self.path = project, path
        self.history = History(project)
        self.history.listeners.append(self._on_history)
        self._close_readers()
        self._paths, self._features, self._sounds, self._series = {}, {}, {}, {}
        self._known, self._asked, self.curves = {}, {}, {}
        self._fragments = {}        # film -> the last part of it that was shown
        self.selection, self.marks, self.highlight = (), None, frozenset()
        self.track_id = next((track.id for track in project.tracks.values()
                              if track.kind != "shots"), "")
        self.source_id = ""
        for source in project.sources.values():
            self._look_for(source)
        self.replaced.emit()
        self.show_film(next(iter(project.sources), ""))
        self.saved_changed.emit()
        self._timer.start()

    def new(self):
        self._autosave.clear(self.project, self.path)
        self._use(LabProject(), None)

    def open(self, path):
        """Open a project file.  Returns whether it worked."""
        project = self.attempt(store.load, path)
        if project is None:
            return False
        self._autosave.clear(self.project, self.path)
        self._use(project, path)
        return True

    def recover(self, autosave, path=None):
        """Go on with an autosave; it counts as changed until it is saved."""
        project = self.attempt(store.load, autosave)
        if project is None:
            return False
        if self.has_changes() and autosave != store.autosave_path(self.project, self.path):
            self._autosave.clear(self.project, self.path)      # not wanted any more
        self._use(project, path)
        self.history.lose_saved()
        self.saved_changed.emit()
        return True

    def save(self, path=None):
        path = path or self.path
        self.project.view_state = self.view_state()
        try:
            store.save(self.project, path)
        except LabError as error:
            self.message.emit(str(error))
            return False
        self._autosave.clear(self.project, self.path)
        self.path = path
        self.history.mark_saved()
        self.saved_changed.emit()
        self.message.emit(tr("Saved {basename}", basename=os.path.basename(path)))
        return True

    def has_changes(self):
        return self.history.has_changes()

    def title(self):
        if self.project.title:
            return self.project.title
        if self.path:
            return os.path.splitext(os.path.basename(self.path))[0]
        return tr("Untitled project")

    def _autosave_now(self):
        if self.has_changes():
            self.project.view_state = self.view_state()
            self._autosave.tick(self.project, self.path)

    def discard(self):
        """The changes aren't wanted: nothing is left to recover."""
        self._autosave.clear(self.project, self.path)

    def attempt(self, work, *args, **values):
        """Do something that can be refused; the reason is shown.  None if it was."""
        try:
            return work(*args, **values)
        except LabError as error:
            self.message.emit(str(error))
            return None

    def undo(self):
        text = self.history.undo()
        self.message.emit(tr("Undone: {words}", words=text) if text else tr("Nothing to undo"))

    def redo(self):
        text = self.history.redo()
        self.message.emit(tr("Done again: {words}", words=text) if text else tr("Nothing to redo"))

    def _on_history(self):
        self._autosave.changed()
        self._series = {}
        present = tuple(item for item in self.selection if self.project.find(item) is not None)
        if present != self.selection:
            self.selection = present
            self.selection_changed.emit()
        if self.track_id not in self.project.tracks:
            self.track_id = next((track.id for track in self.project.tracks.values()
                                  if track.kind != "shots"), "")
        self.highlight = frozenset(entry for entry in self.highlight
                                   if entry in self.project.groups)
        if self.source_id not in self.project.sources:
            self.films_changed.emit()
            self.show_film(next(iter(self.project.sources), ""))
        self._complete()
        cuts = self.cut_frames()
        if cuts != self._last_shots:
            self._last_shots = cuts
            self.shots_changed.emit()
        self.changed.emit()
        self.saved_changed.emit()

    # -- films ------------------------------------------------------------------------

    @property
    def source(self):
        return self.project.sources.get(self.source_id)

    def file_of(self, source_id):
        """Where the film is on this computer, or None."""
        return self._paths.get(source_id)

    def _look_for(self, source):
        folders = [os.path.dirname(self.path)] if self.path else []
        self._paths[source.id] = find_film(source, folders)

    def add_film(self, path):
        """Put a film in the project, or find it there.  Returns its source id."""
        source = self.attempt(describe_film, path)
        if source is None:
            return ""
        known = next((other for other in self.project.sources.values()
                      if other.fingerprint == source.fingerprint), None)
        if known is None:
            self._paths[source.id] = path
            self.history.add(source, text=tr("Add film"))
            known = source
            if preferences.get("analyse_new_films"):
                self.analyse_with_cuts(source.id)
        self._paths[known.id] = path
        self.films_changed.emit()
        self.show_film(known.id)
        return known.id

    def film_found(self, source_id, path):
        self._paths[source_id] = path
        reader = self._readers.pop(source_id, None)
        if reader is not None:
            reader.close()
        self.films_changed.emit()
        if source_id == self.source_id:
            self.film_changed.emit()
        self._complete()

    def add_volume(self, source_id, **values):
        """Note a generated result; one that is known already is found again."""
        for volume in self.project.volumes.values():
            if volume.source == source_id and all(
                    getattr(volume, name) == value for name, value in values.items()):
                return volume
        volume = self.attempt(VolumeRef, source=source_id, **values)
        if volume is not None:
            self.attempt(self.history.add, volume, text=tr("Add volume"))
        return volume

    def result_moved(self, old, new):
        """Volumes keep knowing where their pictures are."""
        ids = [volume.id for volume in self.project.volumes.values()
               if volume.result_folder == old]
        with self.history.group(tr("Rename result")):
            for volume_id in ids:
                self.history.change(volume_id, tr("Rename result"), result_folder=new)

    def show_film(self, source_id):
        if source_id == self.source_id and source_id:
            return
        self.source_id = source_id
        self.marks = None
        source = self.source
        count = source.frame_count if source else 1
        self.window = (0, count)
        self.cursor.set_film(count, (source.width, source.height) if source else (1, 1))
        self._last_shots = self.cut_frames()
        self.film_changed.emit()
        self.window_changed.emit()
        self.marks_changed.emit()
        self.shots_changed.emit()
        self.features_changed.emit()

    def picture(self, source_id, frame):
        """The full picture of a frame, or None.  At once if it is on screen."""
        if self.shown is not None and self.shown[:2] == (source_id, frame):
            return self.shown[2]
        path = self._paths.get(source_id)
        if path is None:
            return None
        reader = self._readers.get(source_id)
        if reader is None:
            try:
                reader = self._readers[source_id] = VideoSource(path)
            except ValueError:
                logger.exception("The Lab can't open the film")
                return None
        return reader.get_frame(frame)

    def _close_readers(self):
        for reader in self._readers.values():
            reader.close()
        self._readers = {}
        self.shown = None

    # -- where one looks --------------------------------------------------------------

    def set_window(self, start, end):
        """Show this stretch of the film, at least a few frames of it."""
        count = self.source.frame_count if self.source else 1
        length = min(max(int(end - start), 8), count)
        start = min(max(int(start), 0), count - length)
        if (start, start + length) != self.window:
            self.window = (start, start + length)
            if length < count:
                self._fragments[self.source_id] = self.window
            self.window_changed.emit()

    @property
    def fragment(self):
        """The last part of this film that was shown, or None."""
        return self._fragments.get(self.source_id)

    def is_whole(self):
        return self.source is None or self.window == (0, self.source.frame_count)

    def toggle_whole(self):
        """The whole film, or again the part that was shown before."""
        if self.source is None:
            return
        if not self.is_whole():
            self.set_window(0, self.source.frame_count)
        elif self.fragment:
            self.set_window(*self.fragment)
            start, end = self.window
            if not start <= self.cursor.frame < end:
                self.cursor.set(start)
        else:
            self.message.emit(tr("Show a part of the film first: mark it, choose a shot or zoom"))

    def go_to(self, frame, x=None, y=None):
        """Move the crosshair and bring it into the stretch that is shown."""
        self.cursor.set(frame, x, y)
        start, end = self.window
        if not start <= self.cursor.frame < end:
            length = end - start
            self.set_window(self.cursor.frame - length // 3, self.cursor.frame - length // 3
                            + length)

    def set_marks(self, marks):
        """Mark a stretch, or none with None."""
        newest = marks is not None
        if marks != self.marks or newest != self._marks_last:
            self.marks, self._marks_last = marks, newest
            self.marks_changed.emit()

    def mark(self, side):
        """Mark the beginning ("in") or the end ("out", which includes this frame)."""
        frame = self.cursor.frame
        count = self.source.frame_count if self.source else 1
        start, end = self.marks or (0, count)
        if side == "in":
            self.set_marks((frame, end if end > frame else count))
        else:
            self.set_marks((start if start <= frame else 0, frame + 1))

    def shot_at(self, frame=None):
        frame = self.cursor.frame if frame is None else frame
        return next((shot for shot in self.project.in_source("shots", self.source_id)
                     if shot.start <= frame < shot.end), None)

    def time_for_box(self):
        """The time of a box drawn in the picture: the marks, the shot, or what is shown."""
        frame = self.cursor.frame
        if self.marks and self.marks[0] <= frame < self.marks[1]:
            return self.marks
        shot = self.shot_at()
        return (shot.start, shot.end) if shot else self.window

    def place(self):
        source, cursor = self.source, self.cursor
        size = (source.width, source.height) if source else (1, 1)
        return Place(cursor.frame, cursor.x, cursor.y, size,
                     source.frame_count if source else 1, self.time_for_box())

    # -- what is chosen ---------------------------------------------------------------

    def select(self, *item_ids, go=False):
        """Choose items.  With *go* the last one's film and beginning are shown."""
        chosen = tuple(dict.fromkeys(entry for entry in item_ids if self.project.find(entry)))
        if chosen != self.selection or (chosen and self._marks_last):
            self.selection = chosen
            self._marks_last = self._marks_last and not chosen
            self.selection_changed.emit()
        if go and chosen:
            self.show_item(self.project.find(chosen[-1]))

    def show_item(self, item):
        source = getattr(item, "source", None)
        if source is None:
            return
        self.show_film(source)
        x = y = None
        if isinstance(item, Measurement):
            shape = item.geometry
            corners = item.corners()
            if corners:
                x = sum(corner[0] for corner in corners) / len(corners)
                y = sum(corner[1] for corner in corners) / len(corners)
            if item.kind == "motion_slope":
                x, y = (None, shape["at"]) if shape["axis"] == "x" else (shape["at"], None)
        if not item.start <= self.cursor.frame < item.end or x is not None:
            self.go_to(item.start, x, y)

    def selected(self):
        return [self.project.find(entry) for entry in self.selection]

    def goal(self):
        """What the next word goes on: ``("chosen", items)``, ``("marks", span)``, ``("shot",
        shot)`` or None.  Of what is chosen and what is marked, the newest counts."""
        items = [item for item in self.selected() if hasattr(item, "source")]
        if self.marks and (self._marks_last or not items):
            return "marks", self.marks
        if items:
            return "chosen", items
        shot = self.shot_at()
        return ("shot", shot) if shot else None

    def stretch_for(self, word_id, source_id, frame, otherwise):
        """Where a word goes that is let go on a frame: ``(source id, start, end)`` or None.

        The marks if they hold the frame, else *otherwise*, a ``(start, end)`` or None, else a
        section of the same track that is there, else some free room around the frame.
        """
        project = self.project
        track, source = project.track_of(word_id), project.sources.get(source_id)
        if track is None or source is None:
            return None
        marks = self.marks if source_id == self.source_id else None
        if marks and marks[0] <= frame < marks[1]:
            return (source_id, *marks)
        if otherwise is not None:
            return (source_id, *otherwise)
        before, after = 0, source.frame_count
        for item in project.in_source("annotations", source_id):
            if item.track != track.id:
                continue
            if item.start <= frame < item.end:
                return source_id, item.start, item.end
            if item.end <= frame:
                before = max(before, item.end)
            elif item.start > frame:
                after = min(after, item.start)
        first, last = self.window if source_id == self.source_id else (0, source.frame_count)
        half = max(math.ceil((last - first) / 16), 4)
        return source_id, max(before, frame - half), min(after, frame + half)

    def goal_text(self):
        """The same in words."""
        goal = self.goal()
        if goal is None:
            return tr("nothing yet: choose a shot, or mark a stretch with I and O")
        kind, what = goal
        if kind == "marks":
            start, end = what
            fps = self.source.fps
            return (tr("the marked stretch, {value} to {value2} ({float:.1f} s)",
                       value=clock(start, fps)[:-2], value2=clock(end, fps)[:-2],
                       float=float(seconds(end - start, fps))))
        if kind == "shot":
            return tr("shot {number_of}, the one at the current frame",
                      number_of=self._number_of(what))
        kinds = {type(item) for item in what}
        kind = next(iter(kinds)) if len(kinds) == 1 else None
        if len(what) > 1:
            return tr({Shot: "{n} chosen shots", Annotation: "{n} chosen sections"}.get(
                kind, "{n} chosen items"), n=len(what))
        item, = what
        if kind is Shot:
            return tr("the chosen shot {number_of}", number_of=self._number_of(item))
        fps = self.project.sources[item.source].fps
        return tr("the chosen section, {value} to {value2}" if kind is Annotation
                  else "the chosen item, {value} to {value2}",
                  value=clock(item.start, fps)[:-2], value2=clock(item.end, fps)[:-2])

    def _number_of(self, shot):
        shots = self.project.in_source("shots", shot.source)
        return next((number for number, other in enumerate(shots, 1) if other.id == shot.id), "?")

    def selected_spans(self):
        """``(source, start, end)`` of what is chosen, or marked, or the shot here."""
        kind, what = self.goal() or ("", None)
        if kind == "marks":
            return [(self.source_id, *what)]
        items = what if kind == "chosen" else [what] if kind == "shot" else []
        return [(item.source, item.start, item.end) for item in items]

    def selected_members(self):
        """The same as entries of a group."""
        kind, what = self.goal() or ("", None)
        if kind == "marks":
            return [coding.span_member(self.source_id, *what)]
        items = what if kind == "chosen" else [what] if kind == "shot" else []
        return [coding.member_for(item) for item in items]

    def set_highlight(self, groups):
        groups = frozenset(groups)
        if groups != self.highlight:
            self.highlight = groups
            self.highlight_changed.emit()

    # -- measuring --------------------------------------------------------------------

    def measure(self, kind, geometry, label=""):
        """Add a measurement and choose it.  Its value may come a little later."""
        def add():
            item = Measurement(source=self.source_id, kind=kind, geometry=geometry, label=label)
            self.history.add(item, text=tr("Add a measurement"))
            return item
        item = self.attempt(add)
        if item is None:
            return None
        self.select(item.id)
        return self.project.find(item.id)

    def reshape(self, item_id, geometry, key=None):
        """Give a measurement another geometry; it is calculated again."""
        item = self.project.find(item_id)
        if item is None or geometry == item.geometry:
            return item
        self.attempt(self.history.change, item_id, tr("Change measurement"), key,
                     geometry=geometry, **_BLANK)
        return self.project.find(item_id)

    def move_span(self, item_id, start, end, key=None):
        """Change when a section or a shot begins and ends."""
        item = self.project.find(item_id)
        if isinstance(item, Annotation):
            start, end = coding.room_for(self.project, item, start, end)
            self.attempt(self.history.change, item_id, tr("Move "
                                                          "section"), key, start=start, end=end)
        elif isinstance(item, Shot):
            if start != item.start:
                self.attempt(shots.move_cut, self.history, item_id, start, key)
            elif end != item.end:
                after = next((shot for shot in self.project.in_source("shots", item.source)
                              if shot.start == item.end), None)
                if after is None:
                    self.message.emit(tr("No shot follows directly, so there is no cut to move"))
                else:
                    self.attempt(shots.move_cut, self.history, after.id, end, key)

    def refine(self, item_id):
        """Say that the times were checked on the film itself, frame by frame."""
        item = self.project.find(item_id)
        geometry = {name: value for name, value in item.geometry.items() if name != "step"}
        self.reshape(item_id, geometry)

    def _mark_of(self, item):
        return item.source, item.kind, repr(sorted(item.geometry.items()))

    def _complete(self):
        """Fill in values that are missing: at once, or soon if many frames are needed."""
        later = False
        for item in [entry for entry in self.project.measurements.values()
                     if entry.value is None and not entry.more]:
            mark = self._mark_of(item)
            if mark not in self._known:
                if needs(item.kind) == "pictures":
                    later = True
                    continue
                try:
                    source = self.project.sources[item.source]
                    picture = (self.picture(item.source, item.start)
                               if needs(item.kind) == "picture" else None)
                    self._known[mark] = value_of(item.kind, item.geometry, source, picture), None
                except LabError as error:
                    if self._paths.get(item.source) is not None or not needs(item.kind):
                        self._known[mark] = None, None
                        self.message.emit(str(error))
                    continue
            result, curve = self._known[mark]
            if curve is not None:
                self.curves[item.id] = (item.geometry, *curve)
            if result is not None:
                self._fill(item.id, result)
        if later:
            self._calculate.start()

    def _fill(self, item_id, result):
        listeners, self.history.listeners = self.history.listeners, []
        try:
            self.history.complete(item_id, **result.fields())
        finally:
            self.history.listeners = listeners

    def _measure_regions(self):
        """Read the frames of the regions that have no value yet."""
        wanted = {self._mark_of(item): item for item in self.project.measurements.values()
                  if needs(item.kind) == "pictures" and item.value is None and not item.more
                  and self._mark_of(item) not in self._known}
        for mark in [mark for mark in self._asked if mark not in wanted]:
            self._asked.pop(mark).cancel()          # it was changed or deleted meanwhile
        for mark, item in wanted.items():
            self._ask_for_region(mark, item)

    def _ask_for_region(self, mark, item):
        path = self._paths.get(item.source)
        if mark in self._asked or path is None:
            return
        shape = item.geometry
        self._asked[mark] = self.jobs.add(
            tr("Measuring “{title}”", title=item.title),
            partial(measure_region, path, item.start, item.end, shape["x"], shape["y"],
                    shape["width"], shape["height"]),
            saved=partial(self._region_measured, mark, item.kind),
            failed=partial(self._region_failed, mark))

    def curve_of(self, item):
        """Frames and rows of a region through time, or None; then it is measured."""
        if needs(item.kind) != "pictures":
            return None
        known = self.curves.get(item.id)
        if known is not None and known[0] == item.geometry:
            return known[1:]
        mark = self._mark_of(item)
        if mark in self._known:
            return self._known[mark][1]
        self._ask_for_region(mark, item)
        return None

    def could_not_measure(self, item):
        return self._known.get(self._mark_of(item), ("", ""))[1] is None

    def _region_measured(self, mark, kind, curve):
        self._asked.pop(mark, None)
        self._known[mark] = summary(*curve, method=f"{kind}/1"), curve
        for item in self.project.measurements.values():
            if self._mark_of(item) == mark:
                self.curves[item.id] = (item.geometry, *curve)
        self._complete()
        self.changed.emit()

    def _region_failed(self, mark, error):
        self._asked.pop(mark, None)
        self._known[mark] = None, None
        self.message.emit(tr("The region couldn't be measured: {error}", error=error))

    # -- analysis and shots -----------------------------------------------------------

    def features(self, source_id=None):
        """The :class:`~lab.features.Features` of a film as far as they are known."""
        source_id = source_id or self.source_id
        source = self.project.sources.get(source_id)
        if source is None:
            return None
        if source_id not in self._features:
            self._features[source_id] = FeatureCache(self.path).best(source)
        return self._features[source_id]

    def sound(self, source_id=None):
        """The :class:`~lab.sound.Sound` of a film, or None if nobody listened to it."""
        source_id = source_id or self.source_id
        source = self.project.sources.get(source_id)
        if source is None:
            return None
        if source_id not in self._sounds:
            self._sounds[source_id] = SoundCache(self.path).load(source)
        return self._sounds[source_id]

    def sounds(self):
        """Film -> its sound, of those that are known."""
        known = {source_id: self.sound(source_id) for source_id in self.project.sources}
        return {source_id: sound for source_id, sound in known.items() if sound is not None}

    def values_of(self, name, source_id=None):
        """One value per frame of anything in ``lab.sound.MEASURES``, or None."""
        known = self.sound(source_id) if name in HEARD else self.features(source_id)
        return known.values.get(name) if known is not None else None

    def series(self):
        """Film -> name -> one value per frame, as the tables and comparisons take it."""
        for source_id in self.project.sources:
            if source_id not in self._series:
                cuts = [shot.start for shot in shots.starts_with_cut(self.project, source_id)]
                seen, heard = self.features(source_id), self.sound(source_id)
                self._series[source_id] = {
                    **(seen.series(cuts) if seen.done.any() else {}),
                    **(heard.values if heard is not None else {})}
        return {key: values for key, values in self._series.items()
                if key in self.project.sources and values}

    def is_analysing(self):
        return self.jobs.is_busy()

    def analyse(self, source_id, motion=False, stretch=None, then=None):
        """Calculate the features of a film or a stretch in the background."""
        path, source = self._paths.get(source_id), self.project.sources[source_id]
        if path is None:
            self.message.emit(tr("{title} isn't on this computer", title=source.title))
            return None
        start, end = stretch or (0, source.frame_count)

        def done(features):
            if self.project.sources.get(source_id) is None:
                return
            self._features[source_id] = features
            self._series = {}
            self.features_changed.emit()
            if then is not None:
                then()
        return self.jobs.add(
            tr("Analysing {title}", title=source.title),
            partial(analyse, path, source, FeatureCache(self.path),
                    AnalysisSettings(motion=motion), start, end),
            saved=done, failed=lambda error: self.message.emit(
                tr("The analysis failed: {error}", error=error)))

    def analyse_with_cuts(self, source_id, motion=False, stretch=None):
        """The features of a film, and then its cuts if there are none yet."""
        def then():
            if not self.project.in_source("shots", source_id):
                self.find_shots(source_id)
        return self.analyse(source_id, motion, stretch, then)

    def listen(self, source_id, then=None):
        """Calculate loudness, pitch and tones of a film in the background."""
        path, source = self._paths.get(source_id), self.project.sources[source_id]
        if path is None:
            self.message.emit(tr("{title} isn't on this computer", title=source.title))
            return None

        def done(sound):
            if self.project.sources.get(source_id) is None:
                return
            self._sounds[source_id] = sound
            self._series = {}
            self.features_changed.emit()
            if then is not None:
                then()
        return self.jobs.add(
            tr("Listening to {title}", title=source.title),
            partial(listen, path, source, SoundCache(self.path)),
            saved=done, failed=self.message.emit)

    def find_things(self, source_id, finder, names, sensitivity):
        """Let a program look for *names* in the background; it makes sections of them."""
        path, source = self._paths.get(source_id), self.project.sources[source_id]
        if path is None:
            self.message.emit(tr("{title} isn't on this computer", title=source.title))
            return None

        def done(numbers):
            if self.project.sources.get(source_id) is None:
                return
            made = self.attempt(finder.put, self.history, source_id, numbers, names, sensitivity)
            if made is not None:
                self.message.emit(tr("Found in {title}: {found}", title=source.title, found=", "
                                     .join(f"{finder.kinds[name]} {count}"
                                           for name, count in made.items())))
        return self.jobs.add(
            tr("Looking through {title}", title=source.title),
            partial(finder.look, path, source, finder.cache(self.path)), saved=done,
            failed=lambda text: self.message.emit(f"{source.title}: {text}"))

    def find_shots(self, source_id, settings=None):
        """Look for cuts in what was analysed; returns the changes."""
        features = self.features(source_id)
        changes = self.attempt(shots.detect, self.history, source_id, features,
                               settings or shots.Detection())
        if changes is not None:
            kept = tr(", {corrected} of yours kept",
                      corrected=changes.corrected) if changes.corrected else ""
            self.message.emit(tr("Cuts found: {found}{kept}", found=changes.found, kept=kept))
        return changes

    def cut_frames(self, source_id=""):
        """The first frames of the shots of a film, or of the one that is shown."""
        return tuple(shot.start for shot in shots.starts_with_cut(
            self.project, source_id or self.source_id))

    def known_cuts(self):
        """The cuts for the app's own timeline, or None without shots."""
        source = self.source
        if source is None:
            return None
        spans = [(shot.start, shot.end)
                 for shot in self.project.in_source("shots", self.source_id)]
        if not spans:
            return None
        stretches = []
        for start, end in spans:
            if stretches and stretches[-1][1] == start:
                stretches[-1][1] = end
            else:
                stretches.append([start, end])
        return KnownCuts(self.cut_frames(), tuple(map(tuple, stretches)), source.frame_count)

    # -- the end ----------------------------------------------------------------------

    def close(self):
        """Stop the work in the background and let go of the films."""
        self._timer.stop()
        self._calculate.stop()
        self.jobs.stop_and_wait()
        self.exports.stop_and_wait()
        self._close_readers()
