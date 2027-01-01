"""What is known about what is chosen, with every value that can be typed.

Nothing is calculated here: all numbers come from ``lab/``.
"""

from functools import partial
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from lab import coding, compare, shots, stats
from lab.model import Annotation, Shot
from lab.tools import needs
from lab.units import clock, seconds, timecode
from lab.wording import lines, number, with_unit
from ui.lab import actions, style
from ui.lab.parts import FlowRow, form, line_up
from ui.lab.side_panel import small_button
from ui.widgets.frame_spin_box import FrameSpinBox
from ui.widgets.info_button import InfoButton
from ui.widgets.section import Section
from utils.language import counted, tr

_SPEED = (tr("Speed in the picture. It isn't the speed in the real world, unless the camera is "
             "still and the distance is known."))
_POINT_NAMES = {"line": (tr("From"), tr("To")), "angle": (tr("First"), tr("Corner"), tr("Last")),
                "motion_slope": (tr("From"), tr("To"))}


class _Note(QPlainTextEdit):
    """Tells once that the text was changed, when one leaves it."""

    left = Signal()

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.setMaximumHeight(72)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.left.emit()


class Facts(QLabel):
    """Names and values in two columns, which can be chosen and copied as one text."""

    def __init__(self, tip=""):
        super().__init__()
        self._pairs = []
        self.setTextFormat(Qt.RichText)
        self.setFont(style.digits(12))
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.setToolTip(tip)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.setAccessibleName(tr("Values"))

    def show_pairs(self, pairs):
        if pairs == self._pairs:
            return                      # what somebody is choosing stays chosen
        self._pairs = pairs
        self.setText("<table cellspacing=0 cellpadding=1>" + "".join(
            f"<tr><td style='color:#999999; padding-right:12px'>{escape(name)}</td>"
            f"<td>{escape(str(value))}</td></tr>" for name, value in pairs) + "</table>")
        self.setAccessibleDescription(self.plain())
        self._make_room()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._make_room()

    def _make_room(self):
        """A folding section asks for the height once, so a line that wraps needs more."""
        self.setMinimumHeight(max(0, self.heightForWidth(self.width())))

    def plain(self):
        return "\n".join(f"{name}: {value}" for name, value in self._pairs)


