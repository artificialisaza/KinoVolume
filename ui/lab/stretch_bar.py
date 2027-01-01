"""Which stretch of the film the views show: the whole film or a part of it, in figures."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QMenu, QVBoxLayout, QWidget

from lab import LabError
from lab.features import FEATURES
from lab.sound import HEARD
from lab.units import clock, parse_time, seconds
from ui.lab.parts import ControlRow, tool_button
from ui.lab.timeline import TONES
from ui.widgets.allow import allow
from ui.widgets.info_button import InfoButton
from utils.language import tr


class StretchBar(QWidget):
    """One row above the timeline.  The picture, slices, volume and rows follow it."""

    def __init__(self, session, timeline, parent=None):
        super().__init__(parent)
        self.session, self.timeline = session, timeline
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self._row = row = ControlRow(below=True)
        column.addWidget(row)
        self.whole = self._button(
            tr("Whole Film"), tr("Show the whole film, and again the part you were in (W)"),
            self._on_whole)
        self.whole.setCheckable(True)
        self.shot = self._button(tr("Shot"), tr("Show only the shot at the current frame"),
                                 lambda: self._show(self._shot()))
        self.marked = self._button(
            tr("Marked"), tr("Show only what is between the marks In (I) and Out (O)"),
            lambda: self._show(session.marks))
        self.chosen = self._button(
            tr("Chosen"), tr("Show only what is chosen, from the first beginning to the last end"),
            lambda: self._show(self._chosen()))
        self.back = self._button(
            tr("Back"), tr("One stretch back, equally long"), lambda: self._turn(-1), "left")
        self.start = self._field(tr("From"))
        self.end = self._field(tr("To"))
        self.on = self._button(tr("On"), tr("One stretch on, equally long"), lambda: self._turn(1),
                               "right")
        self.long = QLabel()
        self.long.setObjectName("quiet")
        for widget in (self.whole, self.shot, self.marked, self.chosen):
            row.put(widget)
        row.put(InfoButton("stretch"))
        row.add_line()
        for widget in (self.back, self.start, QLabel("–"), self.end, self.on, self.long):
            row.put(widget)
        row.add_stretch()
        self.curves = self._button(tr("Curves"), tr("Which curves are shown below the tracks"),
                                   menu=QMenu(self))
        self.curves.menu().aboutToShow.connect(self._fill_curves)
        row.put(self.curves)
        for signal in (session.window_changed, session.film_changed, session.marks_changed,
                       session.selection_changed, session.changed, session.replaced,
                       session.cursor.moved):
            signal.connect(self.renew)
        self.renew()

    def resizeEvent(self, event):
        """Without room for all, the length goes first: the title of the volume has it too."""
        super().resizeEvent(event)
        with_it = self._row.sizeHint().width() + (
            0 if self.long.isVisibleTo(self) else self.long.sizeHint().width() + 4)
        self.long.setVisible(self.width() >= with_it)

    def _button(self, text, tip, work=None, icon="", menu=None):
        button = tool_button(text, icon, tip, work, menu=menu, words=not icon)
        button.setAccessibleName(tip.split(",")[0])
        button.setFocusPolicy(Qt.TabFocus)       # the keys stay with the views
        return button

    def _field(self, name):
        field = QLineEdit()
        field.setAccessibleName(tr("{name} this time", name=name))
        field.setToolTip(tr("{name} this time, such as 1:02, 0:01:02.5, 62.5 (seconds) or "
                            "00:01:02:12 (timecode)", name=name))
        field.ensurePolished()                  # the theme decides about the letters
        figures = field.fontMetrics().horizontalAdvance("0:00:00.000")
        field.setFixedWidth(max(96, figures + 22))      # a time without its hour is a wrong time
        field.setAlignment(Qt.AlignCenter)
        field.setFocusPolicy(Qt.StrongFocus)
        field.editingFinished.connect(lambda: self._on_field(field))
        return field

    def _fill_curves(self):
        """All that can be shown.  What isn't calculated yet says so and can't be chosen."""
        menu, session = self.curves.menu(), self.session
        menu.clear()
        seen, sound = session.features(), session.sound()
        for title, entries, known, lacking in (
                (tr("Seen"), {name: feature.label for name, feature in FEATURES.items()},
                 seen is not None and seen.done.any(), tr("{label}: not analysed")),
                (tr("Heard"), {TONES: tr("Tones")} | {
                    name: feature.label for name, feature in HEARD.items()},
                 sound is not None, tr("{label}: nobody has listened"))):
            menu.addSection(title)
            for name, label in entries.items():
                there = bool(known) and (name == TONES or not self._is_blank(name))
                action = menu.addAction(label if there else lacking.format(label=label))
                action.setCheckable(True)
                action.setChecked(there and name in self.timeline.features)
                action.setEnabled(there)
                action.toggled.connect(
                    lambda shown, name=name: self.timeline.show_curve(name, shown))

    def _is_blank(self, name):
        values = self.session.values_of(name)
        return values is None or bool(np.isnan(values).all())

    # -- what can be shown ----------------------------------------------------------------

    def _shot(self):
        shot = self.session.shot_at()
        return shot and (shot.start, shot.end)

    def _chosen(self):
        session = self.session
        spans = [(item.start, item.end) for item in session.selected()
                 if getattr(item, "source", None) == session.source_id
                 and getattr(item, "end", None) is not None]
        return (min(start for start, _ in spans), max(end for _, end in spans)) if spans else None

    # -- working --------------------------------------------------------------------------

    def _show(self, span):
        if span and self.session.source is not None:
            self.session.set_window(*span)
        self.renew()

    def _on_whole(self):
        self.session.toggle_whole()
        self.renew()

    def _turn(self, way):
        if self.session.source is not None:
            start, end = self.session.window
            self.session.set_window(start + way * (end - start), end + way * (end - start))

    def _on_field(self, field):
        session = self.session
        if session.source is None or not field.isModified():
            return
        field.setModified(False)
        start, end = session.window
        try:
            frame = parse_time(field.text(), session.source.fps)
            if frame > session.source.frame_count:
                raise LabError(tr("The film ends at ")
                               + clock(session.source.frame_count, session.source.fps))
            if field is self.start:
                start, end = frame, end if end > frame else frame + end - start
            else:
                start, end = start if start < frame else max(0, frame - (end - start)), frame
            if end <= start:
                raise LabError(tr("The stretch has to end after it begins"))
            session.set_window(start, end)
        except LabError as error:
            session.message.emit(str(error))
        self.renew()

    def renew(self):
        session, source = self.session, self.session.source
        self.setEnabled(source is not None)
        if source is None:
            return
        start, end = session.window
        self.whole.setChecked(session.is_whole())
        self.whole.setToolTip(
            tr("Back to the part you were in (W)") if session.is_whole() and session.fragment
            else tr("Show the whole film, and again the part you were in (W)"))
        if session.is_whole() and session.fragment is None:
            self.whole.setToolTip(tr("The whole film is shown already"))
        self.whole.setEnabled(not session.is_whole() or session.fragment is not None)
        allow(self.shot, self._shot() is not None,
              tr("There is no shot here yet. “Analyse” finds the shots"))
        allow(self.marked, session.marks is not None,
              tr("Mark a beginning with I and an end with O first"))
        allow(self.chosen, self._chosen() is not None, tr("Choose a shot or a section first"))
        allow(self.back, start > 0, tr("This is the beginning of the film"))
        allow(self.on, end < source.frame_count, tr("This is the end of the film"))
        for field, frame in ((self.start, start), (self.end, end)):
            if not (field.hasFocus() and field.isModified()):
                field.setText(clock(frame, source.fps))
        long = float(seconds(end - start, source.fps))
        self.long.setText(f"{long:.1f} s" if long < 120 else tr("{value:.1f} min", value=long / 60))
