"""Charts of what is in the project, with every bar and dot tied to its shot or section.

``lab.figures`` draws them, so what is seen here is what is saved as a file.  A chart that
is kept is part of the project; its settings are changed with undo, its numbers never stored.
"""

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QScrollArea, QToolButton, QToolTip, QVBoxLayout, QWidget)

from lab import charts, topics
from lab.model import Shot
from lab.sound import MEASURES
from lab.units import clock, seconds
from lab.wording import with_unit
from ui import icons
from ui.lab import style
from ui.lab.chart_style import StyleFields, TickButton
from ui.lab.choices import Section
from ui.lab.parts import ControlRow, form, label, line_up, tool_button
from ui.lab.side_panel import row_of_buttons, small_button
from ui.widgets.allow import allow, hold
from ui.widgets.info_button import InfoButton
from ui.widgets.section import Section as Fold
from ui.widgets.short_label import ShortLabel
from utils import fonts
from utils.language import counted, tr
from utils.settings import load_setting, save_setting

_DELAY = 80                     # ms after a change
_SIDE = 300
_MARGIN = 12
_DOT = 5.0
_LEAST = 2.5                    # a chosen bar is never thinner
_ID = Qt.UserRole
_KEPT = tuple(name for name in charts.COMMON        # stay with another kind
              if name not in ("limits", "x_title", "y_title"))
_USUAL = "lab_chart_style"
_COPY = 2400                    # pixels across, for the clipboard


def image_of(figure, width):
    from lab import figures
    picture = np.ascontiguousarray(figures.pixels(figure, width))
    height, width = picture.shape[:2]
    return QImage(picture.data, width, height, 4 * width, QImage.Format_RGBA8888).copy()


def _arrow(is_open):
    """The one that stands before the title of a part that folds."""
    return icons.icon("down" if is_open else "right", "#8a8a8a", 11)