class Inspector(QScrollArea):
    method_wanted = Signal(str)         # the kind of measurement

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAccessibleName(tr("Inspector"))
        self._fresh = []                # what to do when the project changes
        self._shown = None
        self._loading = False
        session.selection_changed.connect(self._rebuild)
        session.film_changed.connect(self._rebuild)
        session.replaced.connect(self._rebuild)
        session.changed.connect(self._refresh)
        session.features_changed.connect(self._refresh)
        self._rebuild()

    # -- building ---------------------------------------------------------------------

    def _signature(self):
        """What decides which fields there are."""
        items = self.session.selected()
        return (self.session.source_id, tuple(item.id for item in items),
                tuple(self.session.project.groups), tuple(self.session.project.categories),
                any(getattr(item, "origin", "") == "auto" for item in items))

    def _rebuild(self):
        self._shown = self._signature()
        self._fresh = []
        self._forms = []
        page = QWidget()
        self._column = QVBoxLayout(page)
        self._column.setContentsMargins(10, 8, 10, 8)
        self._column.setSpacing(6)
        self._page = self._column
        items = self.session.selected()
        if len(items) == 1:
            self._show_item(items[0])
        elif items:
            self._show_several(items)
        elif self.session.source is not None:
            self._show_film()
        else:
            self._words(tr("Add a film, or open a project, to begin."))
        self._page.addStretch(1)
        self.setWidget(page)
        line_up(*self._forms)
        self._refresh(True)

    def _refresh(self, built=False):
        if not built and self._signature() != self._shown:
            self._rebuild()
            return
        self._loading = True
        try:
            for renew in self._fresh:
                renew()
        finally:
            self._loading = False

    def _heading(self, text):
        label = QLabel(text)
        label.setFont(style.small(13, True))
        label.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(label, 1)
        row.addWidget(InfoButton("details"), 0, Qt.AlignTop)
        self._column.addLayout(row)
        return label

    def _section(self, title="", name=""):
        """What follows goes into a part that can be folded; without a title, below it."""
        self._column = self._page
        if title:
            section = Section(title, f"lab_details_{name}")
            self._page.addWidget(section)
            self._column = section.body

    def _words(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("aside")
        self._column.addWidget(label)
        return label

    def _form(self):
        fields = form()
        self._forms.append(fields)
        self._column.addLayout(fields)
        return fields

    def _values(self, get, tip=""):
        """A list of names and numbers that can be copied; *get* returns the pairs."""
        facts = Facts(tip)
        self._column.addWidget(facts)
        self._fresh.append(lambda: facts.show_pairs(list(get())))

    def _text(self, form, title, get, put):
        field = QLineEdit()
        field.setAccessibleName(title)
        form.addRow(title, field)

        def renew():
            if not field.isModified() and field.text() != get():
                field.setText(get())
                field.setCursorPosition(0)      # a long one shows how it begins

        def done():
            if field.isModified():
                field.setModified(False)
                put(field.text().strip())
        field.editingFinished.connect(done)
        self._fresh.append(renew)
        return field

    def _note(self, get, put, title=tr("Note")):
        field = _Note()
        field.setAccessibleName(title)
        field.setPlaceholderText(title)
        self._column.addWidget(field)

        def renew():
            if not field.document().isModified() and field.toPlainText() != get():
                field.setPlainText(get())
                field.document().setModified(False)

        def done():
            if field.document().isModified():
                field.document().setModified(False)
                put(field.toPlainText().strip())
        field.left.connect(done)
        self._fresh.append(renew)

    def _spin(self, title, get, put, limits):
        field = QSpinBox()
        field.setKeyboardTracking(False)
        field.setAccessibleName(title)
        field.setRange(*limits)

        def renew():
            value = get()
            if value is not None:
                field.setValue(value)
        field.valueChanged.connect(lambda value: None if self._loading else put(value))
        self._fresh.append(renew)
        return field

    def _frame(self, form, title, get, put, limits, fps):
        """A frame number, which can also be typed as a time, with its time beside it."""
        field = FrameSpinBox()
        field.set_limits(limits[1], float(fps))
        field.setMinimum(limits[0])
        field.setAccessibleName(tr("{title}, frame", title=title))
        field.setToolTip(tr("A frame, or a time as H:MM:SS or H:MM:SS:FF"))
        field.setMinimumWidth(36 + field.fontMetrics().horizontalAdvance(f"{limits[1]}"))
        when = QLabel()
        when.setFont(style.digits(11))
        when.setObjectName("aside")
        row = QHBoxLayout()
        row.addWidget(field, 1)
        row.addWidget(when)
        form.addRow(title, row)

        def renew():
            value = get()
            if value is not None:
                field.setValue(value)
                when.setText(timecode(value, fps))
        field.valueChanged.connect(lambda value: None if self._loading else put(value))
        self._fresh.append(renew)

    def _go_on(self, found, action):
        """Do something about sections; after a single one that was found comes the next."""
        project = self.session.project
        item = project.find(found[0]) if len(found) == len(self.session.selection) == 1 else None
        left = coding.to_check(project, item) if item is not None else []
        action()
        if left and getattr(project.find(found[0]), "origin", "") != "auto":
            self.session.select(left[0], go=True)
            self.session.message.emit(counted(len(left), "1 more to check", "{n} more to check"))

    def _button(self, row, text, tip, action):
        row.addWidget(small_button(text, tip, action))

    # -- one item ---------------------------------------------------------------------

    def _find(self, item_id, name, default=None):
        """Reads a field of an item that may be gone by now."""
        item = self.session.project.find(item_id)
        return default if item is None else getattr(item, name)

    def _change(self, item_id, **values):
        name = next(iter(values))
        self.session.attempt(self.session.history.change, item_id,
                             tr("Change {name}", name=tr(name, sense="field")), None, **values)

    def _show_item(self, item):
        session, item_id = self.session, item.id
        source = session.project.sources[item.source]
        if isinstance(item, Shot):
            row = session.project.in_source("shots", item.source)
            place = next(index for index, shot in enumerate(row, 1) if shot.id == item_id)
            self._heading(tr("Shot {place}", place=place))
        elif isinstance(item, Annotation):
            self._heading(session.project.tracks[item.track].name)
        else:
            self._heading(item.kind.replace("_", " ").capitalize())
        if len(session.project.sources) > 1:
            self._words(source.title)

        form = self._form()
        self._text(form, tr("Label"), lambda: self._find(item_id, "label", ""),
                   lambda text: self._change(item_id, label=text))
        if isinstance(item, Annotation):
            self._word_box(form, item)
        if isinstance(item, (Annotation, Shot)):
            self._span_fields(form, item, source)
        else:
            self._geometry_fields(form, item, source)
        self._actions([item])
        self._section(tr("Values"), "facts")
        self._show_values(item, source)
        row = FlowRow()
        self._button(row, tr("What It Means"), tr("How this is calculated, and when it misleads"),
                     lambda: self.method_wanted.emit(getattr(item, "kind", "duration_s")))
        self._column.addLayout(row)
        self._section(tr("Note and tags"), "note")
        self._note(lambda: self._find(item_id, "note", ""),
                   lambda text: self._change(item_id, note=text))
        form = self._form()
        self._text(form, tr("Tags"), lambda: "; ".join(self._find(item_id, "tags", ())),
                   lambda text: self._change(item_id, tags=tuple(
                       tag.strip() for tag in text.split(";") if tag.strip()))
                   ).setPlaceholderText(tr("tag; tag"))
        self._themes()

    def _word_box(self, form, item):
        track = self.session.project.tracks[item.track]
        if track.kind != "category":
            return
        box = QComboBox()
        box.setAccessibleName(tr("Word"))
        box.addItem("—", "")
        for category_id in track.categories:
            word = self.session.project.categories[category_id]
            box.addItem(f"{word.name}  ({word.key})" if word.key else word.name, category_id)
        form.addRow(tr("Word"), box)
        item_id = item.id
        self._fresh.append(lambda: box.setCurrentIndex(max(0, box.findData(
            self._find(item_id, "category", "")))))
        box.activated.connect(lambda _: self._change(item_id, category=box.currentData()))

    def _span_fields(self, form, item, source):
        item_id, session = item.id, self.session
        self._frame(form, tr("Start"), lambda: self._find(item_id, "start"),
                    lambda frame: session.move_span(item_id, frame, self._find(item_id, "end")),
                    (0, source.frame_count - 1), source.fps)
        self._frame(form, tr("End"), lambda: self._find(item_id, "end"),
                    lambda frame: session.move_span(item_id, self._find(item_id, "start"), frame),
                    (1, source.frame_count), source.fps)

    def _geometry_fields(self, form, item, source):
        item_id, shape = item.id, item.geometry

        def value(name):
            return lambda: (self._find(item_id, "geometry") or {}).get(name)

        def put(name):
            return lambda new: self._reshape(item_id, name, new)
        width, height, count = source.width, source.height, source.frame_count
        for name, title, limits in (("start", tr("Start"), (0, count - 1)),
                                    ("end", tr("End"), (1, count)),
                                    ("frame", tr("Frame"), (0, count - 1))):
            if name in shape:
                self._frame(form, title, value(name), put(name), limits, source.fps)
        if "width" in shape:
            self._pair(form, tr("Left, top"), (value("x"), value("y")), (put("x"), put("y")),
                       ((0, width - 1), (0, height - 1)))
            self._pair(form, tr("Size"), (value("width"), value("height")),
                       (put("width"), put("height")), ((1, width), (1, height)))
        elif item.kind == "point":
            self._pair(form, "x, y", (value("x"), value("y")), (put("x"), put("y")),
                       ((0, width - 1), (0, height - 1)))
        if "points" in shape:
            over_time = item.kind == "motion_slope"
            limits = (((0, count - 1), (0, (width if shape["axis"] == "x" else height) - 1))
                      if over_time else ((0, width - 1), (0, height - 1)))
            for index, name in enumerate(_POINT_NAMES[item.kind]):
                title = tr("{name} (frame, {shape})", name=name,
                           shape=shape['axis']) if over_time else f"{name} (x, y)"

                def get(which, index=index):
                    return lambda: (self._find(item_id, "geometry") or shape)["points"][index][
                        which]

                def move(which, index=index):
                    return lambda new: self._move_point(item_id, index, which, new)
                self._pair(form, title, (get(0), get(1)), (move(0), move(1)), limits)
            if over_time:
                other = "y" if shape["axis"] == "x" else "x"
                form.addRow(tr("At {other}", other=other), self._spin(
                    tr("At {other}", other=other), value("at"), put("at"),
                    (0, (height if other == "y" else width) - 1)))

    def _pair(self, form, title, getters, putters, limits):
        row = QHBoxLayout()
        for index, (get, put, limit) in enumerate(zip(getters, putters, limits)):
            row.addWidget(self._spin(f"{title}, {'first' if index == 0 else 'second'}", get, put,
                                     limit), 1)
        form.addRow(title, row)

    def _reshape(self, item_id, name, new):
        """Take over a typed number; a start past the end takes the end with it."""
        item = self.session.project.find(item_id)
        if item is None:
            return
        shape = {**item.geometry, name: new}
        source = self.session.project.sources[item.source]
        if name == "start" and shape["end"] <= new:
            shape["end"] = min(new + 1, source.frame_count)
        elif name == "end" and shape["start"] >= new:
            shape["start"] = new - 1
        for corner, extent, whole in (("x", "width", source.width), ("y", "height", source.height)):
            if extent in shape and shape[corner] + shape[extent] > whole:
                if name == corner:
                    shape[extent] = whole - shape[corner]
                else:
                    shape[corner] = whole - shape[extent]
        self.session.reshape(item_id, shape)
        self._refresh()

    def _move_point(self, item_id, index, which, new):
        item = self.session.project.find(item_id)
        points = [list(point) for point in item.geometry["points"]]
        points[index][which] = new
        self.session.reshape(item_id, {**item.geometry, "points": points})
        self._refresh()                 # back to what holds, if it was refused

    def _show_values(self, item, source):
        item_id, fps = item.id, source.fps

        def known():
            now = self.session.project.find(item_id)
            if now is None:
                return []
            if isinstance(now, (Annotation, Shot)):
                length = now.end - now.start
                found = [(tr("Duration"), " · ".join((with_unit(seconds(length, fps), "s"), tr(
                             "{number} frames", number=number(length))))),
                         (tr("From"), clock(now.start, fps)), (tr("To"), clock(now.end, fps))]
                if isinstance(now, Shot):
                    found.append((tr("Begins with"), tr(now.transition, sense="value")))
                if isinstance(now, Shot) or now.origin == "auto":
                    found.append((tr("Found"), tr("by you") if now.origin == "manual" else
                                  tr("automatically, {number} % sure",
                                     number=number(100 * now.confidence, 2))))
                if isinstance(now, Shot):
                    if shots.is_partial(self.session.project, now):
                        found.append((tr("Length"), tr("not known: a part wasn't analysed")))
                return found
            found = lines(now.kind, now)
            if now.kind == "motion_slope" or now.method:
                found.append((tr("Method"), now.method or "—"))
            return found
        self._values(known, _SPEED if getattr(item, "kind", "") == "motion_slope" else "")
        if getattr(item, "kind", "") == "motion_slope":
            self._words(_SPEED)
        if getattr(item, "kind", "") and needs(item.kind) == "pictures":
            state = self._words("")
            self._fresh.append(lambda: state.setText(self._why_empty(item_id)))

    def _why_empty(self, item_id):
        item = self.session.project.find(item_id)
        if item is None or item.value is not None:
            return ""
        if self.session.file_of(item.source) is None:
            return tr("The film isn't on this computer, so it can't be measured.")
        if self.session.could_not_measure(item):
            return tr("This region couldn't be measured.")
        return tr("Measuring every frame…")

    # -- several items, themes, actions -------------------------------------------------

    def _show_several(self, items):
        self._heading(tr("{items} items chosen", items=len(items)))

        def known():
            present = [item for item in self.session.selected() if hasattr(item, "source")]
            spans = [(item.source, item.start, item.end) for item in present]
            return [(row.name, with_unit(row.first, row.unit)) for row in compare.rows(
                compare.numbers(self.session.project, spans, self.session.series()))
                if row.first is not None]
        self._actions(items)
        self._section(tr("Values"), "facts")
        self._values(known, tr("SD is that of all of these, not an estimate for others "
                               "(population SD)"))
        self._themes()

    def _themes(self):
        project = self.session.project
        if not project.groups:
            return
        self._section(tr("In groups"), "groups")
        members = self.session.selected_members()
        for group in project.groups.values():
            box = QCheckBox(f"{group.code}  {group.name}")
            box.setTristate(len(members) > 1)
            box.setStyleSheet(f"QCheckBox {{ color: {group.color or style.NO_COLOR} }}")
            self._column.addWidget(box)

            def renew(box=box, group_id=group.id):
                now = self.session.project.groups.get(group_id)
                if now is None:
                    return
                inside = sum(coding.is_in(now, member)
                             for member in self.session.selected_members())
                box.setCheckState(Qt.Unchecked if not inside else Qt.Checked
                                  if inside == len(self.session.selection) else
                                  Qt.PartiallyChecked)
            self._fresh.append(renew)
            box.clicked.connect(lambda _=False, group_id=group.id: self.session.attempt(
                coding.toggle, self.session.history, group_id, self.session.selected_members()))

    def _actions(self, items):
        row = FlowRow()
        self._column.addLayout(row)
        first = items[0]
        if len(items) == 1:
            self._button(row, tr("Go To"), tr("Show where it begins"),
                         lambda: self.session.select(first.id, go=True))
            if getattr(first, "kind", "") and first.geometry.get("step"):
                self._button(row, tr("Refine"), tr("I checked the first and last frame on the film "
                                                   "itself: the times are exact to one frame"),
                             lambda: self.session.refine(first.id))
            if getattr(first, "kind", "") == "region":
                self._button(row, tr("Through Time"),
                             tr("Measure the same region in every frame of the marked time, or of "
                                "the shot"),
                             lambda: actions.through_time(self.session, first.id))
            if isinstance(first, Shot) and first.origin == "auto":
                self._button(row, tr("Confirm Cut"), tr("The cut at its beginning is right. A new "
                                                        "search leaves it as it is"),
                             lambda: self.session.attempt(shots.confirm, self.session.history,
                                                          first.id))
        found = [item.id for item in items
                 if isinstance(item, Annotation) and item.origin == "auto"]
        if found:
            self._button(row, tr("It's right") if len(items) == 1 else tr("They're right"),
                         tr("You checked it. Then it counts as yours, and a new search leaves it "
                            "as it is. The Lab goes on to the next one that was found"),
                         partial(self._go_on, found, partial(
                             self.session.attempt, coding.confirm, self.session.history, found)))
        if len(items) > 1 and all(isinstance(item, Shot) for item in items):
            self._button(row, tr("Join"), tr("Make one shot of these"),
                         lambda: self.session.attempt(shots.merge, self.session.history,
                                                      self.session.selection))
        text, tip = ((tr("Delete cut"), tr("Join this shot to the one before it")) if isinstance(
            first, Shot) and len(items) == 1 else (tr("Delete"), tr("Delete what is chosen")))
        self._button(row, text, tip, partial(self._go_on, found, partial(
            actions.delete_chosen, self.session)))

    # -- the film ---------------------------------------------------------------------

    def _show_film(self):
        source_id = self.session.source_id
        source = self.session.source
        self._heading(source.title)
        form = self._form()
        for title, name in ((tr("Title"), "label"), (tr("Director"), "director")):
            self._text(form, title, lambda name=name: self._find(source_id, name, ""),
                       lambda text, name=name: self._change(source_id, **{name: text}))
        self._text(form, tr("Year"), lambda: str(self._find(source_id, "year") or ""),
                   lambda text: self._set_year(source_id, text))
        self._text(form, tr("Archive"), lambda: self._find(source_id, "archive", ""),
                   lambda text: self._change(source_id, archive=text))

        def facts():
            now = self.session.project.sources.get(source_id)
            if now is None:
                return []
            rate = float(now.fps)
            found = [(tr("File"), now.name), (tr("Length"), clock(now.frame_count, now.fps)),
                     (tr("Frames"), number(now.frame_count)),
                     (tr("Speed"), tr("{rate:.6g} frames/s", rate=rate)),
                     (tr("Picture"),
                      tr("{width} × {height} px", width=now.width, height=now.height))]
            if now.pixel_aspect != 1:
                found.append((tr("Pixel shape"), f"{float(now.pixel_aspect):.4g} : 1"))
            if now.variable_rate:
                found.append((tr("Times"), tr("approximate, the frame rate varies")))
            if self.session.file_of(source_id) is None:
                found.append((tr("File"), tr("not found on this computer")))
            return found
        self._section(tr("The file"), "file")
        self._values(facts)
        self._section(tr("Shots"), "shots")
        self._values(lambda: self._rhythm(source_id),
                     tr("SD is that of all these shots (population SD)"))
        self._section(tr("Note"), "film_note")
        self._note(lambda: self._find(source_id, "note", ""),
                   lambda text: self._change(source_id, note=text))

    def _set_year(self, source_id, text):
        if not text:
            self._change(source_id, year=None)
        elif text.isdigit():
            self._change(source_id, year=int(text))
        else:
            self.session.message.emit(tr("A year is a number"))
            self._refresh()

    def _rhythm(self, source_id):
        project = self.session.project
        if source_id not in project.sources or not project.in_source("shots", source_id):
            return [(tr("Shots"), tr("none yet"))]
        chosen = stats.select(project, source_id)
        now = stats.describe(stats.lengths(project, chosen.shots))
        found = [(tr("Shots"), number(now.count)), (tr("ASL (mean)"), with_unit(now.asl, "s")),
                 (tr("MSL (median)"), with_unit(now.msl, "s")), (tr("SD"), with_unit(now.sd, "s")),
                 (tr("Shortest"), with_unit(now.shortest, "s")),
                 (tr("Longest"), with_unit(now.longest, "s")),
                 (tr("Per minute"), number(now.per_minute))]
        if chosen.left_out:
            found.append((tr("Left out"), tr("{left_out} whose length isn't known",
                                         left_out=len(chosen.left_out))))
        checked = shots.agreement(project, source_id)
        if checked is not None:
            found.append((tr("Search"), tr("{found} found, {kept} kept, {moved} moved, {removed} "
                                           "removed, {added} added", found=checked.found,
                                       kept=checked.kept, moved=checked.moved,
                                       removed=checked.removed, added=checked.added)))
            if checked.unchecked:
                found.append((tr("Not checked"), number(checked.unchecked)))
        return found
