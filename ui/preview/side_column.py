"""The column beside the volume: the tools that are on, how the volume looks, and its time.

Only the controls are here.  What they do is connected in :mod:`ui.preview.preview_3d`.
"""

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractSlider, QAbstractSpinBox, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from ui import icons
from ui.preview.look import BLENDS
from ui.preview.record_panel import RecordPanel
from ui.widgets import background_menu, rows
from ui.widgets.choice import Choice
from ui.widgets.fill_sliders import FillSliders
from ui.widgets.popup_button import SideMenuButton
from ui.widgets.section import Section
from ui.widgets.shape_controls import ShapeControls
from ui.widgets.view_panels import ClipPanel, SoundPanel, SpinPanel
from ui.widgets.visible_controls import VisibleControls
from utils.language import tr

#: How many pixels wide or high the pictures of the volume may be; 0 is as they are
QUALITIES = {
    "Low (512)": 512,
    "Medium (1024)": 1024,
    "High (2048)": 2048,
    "Ultra (4096)": 4096,
    "Full": 0,
}

_LEAST_WIDTH = 290

_NAVIGATION_HELP = (
    (tr("Turn"), tr("Drag, or scroll with two fingers")),
    (tr("Move"), tr("Shift + drag or scroll, or drag with the middle button")),
    (tr("Zoom"), tr("Pinch, mouse wheel, or drag with the right button")),
    (tr("Tilt"), tr("⌘ + drag (Ctrl on other systems)")),
    (tr("Scan"), tr("Drag the travelling frame or its handle; Space plays")),
    (tr("Centre"), tr("Double-click a point of the volume")),
    (tr("Views"), tr("1 front, 2 back, 3 left, 4 right, 5 top, 6 bottom")),
    ("", tr("0 three-quarter, F fit, P parallel")),
)