class ChartCanvas(QWidget):
    """The drawn chart.  Keys: ← and → go from mark to mark, Return opens."""

    opened = Signal(object)             # a Section

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.on_key = None
        self.figure = None
        self.waits = False              # for the list of fonts, before the first chart
        self.is_light = True            # of a chart without a background: its look
        self.at = None                  # the mark that the keys are on
        self._image = None
        self._sharp = QTimer(self, singleShot=True, interval=_DELAY)
        self._sharp.timeout.connect(self._render)
        self.setMinimumSize(240, 180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName(tr("Chart"))
        session.selection_changed.connect(self.update)

    # -- the picture --------------------------------------------------------------------

    def show_figure(self, figure, words):
        self.figure = figure
        self.waits = False
        self.at = None
        self.setAccessibleDescription(words)
        self._render()

    def area(self):
        """Where the chart lies, with the shape that its file will have."""
        room = QRectF(self.rect()).adjusted(_MARGIN, _MARGIN, -_MARGIN, -_MARGIN)
        if self.figure is None:
            return room
        shape = self.figure.get_figheight() / self.figure.get_figwidth()
        width = max(1.0, min(room.width(), room.height() / shape))
        return QRectF(room.center().x() - width / 2, room.center().y() - width * shape / 2,
                      width, width * shape)

    def _render(self):
        self._sharp.stop()
        if self.figure is None:
            return
        dots = self.devicePixelRatioF()
        self._image = image_of(self.figure, max(200, round(self.area().width() * dots)))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sharp.start()             # until then the old picture is stretched

    # -- its marks ----------------------------------------------------------------------

    def marks(self):
        return self.figure.marks if self.figure is not None else []

    def box_of(self, index):
        """Where a mark is on the screen."""
        from lab import figures
        area = self.area()
        left, top, right, bottom = figures.places(self.figure)[index]
        return QRectF(area.x() + left * area.width(), area.y() + top * area.height(),
                      (right - left) * area.width(), (bottom - top) * area.height())

    def _under(self, place):
        from lab import figures
        area = self.area()
        if self.figure is None or not area.contains(QPointF(place)):
            return None
        return figures.mark_at(self.figure, (place.x() - area.x()) / area.width(),
                               (place.y() - area.y()) / area.height())

    def chosen(self):
        """The places in ``marks()`` of what is selected in the Lab."""
        wanted = set(self.session.selection)
        return [index for index, mark in enumerate(self.marks())
                if wanted.intersection(mark.items)] if wanted else []

    def section_of(self, mark):
        return Section(mark.source, mark.start, mark.end, mark.items[0] if mark.items else "")

    def words_of(self, mark):
        source = self.session.project.sources.get(mark.source)
        if source is None:
            return ""
        if len(mark.items) > 1:
            found = [self.session.project.find(entry) for entry in mark.items]
            count = (counted(len(found), "{n} shot", "{n} shots")
                     if all(isinstance(entry, Shot) for entry in found)
                     else counted(len(found), "{n} section", "{n} sections"))
            return tr("{count}. Click to choose them", count=count)
        item = self.session.project.find(mark.items[0]) if mark.items else None
        label = f"{item.label}\n" if item is not None and item.label else ""
        length = with_unit(seconds(mark.end - mark.start, source.fps), "s")
        return f"{label}{source.title}, {clock(mark.start, source.fps)}, {length}"

    # -- mouse and keys -----------------------------------------------------------------

    def choose(self, mark, more=False):
        """Select what a mark stands for, and move the cursor of the Lab there."""
        session = self.session
        self.at = mark
        items = [entry for entry in mark.items if session.project.find(entry) is not None]
        if mark.source not in session.project.sources:
            return
        if more:
            before = [entry for entry in session.selection if entry not in items]
            taken = len(before) < len(session.selection) and set(items) <= set(session.selection)
            items = before if taken else [*before, *items]
        session.show_film(mark.source)
        session.select(*items)
        if not mark.items:
            session.set_marks((mark.start, mark.end))
        session.go_to(mark.start)
        self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        mark = self._under(event.position())
        more = bool(event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        if mark is not None:
            self.choose(mark, more)
        elif not more:
            self.at = None
            self.session.select()
            self.update()

    def mouseDoubleClickEvent(self, event):
        mark = self._under(event.position())
        if mark is not None and event.button() == Qt.LeftButton:
            self.opened.emit(self.section_of(mark))

    def mouseMoveEvent(self, event):
        self.setCursor(Qt.PointingHandCursor if self._under(event.position())
                       else Qt.ArrowCursor)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            mark = self._under(QPointF(event.pos()))
            QToolTip.showText(event.globalPos(), self.words_of(mark) if mark else "", self)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1}
        order = sorted(self.marks(), key=lambda mark: (mark.source, mark.start, mark.end))
        if event.key() in steps and order:
            chosen = self.chosen()
            now = self.at if self.at is not None else (
                self.marks()[chosen[0]] if chosen else None)
            place = order.index(now) + steps[event.key()] if now is not None else 0
            self.choose(order[min(max(place, 0), len(order) - 1)])
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.at is not None:
            self.opened.emit(self.section_of(self.at))
        elif self.on_key is None or not self.on_key(event):
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), style.BACKGROUND)
            if self.waits:
                painter.setPen(style.DIM)
                painter.drawText(self.area(), Qt.AlignCenter | Qt.TextWordWrap, tr(
                    "Reading the fonts of this computer. Only the first chart waits for this"))
                return
            if self._image is None:
                return
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            if not self.figure.get_facecolor()[3]:          # nothing behind it: show that
                painter.fillRect(self.area(), style.TEXT if self.is_light else style.BACKGROUND)
                painter.fillRect(self.area(), QBrush(QColor(128, 128, 128, 60), Qt.Dense4Pattern))
            painter.drawImage(self.area(), self._image)
            painter.setRenderHint(QPainter.Antialiasing)
            marks = self.marks()
            for index in self.chosen():
                box = self.box_of(index)
                if marks[index].is_dot:
                    self._ring(painter, box.center())
                else:
                    middle = box.center()
                    box.setWidth(max(box.width(), _LEAST))
                    box.setHeight(max(box.height(), _LEAST))
                    box.moveCenter(middle)
                    self._frame(painter, box)
            if self.at is not None and not self.at.items:       # nothing to select
                self._ring(painter, self.box_of(marks.index(self.at)).center())

    @staticmethod
    def _frame(painter, box):
        """A line around, because the colour inside can be what the chart is about."""
        if box.width() < 6 or box.height() < 6:
            painter.fillRect(box, style.ACCENT)
        painter.setBrush(Qt.NoBrush)
        for color, width in ((style.TEXT, 4.5), (style.ACCENT, 2.5)):
            painter.setPen(QPen(color, width))
            painter.drawRect(box)

    @staticmethod
    def _ring(painter, place):
        """White inside dark red: seen on a light and on a dark chart."""
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(style.TEXT, 4.5))
        painter.drawEllipse(place, _DOT, _DOT)
        painter.setPen(QPen(style.ACCENT, 2.5))
        painter.drawEllipse(place, _DOT, _DOT)


class ChartsPanel(QWidget):
    opened = Signal(object)             # a Section
    export_wanted = Signal()
    method_wanted = Signal(str)         # the kind of chart

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.chart_id = ""              # of the kept chart that is shown
        self.spec = self._new("shot_lengths")
        self._old = True
        self._drawn_title = ""          # what the chart is called if nobody names it
        self._fields = {}               # name of the option -> its box
        self._timer = QTimer(self, singleShot=True, interval=_DELAY)
        self._timer.timeout.connect(self.renew)
        self.canvas = ChartCanvas(session)
        self.canvas.opened.connect(self.opened)
        self._build()
        for signal in (session.changed, session.replaced, session.features_changed):
            signal.connect(self.later)
        session.replaced.connect(self._start_again)
        self._fill()

    # -- building -----------------------------------------------------------------------

    def _build(self):
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Charts of this project"))
        self.list.setMaximumHeight(96)
        self.list.currentRowChanged.connect(self._on_list)
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("Kind of chart"))
        for name, kind in charts.KINDS.items():
            self.kind.addItem(kind.title, name)
        self.kind.view().setTextElideMode(Qt.ElideNone)
        self.kind.view().setMinimumWidth(self.kind.view().sizeHintForColumn(0) + 24)
        self.kind.activated.connect(lambda _: self._on_kind(self.kind.currentData()))
        self.question = ShortLabel()
        self.question.setObjectName("quiet")
        self.title = QLineEdit()
        self.title.setAccessibleName(tr("Title of the chart"))
        self.title.editingFinished.connect(
            lambda: self.set_option("title", self.title.text().strip()))
        self.film = self._box(tr("Films of the chart"), self._on_film)
        self.span = self._box(tr("Stretch of the film"), self._on_span)
        self.group = self._box(tr("Group"), lambda value: self.set_option("group", value))
        self.look = self._box(tr("Look"), lambda value: self.set_option("look", value))
        self.size = self._box(tr("Size"), lambda value: self.set_option("size", value))
        self.size.setToolTip(tr("The size on paper or on a slide; the letters go with it"))

        self.some = TickButton(tr("Films to choose from"), tr("All films"), tr("films"))
        self.some.setToolTip(tr("Tick the films that belong in the chart"))
        self.some.ticked.connect(self._on_some)
        self.words = TickButton(tr("Words in the chart"), tr("All of them"), tr("words"))
        self.words.ticked.connect(self._on_words)
        self.more = QToolButton()
        self.more.setObjectName("small")
        self.more.setText(tr("More"))
        self.more.setToolTip(tr("Colours, font, size, names of the axes, background …"))
        self.more.setCheckable(True)
        self.more.setIcon(_arrow(False))
        self.more.setIconSize(QSize(12, 12))        # as high as the button beside it
        self.more.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.more.toggled.connect(self._show_more)
        self.style_fields = StyleFields()
        self.style_fields.changed.connect(lambda values: self.set_options(**values))
        self.style_fields.hide()
        self.styles = QToolButton()
        self.styles.setObjectName("small")
        self.styles.setText(tr("This Style"))
        self.styles.setToolTip(tr("Give this look to other charts"))
        self.styles.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.styles)
        self.for_all = menu.addAction(tr("Give It to All Kept Charts"), self.style_all)
        menu.addAction(tr("Use It for New Charts from Now On"), self.keep_style)
        menu.addSeparator()
        menu.addAction(tr("Go Back to the Plain Style"), self.plain_style)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(self._show_kept)
        self.styles.setMenu(menu)

        self.form = form()
        about = form()
        self.about = about
        for text, widget in ((tr("Films"), self.film), ("", self.some), (tr("Words"), self.words),
                             (tr("Stretch", sense="film"), self.span), (tr("Only in"), self.group)):
            about.addRow(text, widget)
        looks = form()
        for text, widget in ((tr("Title"), self.title), (tr("Look"), self.look),
                             (tr("Size"), self.size)):
            looks.addRow(text, widget)
        self._looks = looks
        inside = QWidget()
        column = QVBoxLayout(inside)
        column.setContentsMargins(8, 2, 8, 8)
        column.setSpacing(0)
        kept = Fold(tr("Kept charts"), "lab_charts_kept", "kept_charts")
        kept.body.addWidget(self.list)
        keep = row_of_buttons(
            (tr("Keep"), tr("Keep this chart in the project. With one that is kept: make a copy"),
             self.keep))
        self.delete_button = small_button(
            tr("Delete Chart"), tr("Take the chosen chart out of the project"), self.delete)
        keep.addWidget(self.delete_button)
        kept.body.addLayout(keep)
        shows = Fold(tr("What it shows"), "lab_charts_shows", "chart_kinds")
        shows.body.addLayout(self.form)
        shows.body.addLayout(about)
        how = Fold(tr("How it looks"), "lab_charts_looks", "chart_style")
        how.body.addLayout(looks)
        folded = QHBoxLayout()
        folded.addWidget(self.more)
        folded.addStretch(1)
        folded.addWidget(self.styles)
        how.body.addLayout(folded)
        how.body.addWidget(self.style_fields)
        for section in (shows, how, kept):
            column.addWidget(section)
        column.addStretch(1)
        side = QScrollArea()
        side.setWidget(inside)
        side.setWidgetResizable(True)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.setFixedWidth(_SIDE)
        side.setFocusPolicy(Qt.NoFocus)
        above = ControlRow()
        above.put(label(tr("Chart")), self.kind)
        above.add_widget(self.question, 1)
        above.put(
            tool_button(tr("About This Chart"), "",
                        tr("How this is calculated, and when it misleads"),
                        lambda: self.method_wanted.emit(self.spec["kind"])),
            tool_button(tr("Copy Picture"), "picture",
                        tr("Copy the picture, to paste it in a text or on a slide"), self.copy),
            tool_button(tr("Export Charts…"), "export", tr("Save charts and tables as files"),
                        self.export_wanted.emit),
            InfoButton("charts"))
        everything = QVBoxLayout(self)
        everything.setContentsMargins(0, 0, 0, 0)
        everything.setSpacing(0)
        everything.addWidget(above)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        everything.addLayout(row, 1)
        row.addWidget(side)
        row.addWidget(self.canvas, 1)

    @staticmethod
    def _box(name, work):
        box = QComboBox()
        box.setAccessibleName(name)
        box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(4)
        box.activated.connect(lambda _: work(box.currentData()))
        return box

    @staticmethod
    def _put(box, entries, value):
        """Offer ``(title, value)`` and show the one that is set."""
        titles = [title for title, _ in entries]
        if [box.itemText(index) for index in range(box.count())] != titles or [
                box.itemData(index) for index in range(box.count())] != [v for _, v in entries]:
            box.clear()
            for title, entry in entries:
                box.addItem(title, entry)
        place = next((index for index, (_, entry) in enumerate(entries) if entry == value), 0)
        box.setCurrentIndex(place)
        box.setToolTip(box.currentText())

    # -- the fields ---------------------------------------------------------------------

    def _fill(self):
        """Show the spec in the fields, and the charts of the project in the list."""
        project, spec = self.session.project, self.spec
        entries = [("", tr("New chart")), *((chart.id, charts.title_of(chart))
                                        for chart in project.charts.values())]
        allow(self.delete_button, self.chart_id, tr("This chart isn't kept"))
        self.list.blockSignals(True)
        if entries != [(self.list.item(row).data(_ID), self.list.item(row).text())
                       for row in range(self.list.count())]:
            self.list.clear()
            for chart_id, title in entries:
                entry = QListWidgetItem(title)
                entry.setData(_ID, chart_id)
                self.list.addItem(entry)
        self.list.setCurrentRow([chart_id for chart_id, _ in entries].index(self.chart_id))
        self.list.blockSignals(False)
        kind = charts.KINDS.get(spec.get("kind"))
        for widget in (self.kind, self.title, self.film, self.span, self.group, self.look,
                       self.size, self.some, self.words, self.style_fields, self.styles):
            hold(widget, self.is_known(), tr("This kind of chart isn't known to this version"))
        if not self.is_known():
            self.question.setText("")
            self._make_fields(())
            return
        self.kind.setCurrentIndex(self.kind.findData(spec["kind"]))
        self.question.setText(kind.question)
        self.question.setToolTip(kind.question)
        self._make_fields(kind.options)
        for option in kind.options:
            field = self._fields[option.name]
            if option.choices is None:
                field.blockSignals(True)
                field.setChecked(spec[option.name])
                field.blockSignals(False)
            else:
                self._put(field, self._choices(option), spec[option.name])
        if not self.title.hasFocus():
            self.title.setText(spec["title"])
        self.title.setPlaceholderText(self._drawn_title or kind.title)
        self._fill_about()
        self._put(self.look, [(title, name) for name, title in charts.LOOKS.items()],
                  spec["look"])
        self._put(self.size, [(title, name) for name, title in charts.SIZE_NAMES.items()],
                  spec["size"])
        self.style_fields.show_spec(spec)

    def _fill_about(self):
        project, spec = self.session.project, self.spec
        films = [(tr("All films"), ""), *((source.title, source.id)
                                      for source in project.sources.values())]
        some = [name for name in spec["sources"] if name in project.sources]
        many = len(project.sources) > 2
        if many or len(some) > 1:
            films.append((tr("Several films"), "some"))
        self._put(self.film, films, "some" if len(some) > 1 else some[0] if some else "")
        self.about.setRowVisible(self.some, len(some) > 1)
        self.some.offer([(source.title, source.id) for source in project.sources.values()], some)
        of = spec.get("of") if charts.KINDS[spec["kind"]].options[0].choices == "topics" else None
        self.about.setRowVisible(self.words, of is not None)
        if of is not None:
            found = [(topic.name, topic.id) for topic in topics.topics(project, of)]
            self.words.offer(found, {key for _, key in found}.difference(spec["without"]))
        spans = [(tr("The whole film") if len(some) == 1 else tr("The whole films"), "")]
        if spec["span"] and some:
            fps = project.sources[some[0]].fps
            spans.append((tr("{start} to {end}", start=clock(spec["span"][0], fps),
                             end=clock(spec["span"][1], fps)), "kept"))
        if self.session.source is not None:
            spans.append((tr("The stretch shown in “One Film”"), "window"))
            spans.append((tr("What is marked now"), "marks"))
        self._put(self.span, spans, "kept" if spec["span"] else "")
        self._put(self.group, [(tr("All of it"), ""), *(
            (f"{group.code}  {group.name}", group.id) for group in project.groups.values())],
            spec["group"])

    def _make_fields(self, options):
        if list(self._fields) == [option.name for option in options] and all(
                field.property("label") == option.label
                for field, option in zip(self._fields.values(), options)):
            return
        while self.form.rowCount():
            self.form.removeRow(0)
        self._fields = {}
        for option in options:
            if option.choices is None:
                field = QCheckBox(option.label)
                field.toggled.connect(lambda on, name=option.name: self.set_option(name, on))
                self.form.addRow(field)
            else:
                field = self._box(option.label, lambda value, name=option.name:
                                  self.set_option(name, value))
                self.form.addRow(option.label, field)
            field.setProperty("label", option.label)
            self._fields[option.name] = field
        line_up(self.form, self.about, self._looks, self.style_fields.form)

    def _choices(self, option):
        """``(title, value)`` for a box; what is set stays in it even if nothing has it now."""
        project, series = self.session.project, self.session.series()
        if isinstance(option.choices, tuple):
            return [(title, value) for value, title in option.choices]
        if option.choices == "topics":
            used = {item.track for item in project.annotations.values() if item.category}
            return [(tr("All, by name"), topics.NAMES), (tr("Groups"), topics.GROUPS),
                    *((tr("Track: {name}",
                          name=track.name), track.id) for track in project.tracks.values()
                      if track.id in used or track.id == self.spec["of"]),
                    (tr("Labels only"), topics.LABELS)]
        if option.choices in ("feature", "measure", "length or feature"):
            known = [(title, name) for name, title in charts.measures(project, series)]
            if option.choices != "measure":
                known = [(title, name) for title, name in known if name in MEASURES or (
                    name == "duration_s" and option.choices != "feature")]
            offered = {name for _, name in known}
            return known + [(tr("{label}: not analysed", label=feature.label), name)
                            for name, feature in MEASURES.items() if name not in offered]
        tracks = [(track.name, track.id) for track in project.tracks.values()
                  if track.kind != "shots"]
        if option.choices == "track":
            return [(tr("First with words"), ""), *tracks, (tr("Groups"), charts.GROUPS)]
        return [(tr("Shots"), "shot"), *((tr("Sections of {title}",
                                         title=title), name) for title, name in tracks)]

    # -- changing the chart -------------------------------------------------------------

    def _show_kept(self):
        kept = bool(self.session.project.charts)
        self.for_all.setEnabled(kept)
        self.for_all.setToolTip("" if kept else tr("Keep a chart first"))

    def is_known(self):
        """Whether this version can draw the chart, and so change it."""
        return (self.spec.get("kind") in charts.KINDS
                and self.spec.get("version", charts.VERSION) == charts.VERSION)

    def set_option(self, name, value):
        self.set_options(**{name: value})

    def set_options(self, **values):
        spec = {**self.spec, **values}
        if spec == self.spec:
            return
        self.spec = charts.complete(spec)
        if self.chart_id:
            self.session.attempt(
                self.session.history.change, self.chart_id, tr("Change chart"),
                join=f"chart {self.chart_id} {' '.join(values)}", spec=self.spec)
        self._fill()
        self.later()

    def _on_kind(self, name):
        if name != self.spec["kind"]:
            spec = charts.new_spec(name, **{key: self.spec[key] for key in _KEPT})
            if self.chart_id:
                self.session.attempt(self.session.history.change, self.chart_id, tr("Change chart"),
                                     spec=spec)
            self.spec = spec
            self._fill()
            self.later()

    def _on_film(self, value):
        films = list(self.session.project.sources)
        if value != "some":
            self.set_options(sources=[value] if value else [], span=None)
        elif len(self.spec["sources"]) < 2:         # begin with all, to untick what isn't wanted
            self.set_options(sources=films, span=None)
            self.some.setFocus()

    def _on_some(self, chosen):
        self.set_options(sources=chosen, **({} if len(chosen) == 1 else {"span": None}))

    def _on_words(self, chosen):
        found = topics.topics(self.session.project, self.spec["of"])
        self.set_options(without=[topic.id for topic in found if topic.id not in chosen])

    # -- how it looks -------------------------------------------------------------------

    def _show_more(self, on):
        self.more.setIcon(_arrow(on))
        if on:
            from lab import figures
            self.style_fields.show_fonts(figures.fonts())
        self.style_fields.setVisible(on)

    @staticmethod
    def _new(kind, **values):
        """A new chart in the style that the researcher likes."""
        usual = load_setting(_USUAL)
        usual = {name: usual[name] for name in charts.STYLE if name in usual} if isinstance(
            usual, dict) else {}
        return charts.complete({**charts.new_spec(kind, **usual), **values})

    def keep_style(self):
        save_setting(_USUAL, charts.style_of(self.spec))
        self.session.message.emit(tr("New charts look like this one from now on"))

    def plain_style(self):
        save_setting(_USUAL, {})
        self.set_options(**charts.style_of(charts.new_spec(self.spec["kind"])), colors={})

    def style_all(self):
        """The same look for every chart that is kept, in one step that can be undone."""
        found, count = charts.style_of(self.spec), 0
        history = self.session.history
        with history.group(tr("Give all charts one style")):
            for chart in list(self.session.project.charts.values()):
                spec = chart.spec
                if spec.get("kind") in charts.KINDS and spec.get(
                        "version", charts.VERSION) == charts.VERSION:
                    history.change(chart.id, spec={**charts.complete(spec), **found})
                    count += 1
        self.session.message.emit(
            counted(count, "1 chart looks like this one", "{n} charts look like this one"))

    def copy(self):
        QApplication.clipboard().setImage(image_of(self.draw(self.spec), _COPY))
        self.session.message.emit(tr("The chart is copied. Paste it in a text or on a slide"))

    def _on_span(self, value):
        session = self.session
        found = {"window": session.window, "marks": session.marks}.get(value)
        if value == "marks" and found is None:
            session.message.emit(tr("Nothing is marked. I and O mark the beginning and the end"))
        elif found:
            self.set_options(sources=[session.source_id], span=[int(frame) for frame in found])
        elif not value:
            self.set_options(span=None)
        self._fill()                    # the box shows what is set, not what was clicked

    def show_kind(self, name, **values):
        """A new chart of this kind, about all films."""
        self.show_chart("")
        self.spec = self._new(name, **values)
        self._fill()
        self.later()

    def show_chart(self, chart_id):
        """Show a kept chart, or with "" one that isn't kept yet."""
        self.chart_id = chart_id if chart_id in self.session.project.charts else ""
        if self.chart_id:
            self._read()
        elif not self.is_known():
            self.spec = self._new("shot_lengths")
        self._fill()
        self.later()

    def _on_list(self, row):
        if row >= 0:
            self.show_chart(self.list.item(row).data(_ID))

    def _read(self):
        spec = dict(self.session.project.charts[self.chart_id].spec)
        self.spec = spec
        if self.is_known():
            self.spec = charts.complete(spec)

    def keep(self):
        chart = charts.new_chart(self.spec)
        if self.session.attempt(self.session.history.add, chart, text=tr("Keep chart")) is None:
            if chart.id not in self.session.project.charts:
                return
        self.show_chart(chart.id)

    def delete(self):
        if not self.chart_id:
            return
        going, self.chart_id = self.chart_id, ""       # what is seen stays, as a new one
        if not self.is_known():
            self.spec = self._new("shot_lengths")
        self.session.attempt(self.session.history.delete, going, text=tr("Delete chart"))
        self._fill()
        self.later()

    # -- drawing ------------------------------------------------------------------------

    def _start_again(self):
        """Another project."""
        self.chart_id = ""
        self.spec = self._new("shot_lengths")

    def later(self):
        self._old = True
        if self.isVisible():
            self._timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        if self._old:
            self.renew()

    def renew(self):
        """Read the project again and draw."""
        self._timer.stop()
        if not fonts.are_listed():
            self._wait_for_fonts()
            return
        from lab import figures         # with matplotlib, which takes half a second
        self._old = False
        if self.chart_id and self.chart_id not in self.session.project.charts:
            self.chart_id = ""          # its making was undone; what is seen stays
        elif self.chart_id:
            self._read()
        self._fill()
        figure = self.draw(self.spec)
        self.canvas.is_light = self.spec.get("look") != "dark"
        words = " ".join(filter(None, (text.get_text() for text in figure.findobj(
            figures.matplotlib.text.Text))))
        self._drawn_title = figure.usual_title
        self.title.setPlaceholderText(figure.usual_title)
        self.canvas.show_figure(figure, words[:2000])
        if self.is_known():
            self.style_fields.show_colors(figure.colors)

    def _wait_for_fonts(self):
        """Only once on a computer; the window can be used meanwhile."""
        self.canvas.waits = True
        self.canvas.update()
        fonts.read()
        self._timer.start()             # to look again whether they are there

    def draw(self, spec):
        from lab import figures
        return figures.figure(spec, charts.tables_for(
            self.session.project, self.session.series(), spec, self.session.sounds()))

    # -- what is remembered -------------------------------------------------------------

    def state(self):
        return {"chart": self.chart_id, "spec": self.spec, "more": self.more.isChecked()}

    def restore(self, state):
        self.more.setChecked(state.get("more") is True)
        spec = state.get("spec")
        self.spec = self._new("shot_lengths")
        if isinstance(spec, dict) and spec.get("kind") in charts.KINDS:
            self.spec = charts.complete(spec)
        self.show_chart(str(state.get("chart") or ""))