class SideColumn(QScrollArea):
    """Sections below each other; only up and down can be scrolled."""

    def __init__(self, view):
        """*view* is the ``Preview3D``."""
        super().__init__(view)
        self.setObjectName("sideColumn")
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self._contents = QWidget()
        self._contents.setObjectName("sideColumnBody")
        self._column = QVBoxLayout(self._contents)
        self._column.setContentsMargins(12, 2, 12, 8)
        self._column.setSpacing(0)

        self.record = RecordPanel(view.recorder)
        self.spin = SpinPanel(view.camera)
        self.clip = ClipPanel(view.clipping, view.looking_along)
        self.sound = SoundPanel(view.sound)
        #: What is there only while it is on, the newest thing to look at first
        self.tools = (self.record, self.spin, self.clip, self.sound)
        self.look = self._look()
        self.time = self._time()
        self.about = self._about()
        sections = (*self.tools, self.look, self.time, self.about)
        for section in sections:
            # As high as its text needs at this width, which a Maximum would not allow
            section.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            self._column.addWidget(section)
        self._column.addStretch(1)
        self.setWidget(self._contents)
        self.verticalScrollBar().rangeChanged.connect(self._make_room)
        # Wheels and single keys belong to the volume, not to what was clicked last
        for control in self._contents.findChildren(QWidget):
            if isinstance(control, (QComboBox, QAbstractSlider, QAbstractSpinBox)):
                control.installEventFilter(self)
            if control.focusPolicy() & Qt.ClickFocus and not isinstance(
                    control, QAbstractSpinBox):
                control.setFocusPolicy(Qt.TabFocus)

        self._line_up()
        # As wide as the widest section needs, also those that aren't there yet: nothing may
        # move sideways while one works
        least = max(section.body.parentWidget().sizeHint().width() for section in sections
                    if section is not self.about)
        self.setFixedWidth(max(_LEAST_WIDTH, least + 24))

    def _line_up(self):
        rows.align([tool.grid for tool in self.tools] + [
            self._looks, self.visible.layout(), self._opacities, self.shape.layout(),
            self.planes.layout()])

    def showEvent(self, event):
        super().showEvent(event)
        self._line_up()                 # only now the texts have the font of the theme

    def _make_room(self, _least, most):
        """The scroll bar takes the margin, so that the controls stay as wide as they are."""
        left, top, _, bottom = self._column.getContentsMargins()
        self._column.setContentsMargins(
            left, top, 12 - self.verticalScrollBar().sizeHint().width() if most else 12, bottom)

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Wheel:    # scrolling the column must not change a value
            event.ignore()
            return True
        return False

    def sizeHint(self):
        return QSize(self.width(), 200)     # the volume says how high it is

    # -- how the volume looks ------------------------------------------------------------

    def _look(self):
        section = Section(tr("Look"), "3d_look", "look")
        self._looks = rows.Rows()
        self.looks_button = SideMenuButton(tr("Choose or Save"))
        self.looks_button.setToolTip(
            tr("Looks: choose how the volume looks, or save how it looks now"))
        self.looks_button.setFocusPolicy(Qt.TabFocus)
        self._looks.row(tr("Look:"), self.looks_button)
        section.body.addLayout(self._looks)

        # Which parts of the frames are visible (only for cuboid fill)
        self.visible = VisibleControls()
        section.body.addWidget(self.visible)

        grid = self._opacities = rows.Rows()
        self.opacity, self.opacity_note = _percent(
            tr("Opacity"), tr("Adjust mesh transparency (5–100 %)"))
        grid.row(tr("Opacity:"), self.opacity, self.opacity_note)
        # Whole frames in an orthogonal volume have their own opacity
        self.frames, self.frames_note = _percent(
            tr("Opacity of the frames"), tr("Opacity of the whole frames (5–100 %)"))
        self._frames_row = grid.row(tr("Frames:"), self.frames, self.frames_note)
        self.blend = Choice(BLENDS)
        self.blend.setAccessibleName(tr("Blend"))
        self.blend.setToolTip(
            tr("Standard — true depth-sorted transparency; every layer is\n"
               "    composited correctly from any viewing angle (default).\n"
               "\n"
               "The variants below are order-dependent looks.  '(front)' makes\n"
               "the near side see-through; '(far)' makes the far side see-through:\n"
               "Ghost — uniform transparency through the whole volume\n"
               "Depth fade — one side stays opaque, the other fades out\n"
               "X-ray — faint, additive-looking layers on a dark background")
        )
        self._blend_row = grid.row(tr("Blend:"), self.blend)
        self.background_menu = background_menu.BackgroundMenu(gradients=True, parent=self)
        self.background = SideMenuButton()
        self.background.setToolTip(tr("Change background colour"))
        self.background.setMenu(self.background_menu)
        self.background.setFocusPolicy(Qt.TabFocus)
        self.show_background(None)
        grid.row(tr("Background:"), self.background)
        self.quality = Choice(QUALITIES)
        self.quality.setAccessibleName(tr("Quality"))
        self.quality.setToolTip(
            tr("Max texture resolution for preview.  Lower = faster, higher = sharper.\n"
               "Captures use the current preview quality.")
        )
        grid.row(tr("Quality:"), self.quality)
        self.quality_note = QLabel()
        self.quality_note.setObjectName("infoLabel")
        self.quality_note.setWordWrap(True)
        self.quality_note.setVisible(False)
        grid.under(self.quality_note)
        self.wireframe = QCheckBox(tr("Wireframe"))
        self.wireframe.setToolTip(tr("Only the edges of the volume, or its pictures"))
        grid.under(self.wireframe)
        section.body.addLayout(grid)
        return section

    def show_background(self, name):
        self.background.setIcon(background_menu.sample(name))
        self.background.setText(f" {background_menu.title(name)}")

    # -- its time ------------------------------------------------------------------------

    def _time(self):
        section = Section(tr("Time"), "3d_time", "time")
        # The line along which the frames stand (only for cuboid fill)
        self.shape = ShapeControls()
        section.body.addWidget(self.shape)
        self.planes = FillSliders()
        section.body.addWidget(self.planes)
        self.loading = QWidget()
        self.loading.setObjectName("loadingRow")
        row = QHBoxLayout(self.loading)
        row.setContentsMargins(0, 0, 0, 0)
        self.loading_note = QLabel()
        self.loading_note.setObjectName("infoLabel")
        row.addWidget(self.loading_note, 1)
        self.loading_button = QPushButton()
        self.loading_button.setObjectName("rowButton")
        self.loading_button.setFocusPolicy(Qt.TabFocus)
        row.addWidget(self.loading_button)
        self.loading.setVisible(False)
        section.body.addWidget(self.loading)        # see show_loading
        self.flip = QPushButton(tr("Flip Time"))
        self.flip.setObjectName("rowButton")
        self.flip.setToolTip(
            tr("Invert time — flip the volume so the last frame\nbecomes the readable front"))
        icons.put(self.flip, "flip_time", 16)
        self.flip.setFocusPolicy(Qt.TabFocus)
        section.body.addWidget(self.flip, 0, Qt.AlignLeft)
        return section

    # -- what it is ------------------------------------------------------------------------

    def _about(self):
        section = Section(tr("About this volume"), "3d_about", opens=False)
        self._facts = QLabel()
        self._facts.setWordWrap(True)
        section.body.addWidget(self._facts)
        keys = rows.Rows()
        for what, how in _NAVIGATION_HELP:
            text = QLabel(how)
            text.setWordWrap(True)
            text.setObjectName("infoLabel")
            label = keys.row(what, text)[0]
            label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        section.body.addLayout(keys)
        return section

    def show_facts(self, text):
        self._facts.setText(text)
        self._facts.setVisible(bool(text))

    # -- what is there ---------------------------------------------------------------------

    def show_kind(self, kind):
        """Only what this *kind* of scene can have: "fill", "orthogonal" or None."""
        for widget in (self.visible, *self._blend_row, self.shape, self.planes):
            widget.setVisible(kind == "fill")
        for widget in self._frames_row:
            widget.setVisible(kind == "orthogonal")

    def show_loading(self, comparing):
        """Put the progress below what causes it: “Show” compares frames, the rest reads them."""
        section, above = ((self.look, self.visible) if comparing and self.look.is_open()
                          else (self.time, self.planes))
        if section.body.indexOf(self.loading) < 0:
            section.body.insertWidget(section.body.indexOf(above) + 1, self.loading)

    def set_summaries(self):
        """What is set, for the sections that are folded."""
        fill = not self.planes.isHidden()
        look = [tr(self.blend.currentText())] if fill else []
        look.append(f"{self.opacity.value()} %")
        if fill and not self.visible.least.isHidden():
            look.append(self.visible.what.currentText())
        self.look.set_summary(", ".join(look))
        self.time.set_summary(
            f"{self.shape.kind.currentText()}, {self.planes.count_label.text()}" if fill else "")

    def reveal(self, section):
        """Open a *section* and scroll to it."""
        section.set_open(True)
        self._contents.layout().activate()
        self._contents.resize(self._contents.width(), self._contents.sizeHint().height())
        self.ensureWidgetVisible(section, 0, 0)


def _percent(name, tip):
    """A slider for an opacity, and the label that says how much."""
    slider = QSlider(Qt.Horizontal)
    slider.setRange(5, 100)
    slider.setValue(100)
    slider.setMinimumWidth(70)
    slider.setAccessibleName(name)
    slider.setToolTip(tip)
    return slider, QLabel("100 %")
