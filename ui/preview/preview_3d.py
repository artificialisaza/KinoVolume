"""Interactive 3D preview using PyVistaQt for cuboid visualization."""

import logging
from dataclasses import replace

import numpy as np
from PIL import Image
import pyvista as pv
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker
from vtkmodules.vtkRenderingOpenGL2 import vtkTextureObject

from PySide6.QtCore import QEvent, QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from config import PREVIEW_TEXTURE_MAX
from export import backdrop
from export.fill_scene import layout_from_settings, list_frames
from export.time_shape import KINDS, TWIST, TimeShape
from export.time_shape import length as time_length
from models.time_map import TimeMap
from ui.preview import camera_math
from ui.preview import look as view_look
from ui.preview.camera_controller import CameraController
from ui.preview.clipping import Clipping
from ui.preview.fill_volume import FillVolume
from ui.preview.frame_planes import FramePlanes, picture_limit
from ui.preview.frame_strip import FrameStrip
from ui.preview.navigation import Navigation, NavigationSettings
from ui.preview.playback import TYPING_WIDGETS
from ui.preview.moves_panel import MovesPanel
from ui.preview.record_panel import LiveRecorder, RecordPanel
from ui.preview.safe_frame import SafeFrame
from ui.preview.scan_panel import ScanPanel
from ui.preview.scene_director import SSAA, SceneDirector
from ui.preview.texture_tiles import (
    bilinear_position, breaks_within, grid_mesh, quad_position, split_for_texture,
)
from ui.preview.two_colors import TwoColors
from ui.preview.volume_scan import VolumeScan
from ui.preview.volume_sound import VolumeSound
from ui.widgets.fill_sliders import FillSliders
from ui.widgets.choice import Choice
from ui.widgets.floating_panel import FloatingPanel
from ui.widgets.preview_toolbar import PreviewToolbar
from ui.widgets.shape_controls import ShapeControls
from ui.widgets.visible_controls import VisibleControls
from ui.widgets.view_panels import (
    VIEW_BUTTONS, ClipPanel, SoundPanel, SpinPanel, ViewsPanel, panel_style,
)
from utils import preferences
from utils.captures import capture_path, captures_dir
from utils.language import tr

logger = logging.getLogger(__name__)

# Preview quality presets: label → max texture dimension (0 = unlimited)
_QUALITY_PRESETS = {
    "Low (512)": 512,
    "Medium (1024)": 1024,
    "High (2048)": 2048,
    "Ultra (4096)": 4096,
    "Full": 0,
}

# Used until the graphics card has told us its own limit
_SAFE_TEXTURE_LIMIT = 8192
# "Full" asks first above this amount of picture data
_FULL_WARN_BYTES = 2 * 1024**3

# The longer side of a large picture of the camera button
_LARGE_CAPTURE = 3840

# Scenes that can be exported as they are shown
_EXPORT_TIPS = {
    "fill": tr("Save these planes, with this spacing and orientation, as a 3D file"),
    "orthogonal": tr("Save the two slices and the frames shown here as a 3D file"),
}

_ZOOM_STEP = 1.3       # of the zoom buttons and keys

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

_SLIDER_MS = 16        # the fill sliders redraw at most this often
_LOADED_MS = 100       # newly loaded planes are shown in batches


def _memory():
    """Bytes of pictures that a volume may keep, as the settings of the app say."""
    return preferences.get("fill_memory") * 1_000_000


class Preview3D(QWidget):
    """Embeddable 3D preview widget for textured cuboid display."""

    # Emitted when oblique control points are moved in the 3D mask selector.
    # Carries a list of 4 (x, y, t) tuples.
    oblique_points_changed = Signal(list)

    # The user picked another preview quality ("Low" ... "Ultra", "Full").
    quality_changed = Signal(str)

    # Moved in the panel: frames shown (0 = default), spacing, keep length.
    fill_settings_changed = Signal(int, float, bool)

    # All frames of the film that are shown but have no picture yet; answer with
    # show_frame().  Sent after every change and whenever the scene is drawn anew.
    frames_needed = Signal(list)

    # The user wants to say where the film of a scanned volume is.
    film_wanted = Signal()

    # A picture of the view was saved here.
    captured = Signal(str)

    # "Export this view..." was clicked.
    export_view_clicked = Signal()

    # "Looks" was clicked; carries where its menu belongs.
    looks_clicked = Signal(QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._output_dir = None  # set by main_window before a result is drawn
        self._capture_name = ""
        self._last_display_call = None  # (method_name, args, kwargs) for re-render
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # --- 3D plotter fills the widget ---
        self.plotter = QtInteractor(self)
        backdrop.paint(self.plotter, None)
        # Enable supersampling antialiasing to smooth visible edges of textured
        # cuboids and cylinders.  SSAA gives the best quality for crisp edges
        # at the cost of a small performance hit; falls back gracefully if the
        # active VTK backend doesn't support it.
        try:
            self.plotter.enable_anti_aliasing("ssaa")
        except Exception:
            try:
                self.plotter.enable_anti_aliasing("msaa", multi_samples=8)
            except Exception:
                try:
                    self.plotter.enable_anti_aliasing("fxaa")
                except Exception:
                    pass
        # Smooth polygon and line rendering as a secondary defence against
        # jagged edges on textured face borders.
        try:
            ren = self.plotter.renderer
            ren.SetUseFXAA(True)
        except Exception:
            pass

        # Anti-aliasing / transparency interaction.
        # SSAA (enabled above) is a *custom render pass* that bypasses VTK's
        # depth peeling.  The "Standard" blend needs depth peeling to composite
        # translucent layers correctly from any angle (true order-independent
        # transparency), so whenever a *translucent* Standard scene is shown we
        # temporarily swap SSAA for FXAA + depth peeling (see _set_render_mode).
        # Opaque scenes and the order-dependent blends keep the crisper SSAA.
        self._max_peels = 8
        self._depth_peeling_active = False

        layout.addWidget(self.plotter.interactor, 1)

        # Orthogonal only: the timeline for whole frames
        self.frame_strip = FrameStrip(self)
        self.frame_strip.setVisible(False)
        layout.addWidget(self.frame_strip)

        # Verify hardware-accelerated rendering is active.  If VTK falls back
        # to software rendering (Mesa/OSMesa), the 3D preview will be very slow
        # — especially for cuboid fill with many textured planes.  Log a warning
        # so the user knows to check their OpenGL setup.
        try:
            ren_win = self.plotter.render_window
            if hasattr(ren_win, 'GetReport'):
                report = ren_win.GetReport()
                if report and ("Software" in report or "Mesa" in report
                               or "llvmpipe" in report):
                    logger.warning(
                        "VTK appears to be using software rendering: %s. 3D preview performance "
                        "will be degraded. Ensure your system has hardware OpenGL drivers.",
                        report.strip()[:200],
                    )
                else:
                    logger.info("VTK render window report: %s",
                                report.strip()[:200] if report else "N/A")
        except Exception:
            pass

        # --- Floating preview toolbar (top-right) ---
        self._toolbar = PreviewToolbar(self, over_3d=True)
        self._toolbar.set_rotate_visible(False)   # no 2D rotation in 3D view
        self._toolbar.set_pan_visible(False)       # VTK handles 3D pan natively
        self._toolbar.set_info_visible(True)       # show navigation help button
        self._toolbar.set_view3d_visible(True)     # straighten / invert / reset
        self._toolbar.zoom_in_clicked.connect(lambda: self.camera.zoom_by(_ZOOM_STEP))
        self._toolbar.zoom_out_clicked.connect(lambda: self.camera.zoom_by(1 / _ZOOM_STEP))
        self._toolbar.bg_color_changed.connect(self._set_bg_color)
        self._toolbar.two_colors_clicked.connect(self._choose_two_colors)
        self._toolbar.capture_clicked.connect(self._capture)
        self._toolbar.info_clicked.connect(self._show_info_popup)
        self._toolbar.straighten_clicked.connect(self._straighten)
        self._toolbar.invert_time_clicked.connect(self._invert_time)
        self._toolbar.reset_view_clicked.connect(lambda: self.show_view("home"))
        self._toolbar.wireframe_clicked.connect(self._toggle_wireframe)
        self._toolbar.views_toggled.connect(self._show_views_panel)
        self._toolbar.spin_toggled.connect(self.set_spinning)
        self._toolbar.clip_toggled.connect(self.set_clipping)
        self._toolbar.scan_toggled.connect(self.set_scanning)
        self._toolbar.record_toggled.connect(self.set_recording)
        self._toolbar.moves_toggled.connect(self.set_moves)
        self._toolbar.looks_clicked.connect(self.looks_clicked)
        self._toolbar.sound_toggled.connect(self.set_sounding)
        #: Remembers how each volume was left; has ``left(scene, look)`` and ``wanted(scene)``
        self.looks = None
        self._look_wanted = None  # for the scene that is about to be drawn
        self._scene_id = None
        self._time_inverted = False
        self._wireframe_on = False

        # --- Camera: only this controller moves it ---
        self.camera = CameraController(
            self._camera_pose, self._place_camera, self._draw, parent=self)
        settings = NavigationSettings()
        self.navigation = Navigation(
            self.plotter.interactor, self.camera, settings, parent=self)
        self.navigation.picked.connect(self._centre_on_pixel)
        self.clipping = Clipping()

        # --- Panels on the left, opened from the toolbar ---
        self._views_panel = ViewsPanel(settings, self)
        self._views_panel.view_chosen.connect(self.show_view)
        self._views_panel.parallel_changed.connect(self.camera.set_parallel)
        self._views_panel.closed.connect(lambda: self._show_views_panel(False))
        self._spin_panel = SpinPanel(self.camera, self)
        self._spin_panel.closed.connect(lambda: self.set_spinning(False))
        self._clip_panel = ClipPanel(self.clipping, self._looking_along, self)
        self._clip_panel.changed.connect(self._draw_clipped)
        self._clip_panel.closed.connect(lambda: self.set_clipping(False))
        self.recorder = LiveRecorder(self)
        self.recorder.changed.connect(self._on_recording)
        self._record_panel = RecordPanel(self.recorder, self)
        self._record_panel.closed.connect(self._close_record_panel)
        # The film's sound beside the volume: an extra, off by default
        self.sound = VolumeSound(self, self.plotter)
        self.sound.changed.connect(self._draw_sound)
        self._sound_panel = SoundPanel(self.sound, self)
        self._sound_panel.changed.connect(self._on_sound_changed)
        self._sound_panel.closed.connect(lambda: self.set_sounding(False))
        self._sound_panel.locate_clicked.connect(self.film_wanted)
        self._panels = (self._record_panel, self._views_panel, self._spin_panel,
                        self._clip_panel, self._sound_panel)
        for panel in self._panels:
            panel.installEventFilter(self)
        self._add_shortcuts()

        # --- Floating overlay container (bottom-right) ---
        self._overlay = FloatingPanel(self, over_3d=True)
        self._overlay.setObjectName("preview3dOverlay")
        self._overlay.setStyleSheet(panel_style("preview3dOverlay"))
        overlay_layout = QVBoxLayout(self._overlay)
        overlay_layout.setContentsMargins(8, 6, 8, 6)
        overlay_layout.setSpacing(4)

        # --- Collapse / expand toggle row ---
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(0, 0, 0, 0)
        toggle_row.addStretch()
        self._overlay_toggle = QPushButton("—")
        self._overlay_toggle.setFixedSize(28, 12)
        self._overlay_toggle.setToolTip(tr("Collapse / expand panel"))
        self._overlay_toggle.setCursor(Qt.PointingHandCursor)
        self._overlay_toggle.setFocusPolicy(Qt.NoFocus)
        self._overlay_toggle.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #aaa; font-size: 10px; }"
            "QPushButton:hover { background: rgba(80,80,80,180); border-radius: 3px; }"
        )
        self._overlay_toggle.clicked.connect(self._toggle_overlay_collapse)
        toggle_row.addWidget(self._overlay_toggle)
        overlay_layout.addLayout(toggle_row)

        # Container for collapsible overlay body
        self._overlay_body = QWidget()
        self._overlay_body.setAutoFillBackground(False)
        overlay_body_layout = QVBoxLayout(self._overlay_body)
        overlay_body_layout.setContentsMargins(0, 0, 0, 0)
        overlay_body_layout.setSpacing(4)
        self._overlay_collapsed = False

        # Opacity row
        opacity_row = QHBoxLayout()
        opacity_row.setSpacing(4)
        ol = QLabel(tr("Opacity:"))
        opacity_row.addWidget(ol)
        self._opacity_slider = QSlider(Qt.Horizontal)
        self._opacity_slider.setRange(5, 100)
        self._opacity_slider.setValue(100)
        self._opacity_slider.setFixedWidth(100)
        self._opacity_slider.setToolTip(tr("Adjust mesh transparency (5–100 %)"))
        self._opacity_slider.valueChanged.connect(self._on_opacity_changed)
        opacity_row.addWidget(self._opacity_slider)
        self._opacity_label = QLabel("100 %")
        self._opacity_label.setFixedWidth(36)
        opacity_row.addWidget(self._opacity_label)
        overlay_body_layout.addLayout(opacity_row)

        # Blend mode row (visible only for cuboid fill)
        self._blend_row = QWidget()
        blend_layout = QHBoxLayout(self._blend_row)
        blend_layout.setContentsMargins(0, 0, 0, 0)
        blend_layout.setSpacing(4)
        bl = QLabel(tr("Blend:"))
        blend_layout.addWidget(bl)
        self._blend_combo = Choice(view_look.BLENDS)
        self._blend_combo.setFixedWidth(150)
        self._blend_combo.setToolTip(
            tr("Standard — true depth-sorted transparency; every layer is\n"
               "    composited correctly from any viewing angle (default).\n"
               "\n"
               "The variants below are order-dependent looks.  '(front)' makes\n"
               "the near side see-through; '(far)' makes the far side see-through:\n"
               "Ghost — uniform transparency through the whole volume\n"
               "Depth fade — one side stays opaque, the other fades out\n"
               "X-ray — faint, additive-looking layers on a dark background")
        )


        self._blend_combo.name_changed.connect(self._on_blend_changed)
        blend_layout.addWidget(self._blend_combo)
        self._blend_row.setVisible(False)
        overlay_body_layout.addWidget(self._blend_row)

        # Which parts of the frames are visible (only for cuboid fill)
        self._visible_controls = VisibleControls()
        self._visible_controls.changed.connect(self._on_visible_changed)
        self._visible_controls.setVisible(False)
        overlay_body_layout.addWidget(self._visible_controls)

        # The line along which they stand (only for cuboid fill)
        self._shape_controls = ShapeControls()
        self._shape_controls.changed.connect(self._on_shape_changed)
        self._shape_controls.setVisible(False)
        overlay_body_layout.addWidget(self._shape_controls)

        # Whole frames in an orthogonal volume have their own opacity
        self._frames_row = QWidget()
        frames_layout = QHBoxLayout(self._frames_row)
        frames_layout.setContentsMargins(0, 0, 0, 0)
        frames_layout.setSpacing(4)
        frames_layout.addWidget(QLabel(tr("Frames:")))
        self._frames_slider = QSlider(Qt.Horizontal)
        self._frames_slider.setRange(5, 100)
        self._frames_slider.setValue(100)
        self._frames_slider.setFixedWidth(100)
        self._frames_slider.setAccessibleName(tr("Opacity of the frames"))
        self._frames_slider.setToolTip(tr("Opacity of the whole frames (5–100 %)"))
        self._frames_slider.valueChanged.connect(self._on_frames_opacity_changed)
        frames_layout.addWidget(self._frames_slider)
        self._frames_label = QLabel("100 %")
        self._frames_label.setFixedWidth(36)
        frames_layout.addWidget(self._frames_label)
        self._frames_row.setVisible(False)
        overlay_body_layout.addWidget(self._frames_row)

        # Preview Quality row
        quality_row = QHBoxLayout()
        quality_row.setSpacing(4)
        ql = QLabel(tr("Quality:"))
        quality_row.addWidget(ql)
        self._quality_combo = Choice(_QUALITY_PRESETS)
        default_idx = list(_QUALITY_PRESETS.keys()).index("High (2048)")
        self._quality_combo.setCurrentIndex(default_idx)
        self._quality_combo.setFixedWidth(120)
        self._quality_combo.setToolTip(
            tr("Max texture resolution for preview.  Lower = faster, higher = sharper.\n"
               "Captures use the current preview quality.")
        )
        self._quality_combo.name_changed.connect(self._on_quality_changed)
        quality_row.addWidget(self._quality_combo)
        overlay_body_layout.addLayout(quality_row)
        self._quality_note = QLabel("")
        self._quality_note.setVisible(False)
        overlay_body_layout.addWidget(self._quality_note)

        # Fill only: sliders, loading and export
        self._fill_row = QWidget()
        fill_layout = QVBoxLayout(self._fill_row)
        fill_layout.setContentsMargins(0, 0, 0, 0)
        fill_layout.setSpacing(4)
        self._fill_sliders = FillSliders()
        self._fill_sliders.changed.connect(self._on_fill_sliders)
        self._loading_row = QWidget()
        loading_layout = QHBoxLayout(self._loading_row)
        loading_layout.setContentsMargins(0, 0, 0, 0)
        self._loading_label = QLabel()
        loading_layout.addWidget(self._loading_label)
        loading_layout.addStretch()
        self._loading_btn = QPushButton()
        self._loading_btn.setFocusPolicy(Qt.NoFocus)
        self._loading_btn.clicked.connect(self._on_loading_clicked)
        loading_layout.addWidget(self._loading_btn)
        self._loading_row.setVisible(False)
        # Above the sliders: the panel grows upwards, so they stay put.
        fill_layout.addWidget(self._loading_row)
        fill_layout.addWidget(self._fill_sliders)
        self._fill_row.setVisible(False)
        overlay_body_layout.addWidget(self._fill_row)
        self._export_btn = QPushButton(tr("Export this view…"))
        self._export_btn.clicked.connect(self.export_view_clicked)
        self._export_btn.setVisible(False)
        overlay_body_layout.addWidget(self._export_btn, alignment=Qt.AlignLeft)

        overlay_layout.addWidget(self._overlay_body)
        self._overlay.installEventFilter(self)
        self.frame_strip.installEventFilter(self)

        self._dims = None
        self._mesh_actors = []
        self._surfaces = []          # (name, actor) of those that show a picture
        self._scene_kind = None  # "fill", "orthogonal" or None for the others
        self._time_shape = TimeShape()
        self._bg_transparent = False  # track transparent background for captures
        self._background = None       # as in a look: a name, "clear" or None
        # Cuboid-fill depth ordering.  The stacked frame planes are translucent
        # and VTK renders translucent actors in their add-order rather than
        # depth-sorted, which made the old "Standard" blend composite correctly
        # only when viewed from the back.  For a true "Standard" we keep the
        # planes sorted back-to-front relative to the camera so every layer is
        # visible from any angle.  The planes themselves belong to FillVolume.
        self._fill = FillVolume(self.plotter, _memory(), parent=self)
        self._fill.plane_added.connect(self._on_plane_added)
        self._fill.changed.connect(self._on_planes_loaded)
        # One frame travelling through the volume
        self.scan = VolumeScan(self, self.plotter, self.camera, self._fill)
        self.scan.changed.connect(self._draw_scan)
        self.navigation.grabber = self.scan
        self.scan_panel = ScanPanel(self.scan, self)
        self.scan_panel.setVisible(False)
        self.scan_panel.installEventFilter(self)
        self.scan_panel.locate_clicked.connect(self.film_wanted)
        layout.addWidget(self.scan_panel)
        # Moves of the camera and rendering them as a video
        self._exact_opacity = None  # of a move; the slider only knows whole percents
        self.director = SceneDirector(self)
        self.safe_frame = SafeFrame(self, self.plotter.interactor)
        self.moves_panel = MovesPanel(self, self.director)
        self.moves_panel.setVisible(False)
        self.moves_panel.installEventFilter(self)
        layout.addWidget(self.moves_panel)
        self._fill_layout = None  # what is on screen; the export uses the same
        self._fill_paths = []
        self._fill_dimensions = None
        self._slider_timer = self._single_shot(_SLIDER_MS, self._show_fill_layout)
        self._loaded_timer = self._single_shot(_LOADED_MS, self._draw_loaded_planes)

        # Whole frames in an orthogonal volume
        self._frames = FramePlanes(self.plotter)
        self._frame_list = []  # survives a redraw of the same scene
        self._frames_timer = self._single_shot(_SLIDER_MS, self._draw_frames)

        # State for re-rendering at different quality levels / full-quality capture
        self._current_max_tex = PREVIEW_TEXTURE_MAX
        self._last_display_call = None   # (method_name, args, kwargs)
        self._capturing = False          # True while doing a full-quality capture
        self._largest_texture = None     # (original size, shown size) in pixels
        self._full_approved = False      # user accepted a very large "Full" scene
        self._gpu_texture_limit = None

    def _single_shot(self, milliseconds, action):
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(milliseconds)
        timer.timeout.connect(action)
        return timer

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_overlay()
        self._toolbar.reposition()

    def eventFilter(self, watched, event):
        # The panel's contents changed: rows come and go with the scene.
        # The strip below it takes its height from the view.
        if (watched is self._overlay and event.type() == QEvent.LayoutRequest
                or watched in (self.frame_strip, self.scan_panel, self.moves_panel) and event.type() in (
                    QEvent.Show, QEvent.Hide, QEvent.Resize)):
            self._position_overlay()
        elif watched in self._panels and event.type() == QEvent.LayoutRequest:
            self._position_panels()
        return super().eventFilter(watched, event)

    def _position_panels(self):
        """Stack the open panels in the top left corner."""
        y = 10
        for panel in self._panels:
            if not panel.isHidden():
                panel.adjustSize()
                panel.move(10, y)
                panel.raise_()
                y += panel.height() + 8

    def _position_overlay(self):
        self._overlay.adjustSize()
        margin = 10
        x = self.width() - self._overlay.width() - margin
        strip = sum(below.height() for below in (self.frame_strip, self.scan_panel, self.moves_panel)
                    if below.isVisible())
        y = self.height() - strip - self._overlay.height() - margin
        self._overlay.move(max(0, x), max(0, y))
        self._overlay.raise_()

    def _toggle_overlay_collapse(self):
        """Collapse or expand the overlay panel body."""
        self._overlay_collapsed = not self._overlay_collapsed
        self._overlay_body.setVisible(not self._overlay_collapsed)
        # Keep the line indicator unchanged in both states
        self._position_overlay()

    # ------------------------------------------------------------------
    # New toolbar methods
    # ------------------------------------------------------------------

    def set_output_dir(self, output_dir: str, name: str = ""):
        """Tell the preview where captures go, and what their names begin with."""
        self._output_dir = output_dir
        self._capture_name = name

    def quality(self) -> str:
        """The chosen quality: Low, Medium, High, Ultra or Full."""
        return self._quality_combo.currentText().split(" ")[0]

    def set_quality(self, label: str):
        """Choose a quality for the next ``display_*`` call.

        Doesn't redraw and doesn't emit ``quality_changed``.
        """
        for index, preset in enumerate(_QUALITY_PRESETS):
            if preset.split(" ")[0].lower() == label.lower():
                self._quality_combo.blockSignals(True)
                self._quality_combo.setCurrentIndex(index)
                self._quality_combo.blockSignals(False)
                self._current_max_tex = _QUALITY_PRESETS[preset]
                return

    def choose_quality(self, label):
        """Draw the volume on screen again in another quality."""
        if label != self.quality():
            self.set_quality(label)
            self._on_quality_changed(self._quality_combo.currentText())

    def show_navigation(self):
        """How zooming feels was changed elsewhere."""
        self._views_panel.show_settings()

    def _set_bg_color(self, color):
        """From the menu: a QColor, or a name as in export.backdrop."""
        if isinstance(color, QColor):
            color = backdrop.CLEAR if color.alpha() == 0 else color.name()
        self.set_background(color)
        self.plotter.render()

    def _choose_two_colors(self):
        """Ask for a gradient; the view shows it while the question is open."""
        before = self._background
        dialog = TwoColors(before if backdrop.is_gradient(before) else backdrop.DARK, self)
        dialog.changed.connect(self._set_bg_color)
        self._set_bg_color(dialog.name())
        if not dialog.exec():
            self._set_bg_color(before)
        dialog.deleteLater()

    def background(self):
        """As in export.backdrop; None is the colour of the interface."""
        return self._background

    def set_background(self, name):
        """Change it without drawing."""
        self._background = name
        self._bg_transparent = name == backdrop.CLEAR
        self._place_sound()
        backdrop.paint(self.plotter, name)

    def captures_dir(self):
        """The folder for pictures and videos of this view."""
        return captures_dir(self._output_dir)

    def set_memory(self):
        """The amount of memory in the settings of the app is another one now."""
        self._fill.set_budget(_memory())

    def _capture(self):
        """Save a PNG screenshot of the 3D view at the current preview quality."""
        path = capture_path(self.captures_dir(), self._capture_name, "3d", "png")
        size = self.capture_size()
        if size != self.plotter.render_window.GetSize() and not self.recorder.running:
            self._capture_larger(path, size)
            self.captured.emit(path)
            return

        handle = self.scan.show_handle(False)  # a tool, not part of the picture
        self.plotter.render()
        self.plotter.screenshot(
            path, transparent_background=self._bg_transparent,
        )
        self.scan.show_handle(handle)
        self.plotter.render()
        self.captured.emit(path)

    def capture_size(self):
        """The pixels of a picture that is taken now, as the settings of the app say.

        Never less than on screen, and never more than the graphics card can draw.
        """
        width, height = self.plotter.render_window.GetSize()
        longer = side = max(width, height)
        if preferences.get("capture_size") == preferences.LARGE:
            side = max(longer, min(_LARGE_CAPTURE, self.director.largest_side()))
        return round(width * side / longer), round(height * side / longer)

    def _capture_larger(self, path, size):
        """The same view, drawn once more with more pixels."""
        self.director.start_pictures(clear=self._bg_transparent)
        try:
            Image.fromarray(self.director.take(size)).save(path)
        finally:
            self.director.end_pictures()
            self.plotter.render()

    def _on_quality_changed(self, text):
        """Redraw the current scene at the newly selected quality."""
        self._current_max_tex = _QUALITY_PRESETS[text]
        self.quality_changed.emit(self.quality())
        self._redraw()

    def _redraw(self):
        """Draw the current scene again from the same place."""
        if self._last_display_call is None:
            return
        if self._scene_kind == "fill":
            self._show_fill_layout()
            return
        pose = self.camera.goal()
        saved_opacity = self._opacity_slider.value()
        method_name, args, kwargs = self._last_display_call
        getattr(self, method_name)(*args, **kwargs)
        self.camera.jump(pose)
        self._opacity_slider.setValue(saved_opacity)

    # ------------------------------------------------------------------
    # Textures
    # ------------------------------------------------------------------

    def texture_limit(self):
        """Largest texture side this graphics card can show in full detail."""
        if self._gpu_texture_limit is None:
            window = self.plotter.render_window
            window.MakeCurrent()
            size = vtkTextureObject.GetMaximumTextureSize(window)
            if size <= 0:
                return _SAFE_TEXTURE_LIMIT  # no answer yet; ask again next time
            self._gpu_texture_limit = size
        return self._gpu_texture_limit

    def _fit(self, img, max_width=0, max_height=0):
        """Reduce *img* to the chosen quality and to the given extra limits.

        Each side is limited separately.  A face of 1920 x 24000 at High
        becomes 1920 x 2048; scaling both sides alike would leave 164 pixels
        across.  Records the largest picture for the quality note.
        """
        height, width = img.shape[:2]
        quality = self._current_max_tex or max(width, height)
        new_w = min(width, quality, max_width or width)
        new_h = min(height, quality, max_height or height)
        if self._largest_texture is None or (
                width * height > np.prod(self._largest_texture[0])):
            self._largest_texture = ((width, height), (new_w, new_h))
        if (new_w, new_h) == (width, height):
            return img
        return np.array(Image.fromarray(img).resize((new_w, new_h), Image.LANCZOS))

    def _fit_single(self, img):
        """Like :meth:`_fit`, for a surface that is drawn with one texture."""
        limit = self.texture_limit()
        return self._fit(img, max_width=limit, max_height=limit)

    def _add_textured_surface(self, position, img, us=(0.0, 1.0), vs=(0.0, 1.0),
                              name="Slice", **mesh_options):
        """Add a surface showing *img*, in several pieces if it's very large.

        ``position(u, v)`` gives the 3D points; *us* and *vs* are grid lines.
        *name* is what the surface is called in a Blender scene.
        """
        for tile in split_for_texture(img, self.texture_limit()):
            tile_us, tile_vs = us, vs
            if tile.u_range != (0.0, 1.0):
                tile_us = breaks_within(us, *tile.u_range)
            if tile.v_range != (0.0, 1.0):
                tile_vs = breaks_within(vs, *tile.v_range)
            points, quads, u, v = grid_mesh(position, tile_us, tile_vs)
            mesh = pv.PolyData(points, quads)
            mesh.active_texture_coordinates = tile.texture_coordinates(
                u, v).astype(np.float32)
            actor = self.plotter.add_mesh(
                mesh, texture=pv.numpy_to_texture(np.ascontiguousarray(tile.image)),
                smooth_shading=False, **mesh_options)
            self._add_surface(name, actor)

    def _add_surface(self, name, actor):
        """*actor* is a part of the volume that shows a picture."""
        self._mesh_actors.append(actor)
        self._surfaces.append((name, actor))

    def _add_textured_quad(self, corners, coordinates, img, **mesh_options):
        """Add a flat face from four corners and their (u, v)."""
        self._add_textured_surface(
            quad_position(corners, coordinates), self._fit(img), **mesh_options)

    def _approve_full(self, pixels):
        """Before a very large scene at Full, ask; fall back to Ultra."""
        if self._current_max_tex != 0 or self._full_approved:
            return
        size = 4 * pixels
        if size <= _FULL_WARN_BYTES:
            return
        if self._ask_full(size / 1024**3):
            self._full_approved = True
        else:
            self.set_quality("Ultra")
            self.quality_changed.emit("Ultra")

    def _ask_full(self, gigabytes):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setText(tr("Full quality needs about {gigabytes:.1f} GB of graphics memory.",
                       gigabytes=gigabytes))
        box.setInformativeText(
            tr("The preview may become slow or run out of memory. Ultra limits each picture to 4096 "
               "pixels a side. Saved files aren't affected."))
        ultra = box.addButton(tr("Use Ultra"), QMessageBox.RejectRole)
        full = box.addButton(tr("Use Full"), QMessageBox.AcceptRole)
        box.setDefaultButton(ultra)
        box.exec()
        return box.clickedButton() is full

    def _update_quality_note(self):
        """Say whether the picture on screen is complete."""
        why = ""
        if self._scene_kind == "fill":
            detail = self._fill.detail()
            self._largest_texture = detail and detail[:2]
            if detail and detail[2]:
                why = tr(" to fit in memory")
        self._quality_note.setVisible(self._largest_texture is not None)
        if self._largest_texture is None:
            return
        original, shown = self._largest_texture
        if original == shown:
            text = tr("Showing {shown} × {shown2} (full)", shown=shown[0], shown2=shown[1])
        else:
            side = 0 if original[0] - shown[0] > original[1] - shown[1] else 1
            text = tr("Reduced from {original} to {shown} px{why}", original=original[side],
                      shown=shown[side], why=why)
        self._quality_note.setText(text)
        self._quality_note.setToolTip(
            tr("The largest picture in this view. Saved images and exported files always use every "
               "pixel."))

    def _show_info_popup(self):
        """Show a small popup with 3D navigation instructions."""
        from PySide6.QtWidgets import QFrame, QLabel
        popup = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        popup.setAttribute(Qt.WA_StyledBackground, True)
        popup.setStyleSheet(
            "QFrame {"
            "  background: #2b2b2b;"
            "  border: 1px solid #4a4a4a;"
            "  border-radius: 6px;"
            "  padding: 4px;"
            "}"
            "QLabel { background: transparent; color: #e0e0e0; font-size: 12px; }"
        )
        label = QLabel(
            tr("<b>3D Navigation</b><br><br><table cellspacing='4'>")
            + "".join(f"<tr><td><b>{what}</b></td><td>{how}</td></tr>"
                      for what, how in _NAVIGATION_HELP)
            + "</table>",
            popup,
        )
        label.setContentsMargins(10, 8, 10, 8)
        label.setWordWrap(False)
        from PySide6.QtWidgets import QVBoxLayout
        lay = QVBoxLayout(popup)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(label)
        popup.adjustSize()
        # Position below the info button
        btn_pos = self._toolbar._info_btn.mapToGlobal(
            QPoint(0, self._toolbar._info_btn.height() + 4)
        )
        popup.move(btn_pos)
        popup.show()

    def begin_scene(self, scene):
        """Announce which result is about to be drawn.

        Wireframe, inverted time, spinning and the clip plane belong to the
        scene they were set on.  They survive a redraw of the same scene and
        are cleared for a different one.  Returns True for a different scene.
        """
        if scene == self._scene_id:
            return False
        self.recorder.stop()
        self.moves_panel.leave_scene()
        if self.looks is not None:
            if self._scene_id is not None and self._dims is not None:
                self.looks.left(self._scene_id, view_look.take(self))
            self._look_wanted = self.looks.wanted(scene) if scene is not None else None
        self._scene_id = scene
        self._time_inverted = (self._look_wanted or {}).get(
            view_look.COLOURS, {}).get("inverted", False)
        self._wireframe_on = False
        self.set_spinning(False)
        self.set_clipping(False)
        self.set_scanning(False)
        self.set_sounding(False)
        self.clipping.reset()
        self._frame_list = []
        self._frames_slider.setValue(100)
        # A quality change must not redraw the scene we are leaving.
        self._last_display_call = None
        self._full_approved = False
        return True

    def empty(self):
        """Show nothing: the files of the scene are about to go."""
        self.begin_scene(None)
        self.scan.set_result(None)
        self.sound.set_result(None)
        self._start_scene()
        self._dims = None
        self.plotter.render()

    def _start_scene(self, images=(), kind=None):
        """Common first step of every ``display_*`` method.

        *images* are the original pictures, used to judge memory at Full.
        *kind* is "fill" or "orthogonal", which have their own controls.
        """
        self._approve_full(sum(img.shape[0] * img.shape[1] for img in images))
        if kind != "fill":
            self._fill.clear()
            self._slider_timer.stop()
        self._frames.clear()
        self.sound.wall.clear()
        self.plotter.clear()
        self._mesh_actors.clear()
        self._surfaces.clear()
        self._largest_texture = None
        self.navigation.enabled = True
        self._scene_kind = kind
        for row in (self._fill_row, self._blend_row, self._visible_controls,
                    self._shape_controls):
            row.setVisible(kind == "fill")
        self._frames_row.setVisible(kind == "orthogonal")
        self.frame_strip.setVisible(kind == "orthogonal" and not self.scan.on)
        self._export_btn.setVisible(kind in _EXPORT_TIPS)
        self._export_btn.setToolTip(_EXPORT_TIPS.get(kind, ""))
        self._export_btn.setEnabled(True)
        if kind != "fill":
            self._exact_opacity = None
            self._opacity_slider.setValue(100)

    def _finish_scene(self):
        """Common last step of every ``display_*`` method."""
        self._update_quality_note()
        self._place_home()
        self._toolbar.set_clip_enabled(True)
        self._toolbar.set_scan_enabled(self.scan.is_available())
        self.scan.set_volume(self._dims, self._time_inverted)
        self._toolbar.set_sound_enabled(self.sound.is_available())
        self._place_sound()
        self._toolbar.set_moves_enabled(True)
        self._toolbar.set_looks_enabled(True)
        self.moves_panel.enter_scene(self._scene_id)
        if self._wireframe_on or self._scene_kind == "fill":
            self._apply_wireframe()  # fill planes may be kept from another scene
        wanted, self._look_wanted = self._look_wanted, None
        if wanted is not None:
            self.director.quietly(lambda: view_look.put(self, wanted))
        self._apply_opacity()

    def scene(self):
        """The volume on screen as :meth:`begin_scene` named it, or None."""
        return self._scene_id if self._dims is not None else None

    def look(self):
        """How the volume is looked at now: a dictionary as in :mod:`ui.preview.look`."""
        return view_look.take(self)

    def set_look(self, wanted):
        """Look at the volume on screen like this."""
        if self._dims is None:
            return
        self.moves_panel.leave()
        self.set_spinning(False)
        self.director.quietly(lambda: view_look.put(self, wanted))
        self._update_quality_note()
        self.plotter.render()

    def is_fill(self):
        return self._scene_kind == "fill"

    def is_inverted(self):
        return self._time_inverted

    def set_inverted(self, inverted):
        if inverted != self._time_inverted:
            self._invert_time()

    def is_wireframe(self):
        return self._wireframe_on

    def set_wireframe(self, on):
        if on != self._wireframe_on:
            self._wireframe_on = on
            self._apply_wireframe()

    def blend(self):
        return self._blend_combo.currentText()

    def set_blend(self, name):
        self._blend_combo.setCurrentText(name)

    def frames_opacity(self):
        return self._frames_slider.value() / 100.0

    def set_frames_opacity(self, opacity):
        self._frames_slider.setValue(round(100 * opacity))

    def planes(self):
        """``(count, spacing, keep length)`` of a filled volume."""
        return self._fill_sliders.values()

    def set_planes(self, count, spacing, keep_length):
        """Choose them, without drawing."""
        if (count, spacing, keep_length) != self._fill_sliders.values():
            self._fill_sliders.set_values(count, spacing, keep_length)
            self.fill_settings_changed.emit(count, spacing, keep_length)
            self._show_fill_layout(render=False)

    def display_cuboid(self, face_images, dimensions):
        """Render a textured cuboid from 6 face images.

        face_images: dict  name→(H,W,3) uint8 numpy array
        dimensions:  dict  {"width": W, "height": H, "depth": D}
        """
        if not self._capturing:
            self._last_display_call = (
                "display_cuboid", (face_images, dimensions), {},
            )

        self._start_scene(face_images.values())

        W = float(dimensions["width"])
        H = float(dimensions["height"])
        D = float(dimensions["depth"])
        self._dims = (W, H, D)

        scaled = dict(face_images)

        # Correct for camera viewing convention (camera right-vector has
        # negative x, so front-facing faces appear horizontally mirrored).
        scaled["front"] = np.fliplr(scaled["front"])
        scaled["bottom"] = np.fliplr(scaled["bottom"])
        scaled["left"], scaled["right"] = scaled["right"], scaled["left"]

        # When time is inverted: front↔back swap + flip time on sides.
        # front/back are XY spatial faces: the new front needs camera
        # correction (np.fliplr), the old front's flip is undone.
        # left/right: cols = time → np.fliplr.
        # top/bottom: rows = time → np.flipud.
        if self._time_inverted:
            scaled["front"], scaled["back"] = (
                np.fliplr(scaled["back"]),
                np.fliplr(scaled["front"]),
            )
            scaled["left"] = np.fliplr(scaled["left"])
            scaled["right"] = np.fliplr(scaled["right"])
            scaled["top"] = np.flipud(scaled["top"])
            scaled["bottom"] = np.flipud(scaled["bottom"])

        # Define each face with explicit vertices and UV coordinates.
        # UVs assume standard convention: u=0,v=0 → bottom-left of image.
        # After side texture transpose: left/right are (mask_h, num_frames, 3)
        # cols=time, rows=height.
        face_defs = {
            "front": {
                "verts": [(0,0,0), (W,0,0), (W,H,0), (0,H,0)],
                "uvs": [(0,0), (1,0), (1,1), (0,1)],
            },
            "back": {
                "verts": [(W,0,D), (0,0,D), (0,H,D), (W,H,D)],
                "uvs": [(0,0), (1,0), (1,1), (0,1)],
            },
            "top": {
                "verts": [(0,H,0), (W,H,0), (W,H,D), (0,H,D)],
                "uvs": [(1,1), (0,1), (0,0), (1,0)],
            },
            "bottom": {
                "verts": [(0,0,D), (W,0,D), (W,0,0), (0,0,0)],
                "uvs": [(0,0), (1,0), (1,1), (0,1)],
            },
            "left": {
                "verts": [(0,0,D), (0,0,0), (0,H,0), (0,H,D)],
                "uvs": [(1,0), (0,0), (0,1), (1,1)],
            },
            "right": {
                "verts": [(W,0,0), (W,0,D), (W,H,D), (W,H,0)],
                "uvs": [(0,0), (1,0), (1,1), (0,1)],
            },
        }

        for name, fdef in face_defs.items():
            self._add_textured_quad(fdef["verts"], fdef["uvs"], scaled[name],
                                    name=name.capitalize())

        self._finish_scene()

    def display_cuboid_fill(self, slices_dir, dimensions):
        """Show the frames of a filled cuboid as a stack of planes.

        Args:
            slices_dir: folder of numbered frame images
            dimensions: dict {"width", "height", "depth"} (depth = total frames)

        The planes appear as they are read.  Showing the same frames again
        reuses the ones already loaded.
        """
        self._last_display_call = (
            "display_cuboid_fill", (slices_dir, dimensions), {})
        paths = list_frames(slices_dir, expected=int(dimensions["depth"]))
        if self._fill.load(paths, dimensions["width"], dimensions["height"]):
            self._start_scene(kind="fill")
        self._fill_paths = paths
        self._fill_dimensions = dimensions
        self._fill_sliders.set_total(len(paths))
        self._export_btn.setEnabled(bool(paths))
        self._dims = None  # the camera is placed anew below
        self._show_fill_layout(render=False)
        self._finish_scene()
        self._loaded_timer.start()  # checks the order once the view is painted

    def fill_view(self):
        """What the Fill view shows now: ``(frame paths, layout, opacities)``.

        :meth:`visible_parts` says which parts of the frames are visible.
        """
        return self._fill_paths, self._fill_layout, self._plane_opacities()

    def visible_parts(self):
        """Which parts of the frames are visible: a ``processing.visible_parts.Show``."""
        return self._fill.show

    def set_visible_parts(self, show):
        """Choose them, without drawing."""
        self._visible_controls.set_value(show)
        self._fill.set_show(show)

    def _on_visible_changed(self, show):
        self._fill.set_show(show)
        self.scan.shown.emit()
        if self._scene_kind == "fill" and not self._slider_timer.isActive():
            self._slider_timer.start()

    def set_fill_settings(self, count, spacing, keep_length):
        """Set the sliders for the next ``display_cuboid_fill``."""
        self._fill_sliders.set_values(count, spacing, keep_length)

    def time_shape(self):
        """The line along which the frames stand: an ``export.time_shape.TimeShape``."""
        return self._time_shape

    def set_time_shape(self, shape):
        """Choose it, without drawing.  The volume stays as large on screen as it was."""
        self._shape_controls.set_value(shape)
        if shape == self._time_shape:
            return
        old, pose = self._dims, self.camera.goal()
        self._time_shape = shape
        if self._scene_kind == "fill" and old is not None:
            self._show_fill_layout(render=False)
            self.camera.jump(camera_math.fitted(pose, old, self._dims), draw=False)
            self.moves_panel.shape_changed()

    def bend(self):
        """How much time is bent, in the unit of its shape; None without planes."""
        return self._time_shape.amount if self._scene_kind == "fill" else None

    def set_bend(self, amount):
        """The same for a move, which places the camera itself.  A straight line stays one."""
        amount = min(max(amount, 0.0), KINDS[self._time_shape.kind].most)
        if self.bend() not in (None, amount):
            self._time_shape = replace(self._time_shape, amount=amount)
            self._shape_controls.set_value(self._time_shape)
            self._show_fill_layout(render=False)

    def dims_with(self, spacing=None, bend=None):
        """How large the volume would be with another spacing or bend."""
        if self._scene_kind != "fill":
            return self._dims
        shape = self._time_shape
        return self._layout(spacing, shape if bend is None else replace(shape, amount=bend)).box

    def time_line(self, parts):
        """Where frames at these parts of the time, from 0 to 1, stand: a ``Placed``."""
        return self._fill_layout.placed(np.multiply(parts, self._fill_layout.depth))

    def _on_shape_changed(self, shape):
        self.set_time_shape(shape)
        if self._scene_kind == "fill" and not self._slider_timer.isActive():
            self._slider_timer.start()

    def fill_is_loading(self):
        return self._fill.is_loading()

    def _on_fill_sliders(self, count, spacing, keep_length):
        self.fill_settings_changed.emit(count, spacing, keep_length)
        if self._scene_kind == "fill" and not self._slider_timer.isActive():
            self._slider_timer.start()

    def _show_fill_layout(self, render=True):
        """Place the planes as the sliders and "Invert time" say."""
        if self._scene_kind != "fill":
            return
        layout = self._layout()
        old = self._dims
        self._fill_layout = layout
        self._dims = layout.box
        self._fill.set_limits(self._current_max_tex, self.texture_limit())
        self._fill.set_layout(layout)
        self.scan.set_fill(layout)
        self._place_sound()
        if old is not None and old != self._dims:
            # The same view of a volume whose centre has moved.
            self.camera.set_dims(self._dims)
            self.camera.shift(tuple((now - before) / 2 for now, before in zip(self._dims, old)))
        self._update_loading_row()
        if render:
            self.plotter.reset_camera_clipping_range()
            self._update_quality_note()
            self._apply_opacity()

    def _layout(self, spacing=None, shape=None):
        count, now, keep_length = self._fill_sliders.values()
        return layout_from_settings(
            self._fill_dimensions, len(self._fill_paths), count, spacing or now, keep_length,
            picture_flipped=self._time_inverted, shape=shape or self._time_shape)

    def _on_plane_added(self, actor):
        if self._wireframe_on:
            actor.GetProperty().SetRepresentationToWireframe()
        self.clipping.apply([actor], self._dims)

    def _on_planes_loaded(self):
        if not self._loaded_timer.isActive():
            self._loaded_timer.start()

    def _draw_loaded_planes(self):
        if self._scene_kind != "fill":
            return
        self._update_loading_row()
        self._update_quality_note()
        self._update_fill_plane_order(render=False)
        # Without this, planes that came after the camera was set are cut off.
        self.plotter.reset_camera_clipping_range()
        self.plotter.render()

    def _update_loading_row(self):
        loaded, wanted = self._fill.progress()
        visible = loaded < wanted
        comparing = self._fill.show.choice.reach
        self._loading_label.setText(
            f"{tr('Comparing') if comparing else tr('Loading')} {loaded}/{wanted}")
        stopped = visible and not self._fill.is_loading()
        if stopped:
            self._loading_label.setText(tr("Stopped at {loaded}/{wanted}", loaded=loaded,
                                           wanted=wanted))
        self._loading_btn.setText(tr("Continue") if stopped else tr("Stop"))
        if visible == self._loading_row.isHidden():
            self._loading_row.setVisible(visible)

    def _on_loading_clicked(self):
        if self._fill.is_loading():
            self._fill.stop_loading()
        else:
            self._fill.resume_loading()
        self._update_loading_row()

    # ------------------------------------------------------------------
    # Camera
    # ------------------------------------------------------------------

    def _camera_pose(self):
        camera = self.plotter.camera
        return camera_math.CameraPose(
            camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp(),
            camera.GetViewAngle(), bool(camera.GetParallelProjection()))

    def _place_camera(self, pose):
        """Set the real camera.  Only :attr:`camera` calls this."""
        camera = self.plotter.camera
        camera.SetPosition(pose.position)
        camera.SetFocalPoint(pose.focal)
        camera.SetViewUp(pose.up)
        camera.SetViewAngle(pose.view_angle)
        camera.SetParallelProjection(pose.parallel)
        camera.SetParallelScale(pose.parallel_scale)
        self.plotter.renderer.camera_set = True
        self.plotter.reset_camera_clipping_range()
        if self.scan.has_crossed():
            self._apply_opacity(render=False)
        self._update_fill_plane_order(render=False)
        self._views_panel.show_parallel(pose.parallel)

    def _draw(self):
        self.plotter.render()

    def _place_home(self):
        """Put a new scene in the three-quarter view, without drawing."""
        if self._dims is None:
            return
        self.camera.set_dims(self._dims)
        self.camera.jump(camera_math.home(self._dims), draw=False)
        self._position_overlay()

    def aspect(self):
        view = self.plotter.interactor
        return view.width() / max(1, view.height())

    def pictures(self):
        """The planes of a filled volume, for ``camera_math.view``; None for a hollow one."""
        if self._scene_kind != "fill":
            return None
        layout, shape = self._fill_layout, self._time_shape
        turning = self._is_bent() and shape.kind != TWIST
        length = time_length(shape, layout.width, layout.height, layout.depth)
        gaps = np.diff(layout.z)
        return camera_math.Pictures(
            float(gaps.max()) * length / layout.depth if len(gaps) else 0.0,
            layout.width, layout.height,
            ("upwards" if shape.upwards else "sideways") if turning else "")

    def show_view(self, name):
        """Go to a view of ``VIEW_BUTTONS``."""
        if self._dims is not None:
            self.camera.view(name, self.aspect(), self.pictures(), self.sound.wall.corners())

    def _straighten(self):
        if self._dims is not None:
            self.camera.straighten()

    def _looking_along(self):
        """The direction from the viewer into the volume."""
        return -self.camera.pose().axes()[2]

    def _centre_on_pixel(self, x, y):
        """Look at what is under this pixel of the 3D widget."""
        view = self.plotter.interactor
        width, height = self.plotter.render_window.GetSize()
        picker = vtkCellPicker()
        picker.SetTolerance(0.0005)
        if picker.Pick(x * width / max(1, view.width()),
                       height - y * height / max(1, view.height()),
                       0, self.plotter.renderer):
            self.camera.centre_on(picker.GetPickPosition())

    def _add_shortcuts(self):
        """Keys that work in the whole window while this view is on screen."""
        actions = {key: lambda n=name: self.show_view(n)
                   for name, (_, key) in VIEW_BUTTONS.items()}
        actions["P"] = lambda: self.camera.set_parallel(
            not self.camera.goal().parallel)
        for key in "+", "=":
            actions[key] = lambda: self.camera.zoom_by(_ZOOM_STEP)
        actions["-"] = lambda: self.camera.zoom_by(1 / _ZOOM_STEP)
        for key, action in actions.items():
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda act=action: self._on_key(act))

    @staticmethod
    def _on_key(action):
        if not isinstance(QApplication.focusWidget(), TYPING_WIDGETS):
            action()

    def _show_views_panel(self, visible):
        self._views_panel.setVisible(visible)
        self._toolbar.show_views(visible)
        self._position_panels()

    def set_spinning(self, spinning):
        """Start or stop spinning, with its panel."""
        spinning = spinning and self._dims is not None
        self._spin_panel.setVisible(spinning)
        self._toolbar.show_spin(spinning)
        self.camera.set_spinning(spinning)
        self._position_panels()

    def set_clipping(self, on):
        """Cut the volume open or close it again, with its panel."""
        before = self._clip_panel.isHidden()
        self.clipping.on = on = on and self._dims is not None
        if on:
            self._clip_panel.refresh()
        self._clip_panel.setVisible(on)
        self._toolbar.show_clip(on)
        self._position_panels()
        if before == on:
            self._draw_clipped()

    def set_scanning(self, on):
        """Let one frame travel through the volume, or stop, with its panel."""
        on = on and self.scan.is_available() and self._dims is not None
        if on != self.scan.on:
            self.scan.start() if on else self.scan.stop()
            if self._scene_kind is not None or self._mesh_actors:
                self._draw_scan()
        self.scan_panel.setVisible(on)
        self.frame_strip.setVisible(self._scene_kind == "orthogonal" and not on)
        self._toolbar.show_scan(on)

    # --- sound ---

    def set_sounding(self, on):
        """Show the film's sound beside the volume, or stop, with its panel."""
        on = on and self.sound.is_available() and self._dims is not None
        if on != self.sound.on:
            self.sound.start() if on else self.sound.stop()
            if self._dims is not None:
                self._draw_sound()
        if on:
            self._sound_panel.refresh(self.is_fill())
        self._sound_panel.setVisible(on)
        self._toolbar.show_sound(on)
        self._position_panels()

    def set_sound_look(self, **changes):
        """Values of a ``SoundLook``, without drawing."""
        self.sound.set_look(**changes)
        self._sound_panel.refresh(self.is_fill())
        self._place_sound()

    def _on_sound_changed(self, changes):
        self.sound.set_look(**changes)
        if set(changes) == {"fade"}:
            self._apply_opacity()
        else:
            self._draw_sound()

    def _place_sound(self):
        self.sound.draw()
        self.scan.show_beside(self.sound)

    def _draw_sound(self):
        self._place_sound()
        self._draw_scan()

    def _draw_scan(self):
        """The travelling frame is somewhere else or looks different."""
        self.plotter.reset_camera_clipping_range()
        # A moving camera draws by itself; twice would halve the speed.
        self._apply_opacity(render=not self.camera.is_moving())

    def _apply_clipping(self):
        self.clipping.apply(
            self._mesh_actors + self._fill.actors(hidden=True)
            + list(self._frames.actors().values()) + self.scan.extra_actors(),
            self._dims, self.scan.halved(), along_time=self.sound.wall.actors())

    def _draw_clipped(self):
        self._apply_clipping()
        self.plotter.reset_camera_clipping_range()
        self._draw()

    def _invert_time(self):
        """Flip the volume horizontally (mirror X) to invert time direction."""
        self._time_inverted = not self._time_inverted
        self._redraw()

    # ------------------------------------------------------------------
    # Moves and videos.  The set_ methods here are for SceneDirector: they
    # don't draw, and don't tell anybody that the user changed something.
    # ------------------------------------------------------------------

    def dims(self):
        """Size of the volume on screen, or None."""
        return self._dims

    def spacing(self):
        """How far apart the planes are; None without planes."""
        return self._fill_sliders.values()[1] if self._scene_kind == "fill" else None

    def set_spacing(self, spacing):
        count, now, keep_length = self._fill_sliders.values()
        if spacing != now:
            self._fill_sliders.set_values(count, spacing, keep_length)
            self._show_fill_layout(render=False)

    def least(self):
        """The strength that parts need to be visible; None if everything is."""
        show = self._fill.show
        return show.least if self._scene_kind == "fill" and show.on else None

    def set_least(self, least):
        if self.least() not in (None, least):
            self.set_visible_parts(self._fill.show.at(least))

    def opacity(self):
        if self._exact_opacity is not None:
            return self._exact_opacity
        return self._opacity_slider.value() / 100.0

    def set_opacity(self, opacity):
        percent = round(100 * opacity)
        self._opacity_slider.blockSignals(True)
        self._opacity_slider.setValue(percent)
        self._opacity_slider.blockSignals(False)
        self._opacity_label.setText(f"{percent} %")
        self._exact_opacity = opacity

    def surfaces(self):
        """``(name, actor)`` of what shows a picture, apart from the planes of a Fill volume."""
        return self._surfaces + [(tr("Frame {frame}", frame=frame), actor)
                                 for frame, actor in self._frames.actors().items()]

    def shown_opacities(self):
        """How solid each plane of a Fill volume is now, with a scan if there is one."""
        return self.scan.opacities(self._plane_opacities())

    def picture_side(self):
        """The longest side of a picture that the chosen quality allows; 0 for any."""
        return self._current_max_tex

    def update_planes(self):
        """Opacity, order and cuts for the present camera and scan."""
        self.plotter.reset_camera_clipping_range()
        self._apply_opacity(render=False)

    def is_peeling(self):
        """Whether see-through surfaces are being sorted, which rules out SSAA."""
        return self._depth_peeling_active

    def is_transparent(self):
        """Whether the user chose a transparent background."""
        return self._bg_transparent

    def set_recording(self, on):
        """Record what happens in the view, or stop and save."""
        if on and self._dims is not None:
            self.recorder.start(
                capture_path(self.captures_dir(), self._capture_name, "view", "mp4"))
        else:
            self.recorder.stop()
        self._on_recording()

    def _on_recording(self):
        running = self.recorder.running
        self._toolbar.show_record(running)
        self._toolbar.set_record_enabled(not self.recorder.is_saving())
        self._record_panel.setVisible(
            running or self.recorder.is_saving() or bool(self.recorder.error)
            or self.recorder.path is not None)
        self.moves_panel.set_recording(running)
        self._position_panels()

    def _close_record_panel(self):
        self.recorder.stop()
        self._record_panel.setVisible(False)
        self._position_panels()

    def set_moves(self, on):
        """Show or hide the strip with camera moves."""
        on = on and self._dims is not None
        if not on:
            self.moves_panel.leave()
        self.moves_panel.setVisible(on)
        self._toolbar.show_moves(on)

    # ------------------------------------------------------------------
    # Navigation extras
    # ------------------------------------------------------------------

    def _toggle_wireframe(self):
        """Toggle between solid and wireframe rendering for all meshes."""
        self.set_wireframe(not self._wireframe_on)
        self.plotter.render()

    def _apply_wireframe(self):
        """Draw all current meshes as wireframe or as surfaces."""
        for actor in self._mesh_actors + self._fill.actors(hidden=True):
            prop = actor.GetProperty()
            if self._wireframe_on:
                prop.SetRepresentationToWireframe()
            else:
                prop.SetRepresentationToSurface()
        self._frames.set_wireframe(self._wireframe_on)

    def _on_opacity_changed(self, value):
        """Apply opacity from slider to all tracked mesh actors."""
        self._opacity_label.setText(f"{value} %")
        self._exact_opacity = None
        self._apply_opacity()

    def _on_frames_opacity_changed(self, value):
        self._frames_label.setText(f"{value} %")
        if self._scene_kind == "orthogonal":
            self._apply_opacity()

    def _on_blend_changed(self, text):
        """Re-apply opacity with the new blend mode."""
        self._apply_opacity()

    @staticmethod
    def _parse_blend(text):
        """Split a blend label into ``(style, direction)``.

        ``style`` ∈ {"Standard", "Ghost", "Depth fade", "X-ray"};
        ``direction`` ∈ {"front", "far", None} (None only for "Standard").
        """
        if text == "Standard":
            return "Standard", None
        direction = "front" if text.endswith("(front)") else "far"
        for style in ("Ghost", "Depth fade", "X-ray"):
            if text.startswith(style):
                return style, direction
        return "Standard", None

    def _set_render_mode(self, translucent_standard):
        """Switch the renderer between SSAA and depth-peeling + FXAA.

        In this VTK build SSAA is a *custom render pass* that bypasses the
        renderer's depth peeling, so the two are mutually exclusive.  The
        "Standard" blend needs depth peeling for correct order-independent
        transparency from any angle, but only when the scene is actually
        translucent — an opaque scene is depth-tested correctly and keeps the
        crisper SSAA pass.  The order-dependent blends never use depth peeling
        (they rely on actor add-order on purpose).  We only flip the path when
        it actually changes, to avoid rebuilding render passes every frame.
        """
        want_peeling = bool(translucent_standard)
        if want_peeling == self._depth_peeling_active:
            return
        try:
            ren = self.plotter.renderer
            if want_peeling:
                # Dropping the SSAA pass also clears FXAA, so re-enable FXAA as
                # a light-weight edge smoother once depth peeling is on.
                try:
                    self.plotter.disable_anti_aliasing()
                except Exception:
                    pass
                ren.SetUseDepthPeeling(True)
                ren.SetMaximumNumberOfPeels(self._max_peels)
                ren.SetOcclusionRatio(0.0)
                ren.SetUseFXAA(True)
            else:
                # Back to the crisp SSAA pass for opaque / order-dependent views.
                ren.SetUseDepthPeeling(False)
                try:
                    self.plotter.enable_anti_aliasing("ssaa")
                except Exception:
                    pass
                ren.SetUseFXAA(True)
            ren.Modified()
            self._depth_peeling_active = want_peeling
        except Exception:
            pass

    def _set_fine_colors(self, fine):
        """Mix colours in 16 bits instead of 8, for very many very faint planes.

        A plane of 1% changes a colour by about one step of 256, and by none if
        it is fainter: a hundred of them would be lost or tint the picture.
        """
        ssaa = self.plotter.renderer._render_passes._ssaa_pass
        wanted = vtkTextureObject.Float16 if fine else vtkTextureObject.Fixed8
        if ssaa is not None and ssaa.GetColorFormat() != wanted:
            ssaa.SetColorFormat(wanted)

    def _blend_style(self):
        """The active blend; only the fill view offers a choice."""
        if self._scene_kind != "fill":
            return "Standard", None
        return self._parse_blend(self._blend_combo.currentText())

    def _plane_opacities(self):
        """Opacity of each mesh, from the slider and the blend style."""
        base_opacity = self.opacity()
        style, direction = self._blend_style()
        n = (len(self._fill_layout.frame_indices) if self._scene_kind == "fill"
             else len(self._mesh_actors))
        opacities = []
        for idx in range(n):
            if style == "Depth fade" and n > 1:
                # Gradient fade across the stack.  t = 0 at the near (front,
                # z=0) plane, 1 at the far plane.  "(front)" keeps the near
                # side opaque and fades the far side; "(far)" is the reverse.
                t = idx / (n - 1)
                if direction == "far":
                    t = 1.0 - t
                opacity = base_opacity * (1.0 - 0.85 * t)
            elif style == "X-ray":
                # Faint layers; front/far only changes the render order
                # (handled in _update_fill_plane_order).
                opacity = base_opacity * 0.4
            else:
                # Standard and Ghost use uniform per-plane opacity.
                opacity = base_opacity
            opacities.append(max(0.02, opacity))
        if self.sound.fades():
            opacities = [float(opacity) for opacity in opacities * self.sound.strengths()]
        return opacities

    def _apply_opacity(self, render=True):
        """Apply current slider opacity to all mesh actors, respecting blend mode."""
        opacities = self.scan.opacities(self._plane_opacities())
        if self._scene_kind == "fill":
            self._fill.set_opacities(opacities)
        for actor, opacity in zip(self._mesh_actors, opacities):
            actor.GetProperty().SetOpacity(opacity)
        self._frames.set_opacity(self._frames_slider.value() / 100.0)
        self._apply_clipping()  # late planes and changed sizes come through here
        if self._frames.actors():
            opacities = opacities + [self._frames_slider.value() / 100.0]
        min_opacity = min(opacities, default=1.0)
        style, _ = self._blend_style()
        sorted_planes = (self.scan.sorts_planes() or self._shows_parts() or self._is_bent()
                         or self.sound.fades())

        # Choose the render path.  "Standard" must show correct, order-
        # independent transparency from any angle, which needs depth peeling —
        # but only when the scene is actually translucent.  This is what makes
        # the *other* 3D modes (cylinder, slice/orthogonal, slit-scan, slit-
        # tear) — which always use "Standard" — composite correctly once the
        # opacity slider is lowered, while opaque scenes keep crisp SSAA.
        # Peeling shows only a few layers, so a scan sorts the planes instead,
        # and so do a view of only some parts, a bent line of time and quiet
        # moments that fade.
        translucent_standard = (style == "Standard" and min_opacity < 0.999
                                and not sorted_planes)
        self._set_render_mode(translucent_standard)
        self._set_fine_colors(sorted_planes)
        self.scan.marks.set_supersampling(1 if self._depth_peeling_active else SSAA)

        # Keep the cuboid-fill planes correctly ordered for the current blend
        # and camera before presenting the frame.
        self._update_fill_plane_order(render=False)
        if render:
            self.plotter.render()

    def _shows_parts(self):
        """Only some parts of the frames are visible."""
        return self._scene_kind == "fill" and self._fill.show.on

    def _is_bent(self):
        """The frames don't stand one behind the other."""
        return self._scene_kind == "fill" and not self._time_shape.is_straight

    def _update_fill_plane_order(self, render=True):
        """Sort the cuboid-fill frame planes back-to-front for the camera.

        The stacked frame planes are translucent and VTK renders translucent
        actors in their add-order rather than depth-sorted, which made the old
        "Standard" blend composite correctly only when viewed from the back.
        Because the planes are parallel and non-intersecting, sorting them
        back-to-front relative to the camera yields exact, order-independent
        compositing — every layer is visible from any angle, and the opacity
        slider still works correctly.  "Ghost" (and the other blends) keep the
        original add-order so their order-dependent look is preserved.

        Only the cuboid-fill planes are ever touched; all other preview modes
        have no fill planes.
        """
        if self._scene_kind != "fill":
            self._arrange_sound()
            return

        blend_now = self._blend_combo.currentText()
        if self.scan.sorts_planes() or blend_now == "Standard" and (
                self._shows_parts() or self._is_bent() or self.sound.fades()):
            desired = self.scan.order()
        elif blend_now == "Standard":
            # Depth peeling (see _set_render_mode) already composites Standard
            # correctly regardless of actor order.  This camera-aware back-to-
            # front sort is a harmless fallback for the rare case where depth
            # peeling is unavailable.
            try:
                cam = self.plotter.camera
                cam_pos = cam.GetPosition()
                cam_fp = cam.GetFocalPoint()
                # Guard against the uninitialised VTK camera (0, 0, 1) → (0, 0, 0)
                # that is present before the widget receives its first paint event.
                if (abs(cam_pos[0]) < 1e-6 and abs(cam_pos[1]) < 1e-6
                        and abs(cam_pos[2] - 1.0) < 1e-6
                        and abs(cam_fp[0]) < 1e-6 and abs(cam_fp[1]) < 1e-6
                        and abs(cam_fp[2]) < 1e-6):
                    cam_pos = (0.0, 0.0, -1.0)  # not painted yet: the default view
                view_z = cam_fp[2] - cam_pos[2]
            except Exception:
                return
            # Looking toward +Z → the far plane has the largest Z → draw the
            # largest-Z planes first (descending).  Otherwise keep ascending.
            desired = "desc" if view_z > 0 else "asc"
        elif blend_now.endswith("(front)"):
            # "(front)" variants draw the near (front, z=0) planes last so the
            # front side of the volume reads see-through.
            desired = "desc"
        else:
            # "(far)" variants draw the far planes last so the far side reads
            # see-through (the original creation/add-order look).
            desired = "asc"


        changed = self._fill.set_order(desired)
        self._arrange_sound()
        if changed and render:
            self.plotter.render()

    def _arrange_sound(self):
        if self._dims is not None and self.sound.wall.shown:
            self.sound.wall.arrange(self.camera.pose(), np.divide(self._dims, 2))

    def display_cylinder(self, face_images, dimensions):
        """Render a textured cylinder from surface + cap images.

        face_images: dict with "surface", "cap_front", "cap_back"
        dimensions:  dict with "radius", "depth" (num_frames), "circumference"
        """
        if not self._capturing:
            self._last_display_call = (
                "display_cylinder", (face_images, dimensions), {},
            )

        self._start_scene(face_images.values())

        radius = float(dimensions["radius"])
        depth = float(dimensions["depth"])
        circumference = int(dimensions["circumference"])
        self._dims = (radius * 2, radius * 2, depth)

        surface_img = self._fit(
            face_images["surface"], max_width=self.texture_limit())
        cap_front_img = self._fit_single(face_images["cap_front"])
        cap_back_img = self._fit_single(face_images["cap_back"])

        # Correct for camera viewing convention: the camera right-vector
        # has negative x, so flat faces appear horizontally mirrored.
        # Only flip the caps (flat discs); the tube wraps around the
        # circumference so flipping it reverses the texture direction.
        cap_front_img = np.fliplr(cap_front_img)
        cap_back_img = np.fliplr(cap_back_img)

        # When time is inverted, reverse the time axis of the tube
        # (rows = frames) and swap the caps.
        if self._time_inverted:
            surface_img = np.flipud(surface_img)
            cap_front_img, cap_back_img = cap_back_img, cap_front_img

        # Cap preview segments to a reasonable count for rendering
        n_seg = min(circumference, 128)
        thetas = np.linspace(0, 2 * np.pi, n_seg + 1)  # duplicate first vertex for UV seam

        # The tube texture starts half-way round.  u runs from 0.5 to 1.5: the
        # texture repeats, which avoids a backwards jump at the seam.
        # v = 1 (top of the picture, first frame) is the front ring, z = 0.
        def tube(u, v):
            theta = (u - 0.5) * 2 * np.pi
            return np.column_stack([
                radius + radius * np.cos(theta),
                radius + radius * np.sin(theta),
                (1.0 - v) * depth,
            ])

        self._add_textured_surface(
            tube, surface_img, us=np.linspace(0.5, 1.5, n_seg + 1), name=tr("Tube"))

        # Front cap (z=0) — circular disc
        self._add_cap_mesh(cap_front_img, radius, 0.0, n_seg, thetas, tr("Front"))
        # Back cap (z=depth) — circular disc
        self._add_cap_mesh(cap_back_img, radius, depth, n_seg, thetas, tr("Back"))

        self._finish_scene()

    def _add_cap_mesh(self, cap_img, radius, z, n_seg, thetas, name):
        """Add a circular cap mesh at the given z position."""
        # Fan triangles from center to perimeter
        center = [radius, radius, z]
        verts = [center]
        uvs = [[0.5, 0.5]]  # center UV

        for i in range(n_seg + 1):
            x = radius + radius * np.cos(thetas[i])
            y = radius + radius * np.sin(thetas[i])
            verts.append([x, y, z])
            # UV: map circle to texture coordinates
            u = 0.5 + 0.5 * np.cos(thetas[i])
            v = 0.5 + 0.5 * np.sin(thetas[i])
            uvs.append([u, v])

        verts = np.array(verts, dtype=np.float32)
        uvs = np.array(uvs, dtype=np.float32)

        faces = []
        for i in range(n_seg):
            # Triangle: center(0), perimeter[i+1], perimeter[i+2]
            if z == 0:
                faces.extend([3, 0, i + 2, i + 1])  # front-facing winding
            else:
                faces.extend([3, 0, i + 1, i + 2])  # back-facing winding
        faces = np.array(faces, dtype=np.int32)

        mesh = pv.PolyData(verts, faces)
        mesh.active_texture_coordinates = uvs
        texture = pv.numpy_to_texture(cap_img)
        actor = self.plotter.add_mesh(mesh, texture=texture, smooth_shading=True)
        self._add_surface(name, actor)

    def display_slittear(self, full_image, rasterized_lines, pixel_counts,
                         depth, frame_width, frame_height):
        """Render slit-tear curtain meshes in 3D space.

        Each drawn line becomes a vertical "curtain" surface that traces
        the line path in XY and extends along Z (time axis).

        Args:
            full_image:       (H, W, 3) uint8 — the composited 2D output
            rasterized_lines: list of list of (x, y) — rasterized pixel coords
            pixel_counts:     list of int — pixel count per line
            depth:            int — number of processed frames (Z extent)
            frame_width:      int — video frame width (X extent)
            frame_height:     int — video frame height (Y extent)
        """
        if not self._capturing:
            self._last_display_call = (
                "display_slittear",
                (full_image, rasterized_lines, pixel_counts,
                 depth, frame_width, frame_height),
                {},
            )

        self._start_scene([full_image])

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        # Draw a wireframe cuboid to show the video volume
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # Build a curtain mesh for each drawn line
        row_offset = 0  # row offset into full_image for this line
        for line_idx, pixels in enumerate(rasterized_lines):
            n = len(pixels)
            if n < 2:
                row_offset += pixel_counts[line_idx] + (1 if line_idx > 0 else 0)
                continue

            # Extract this line's portion of the full texture image
            sep = 1 if line_idx > 0 else 0
            start_row = row_offset + sep
            end_row = start_row + pixel_counts[line_idx]
            line_texture = full_image[start_row:end_row, :, :]
            row_offset = end_row

            # Subsample long lines for performance (max ~500 mesh segments)
            step = max(1, n // 500)
            sampled_indices = list(range(0, n, step))
            if sampled_indices[-1] != n - 1:
                sampled_indices.append(n - 1)

            # Build vertices: two rows (Z=0 and Z=D)
            # When time is inverted, swap Z so the first drawn segment
            # appears at the far end of the curtain.
            if self._time_inverted:
                z_near, z_far = D, 0.0
            else:
                z_near, z_far = 0.0, D

            # u runs along time, v along the line (v = 1 is where it starts).
            # Y is flipped: frame y=0 is the top, 3D y=H is the top.
            line = np.array(pixels, dtype=float)[sampled_indices]

            def curtain(u, v):
                along = (1.0 - v) * (n - 1)
                return np.column_stack([
                    np.interp(along, sampled_indices, line[:, 0]),
                    H - np.interp(along, sampled_indices, line[:, 1]),
                    z_near + u * (z_far - z_near),
                ])

            self._add_textured_surface(
                curtain, self._fit(line_texture),
                vs=1.0 - np.array(sampled_indices) / (n - 1),
                name=tr("Line {value}", value=line_idx + 1))

        self._finish_scene()

    def display_orthogonal(self, v_image, h_image, slit_pos, ortho_pos,
                           frame_width, frame_height, depth,
                           time_map=None):
        """Render two perpendicular textured planes forming a cross.

        Whole frames are added with :meth:`set_display_frames`.

        Args:
            v_image:      (H, W, 3) vertical slice image (H=frame_height, W=depth*slit_width)
            h_image:      (H, W, 3) horizontal slice image (H=depth*slit_width, W=frame_width)
            slit_pos:     X position of vertical slit in the video frame
            ortho_pos:    Y position of horizontal slit in the video frame
            frame_width:  video frame width
            frame_height: video frame height
            depth:        number of processed frames (Z extent)
            time_map:     TimeMap of the volume; without one, layer i is frame i
        """
        if not self._capturing:
            self._last_display_call = (
                "display_orthogonal",
                (v_image, h_image, slit_pos, ortho_pos,
                 frame_width, frame_height, depth),
                {"time_map": time_map},
            )

        self._start_scene([v_image, h_image], kind="orthogonal")

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        # — Vertical plane (YZ plane), at the column that it was cut from.
        # Everything here is mirrored on X, see below. —
        vx = W - float(slit_pos)
        # UV: u runs along Z (time), v runs along Y (height)
        self._add_textured_quad(
            [(vx, 0, 0), (vx, 0, D), (vx, H, D), (vx, H, 0)],
            [(0, 0), (1, 0), (1, 1), (0, 1)], v_image, name=tr("Vertical slice"))

        # — Horizontal plane (XZ plane at Y = ortho_pos) —
        # Y is flipped: frame y=0 is top, 3D y=H is top
        hy = H - float(ortho_pos)
        # The horizontal plane is an XZ-plane face.  The default camera set in
        # camera_math.home() has a negative-X right-vector, so XZ faces appear
        # horizontally mirrored on screen.  Mirror the texture on X to undo
        # this — the same correction already applied to the display frames
        # (see FramePlanes) and to "Horizontal" masks in display_slitscan_planar.
        # The vertical plane is a YZ face (no X extent) and needs no flip.
        # UV: u runs along X, v runs along Z (time)
        self._add_textured_quad(
            [(0, hy, 0), (W, hy, 0), (W, hy, D), (0, hy, D)],
            [(0, 1), (1, 1), (1, 0), (0, 0)], np.fliplr(h_image), name=tr("Horizontal slice"))

        self._frames.start(W, H, D, time_map or TimeMap(layers=int(depth)))

        # Use the standard 3/4 view (front-facing) so the first frame faces the camera
        self._finish_scene()

        if self._frame_list:
            self.set_display_frames(self._frame_list)

    def set_display_frames(self, frames):
        """Show exactly these source frames in the orthogonal volume.

        Only the frames change.  Those without a picture are shown as an
        outline and named in ``frames_needed``.
        """
        self._frame_list = sorted(set(frames))
        if self._scene_kind != "orthogonal":
            return
        needed = self._frames.set_frames(self._frame_list)
        self._draw_frames_soon()
        self.frames_needed.emit(needed)

    def display_frames(self):
        """The source frames shown in the orthogonal volume."""
        return list(self._frame_list)

    def show_frame(self, frame, picture):
        """The picture of a shown frame; None if it can't be read."""
        if self._scene_kind != "orthogonal" or frame not in self._frame_list:
            return
        if picture is not None:
            height, width = picture.shape[:2]
            picture = self._fit(picture, *picture_limit(
                width, height, _memory()))
        if self._frames.set_picture(frame, picture):
            self._draw_frames_soon()

    def _draw_frames_soon(self):
        # Not restarted while it runs, or a long drag would never be drawn
        if not self._frames_timer.isActive():
            self._frames_timer.start()

    def _draw_frames(self):
        if self._scene_kind != "orthogonal":
            return
        self._update_quality_note()
        self.plotter.reset_camera_clipping_range()
        self._apply_opacity()  # draws

    def display_slitscan_oblique(self, oblique_points, frame_width, frame_height, depth):
        """Render a void cuboid with the oblique cutting plane.

        Args:
            oblique_points: list of 4 (x, y, frame_idx) tuples — quad corners
            frame_width: int — video frame width
            frame_height: int — video frame height
            depth: int — total processed frame count
        """
        if not self._capturing:
            self._last_display_call = (
                "display_slitscan_oblique",
                (oblique_points, frame_width, frame_height, depth),
                {},
            )

        self._start_scene()

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        # Draw void cuboid wireframe
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # Draw the 4 control points as colored spheres
        colors = ["#ff0000", "#00ff00", "#0000ff", "#ffff00"]  # RGBC
        labels = ["P00 (0,0)", "P10 (1,0)", "P11 (1,1)", "P01 (0,1)"]
        point_actors = []
        for i, (pt, color, label) in enumerate(zip(oblique_points, colors, labels)):
            x, y, frame_idx = pt
            z = D * frame_idx / max(1, depth)
            sphere = pv.Sphere(radius=max(W, H) * 0.015, center=(x, H - y, z))
            actor = self.plotter.add_mesh(sphere, color=color)
            point_actors.append(actor)
            # Add label
            self.plotter.add_point_labels(
                np.array([[x, H - y + max(W, H) * 0.03, z]]),
                [label],
                font_size=10,
                text_color=color,
                point_size=0,
                shape_opacity=0,
            )

        # Build quad surface mesh from the 4 points
        if len(oblique_points) >= 4:
            pts = []
            for pt in oblique_points:
                x, y, frame_idx = pt
                z = D * frame_idx / max(1, depth) if depth > 0 else 0
                # Y flip: frame y=0 is top, 3D y=H is top
                pts.append([x, H - y, z])

            verts = np.array(pts, dtype=np.float32)
            # Two triangles for the quad
            faces = np.array([3, 0, 1, 2, 3, 0, 2, 3], dtype=np.int32)
            uvs = np.array([
                [0, 0], [1, 0], [1, 1], [0, 1],
            ], dtype=np.float32)
            quad_mesh = pv.PolyData(verts, faces)
            quad_mesh.active_texture_coordinates = uvs
            actor = self.plotter.add_mesh(
                quad_mesh, color="#cc4444", opacity=0.35,
                show_edges=True, edge_color="#ff6666",
            )
            self._mesh_actors.append(actor)

        self._mesh_actors.extend(point_actors)
        self._finish_scene()

    def display_slitscan_void(self, dimensions, mask_left, mask_right, mask_top,
                               mask_bottom, slit_positions=None):
        """Render void cuboid for vertical/horizontal slitscan.

        Args:
            dimensions: dict {"width", "height", "depth", "mask_type"}
            mask_left/right/top/bottom: insets in pixels
            slit_positions: optional list of slit positions to draw as lines
        """
        if not self._capturing:
            self._last_display_call = (
                "display_slitscan_void",
                (dimensions, mask_left, mask_right, mask_top, mask_bottom),
                {"slit_positions": slit_positions},
            )

        self._start_scene()

        W = float(dimensions["width"])
        H = float(dimensions["height"])
        D = float(dimensions.get("depth", 1))
        self._dims = (W, H, D)

        # Wireframe cuboid
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # Mask region: semi-transparent plane at Z=0 showing mask bounds
        ml = max(0, mask_left)
        mr = max(0, mask_right)
        mt = max(0, mask_top)
        mb = max(0, mask_bottom)
        mx1 = ml
        mx2 = W - mr
        my1 = mt
        my2 = H - mb

        # Front marker plane (Z=0)
        mask_verts = np.array([
            [mx1, H - my1, 0], [mx2, H - my1, 0],
            [mx2, H - my2, 0], [mx1, H - my2, 0],
        ], dtype=np.float32)
        mask_faces = np.array([4, 0, 1, 2, 3], dtype=np.int32)
        mask_uvs = np.array([
            [0, 0], [1, 0], [1, 1], [0, 1],
        ], dtype=np.float32)
        mask_mesh = pv.PolyData(mask_verts, mask_faces)
        mask_mesh.active_texture_coordinates = mask_uvs
        actor = self.plotter.add_mesh(
            mask_mesh, color="#cc3333", opacity=0.3,
            show_edges=True, edge_color="#ff4444",
        )
        self._mesh_actors.append(actor)

        # Back marker plane (Z=D)
        back_verts = np.array([
            [mx1, H - my1, D], [mx2, H - my1, D],
            [mx2, H - my2, D], [mx1, H - my2, D],
        ], dtype=np.float32)
        back_mesh = pv.PolyData(back_verts, mask_faces)
        back_mesh.active_texture_coordinates = mask_uvs
        actor = self.plotter.add_mesh(
            back_mesh, color="#cc3333", opacity=0.3,
            show_edges=True, edge_color="#ff4444",
        )
        self._mesh_actors.append(actor)

        # Draw connector lines between front and back mask corners
        for i in range(4):
            line = pv.Line(
                [mask_verts[i][0], mask_verts[i][1], 0],
                [back_verts[i][0], back_verts[i][1], D],
            )
            self.plotter.add_mesh(line, color="#884444", line_width=1)

        self._finish_scene()

    # ------------------------------------------------------------------
    # Slitscan: Interactive 3D Mask Selector (oblique mode)
    # ------------------------------------------------------------------

    def display_slitscan_mask_selector(self, oblique_points, frame_width,
                                        frame_height, depth, initial_frame=0,
                                        last_frame=None):
        """Show an interactive 3D mask selector for defining the oblique cut plane.

        Four draggable sphere widgets allow the user to position control points
        in (x, y, t) space within the video volume wireframe.

        Args:
            oblique_points: list of 4 (x, y, frame_idx) tuples
            frame_width, frame_height: video frame dimensions
            depth: number of sampled frames (visual Z extent of wireframe)
            initial_frame: absolute start frame index
            last_frame: absolute end frame index
        """
        self._start_scene()

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        if last_frame is None:
            last_frame = initial_frame + depth - 1
        frame_span = max(1, last_frame - initial_frame)

        # Store for sphere callbacks
        self._mask_sel_W = W
        self._mask_sel_H = H
        self._mask_sel_D = D
        self._mask_sel_initial = initial_frame
        self._mask_sel_last = last_frame
        self._mask_sel_frame_span = frame_span
        self._mask_sel_points = list(oblique_points)

        # Draw wireframe cuboid
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # Build and store the translucent quad for the cut plane
        self._mask_sel_quad_actor = None
        self._update_mask_selector_quad()

        # Add draggable sphere widgets for each control point
        colors_hex = ["#ff4444", "#44ff44", "#4444ff", "#ffff44"]
        colors_rgb = [(1, 0.27, 0.27), (0.27, 1, 0.27), (0.27, 0.27, 1), (1, 1, 0.27)]
        labels = [tr("P0 (top-left)"), tr("P1 (top-right)"), tr("P2 (bot-right)"),
                  tr("P3 (bot-left)")]
        sphere_radius = max(W, H, D) * 0.02

        self._sphere_widgets = []
        for i, pt in enumerate(oblique_points):
            x, y, frame_idx = pt
            z = D * (frame_idx - initial_frame) / frame_span if frame_span > 0 else 0
            center = (
                float(np.clip(x, 0, W)),
                float(H - np.clip(y, 0, H)),
                float(np.clip(z, 0, D)),
            )

            def make_callback(idx):
                def callback(new_center):
                    self._on_mask_sphere_moved(idx, new_center)
                return callback

            widget = self.plotter.add_sphere_widget(
                make_callback(i),
                center=center,
                radius=sphere_radius,
                color=colors_rgb[i],
                test_callback=False,
            )
            self._sphere_widgets.append(widget)

            # Static label near each sphere
            self.plotter.add_point_labels(
                np.array([[center[0], center[1] + sphere_radius * 2, center[2]]]),
                [labels[i]],
                font_size=9,
                text_color=colors_hex[i],
                point_size=0,
                shape_opacity=0,
            )

        self._place_home()
        self.navigation.enabled = False  # the spheres need VTK's own handling
        self._toolbar.set_clip_enabled(False)
        self._toolbar.set_scan_enabled(False)
        self._toolbar.set_moves_enabled(False)
        self._toolbar.set_looks_enabled(False)
        self.set_moves(False)
        self.plotter.render()

    def _on_mask_sphere_moved(self, point_idx, new_center):
        """Handle a sphere widget being dragged in the 3D mask selector."""
        W = self._mask_sel_W
        H = self._mask_sel_H
        D = self._mask_sel_D
        initial = self._mask_sel_initial
        frame_span = self._mask_sel_frame_span

        # Clamp to cuboid bounds
        x_3d = float(np.clip(new_center[0], 0, W))
        y_3d = float(np.clip(new_center[1], 0, H))
        z_3d = float(np.clip(new_center[2], 0, D))

        # Convert back to (frame_x, frame_y, frame_idx)
        frame_x = x_3d
        frame_y = H - y_3d  # un-flip Y
        frame_idx = initial + (z_3d / D) * frame_span if D > 0 else initial

        self._mask_sel_points[point_idx] = (frame_x, frame_y, frame_idx)

        # Update the translucent quad
        self._update_mask_selector_quad()

        # Emit signal with updated points
        self.oblique_points_changed.emit(
            [tuple(p) for p in self._mask_sel_points]
        )

    def _update_mask_selector_quad(self):
        """Redraw the translucent quad surface for the current mask selector points."""
        if not hasattr(self, '_mask_sel_points') or len(self._mask_sel_points) < 4:
            return
        W = self._mask_sel_W
        H = self._mask_sel_H
        D = self._mask_sel_D
        initial = self._mask_sel_initial
        frame_span = self._mask_sel_frame_span

        # Remove old quad if it exists
        if hasattr(self, '_mask_sel_quad_actor') and self._mask_sel_quad_actor is not None:
            try:
                self.plotter.remove_actor(self._mask_sel_quad_actor)
            except Exception:
                pass

        pts_3d = []
        for pt in self._mask_sel_points:
            x, y, fi = pt
            z = D * (fi - initial) / frame_span if frame_span > 0 else 0
            pts_3d.append([
                float(np.clip(x, 0, W)),
                float(H - np.clip(y, 0, H)),
                float(np.clip(z, 0, D)),
            ])

        verts = np.array(pts_3d, dtype=np.float32)
        faces = np.array([3, 0, 1, 2, 3, 0, 2, 3], dtype=np.int32)
        quad_mesh = pv.PolyData(verts, faces)
        self._mask_sel_quad_actor = self.plotter.add_mesh(
            quad_mesh, color="#cc4444", opacity=0.3,
            show_edges=True, edge_color="#ff6666", line_width=2,
        )
        self.plotter.render()

    # ------------------------------------------------------------------
    # Slitscan: Planar cut 3D preview (H/V with texture)
    # ------------------------------------------------------------------

    def display_slitscan_planar(self, texture_image, scan_direction,
                                 mask_type, frame_width, frame_height, depth,
                                 mask_left=0, mask_right=0,
                                 mask_top=0, mask_bottom=0):
        """Render a textured diagonal plane cut inside a wireframe cuboid.

        The plane sweeps diagonally from one edge of the mask to the other
        across the time axis (Z), creating a diagonal slice through the cube.

        Args:
            texture_image: (H, W, 3) uint8 — the generated slitscan image
            scan_direction: str — "L→R", "R→L", "T→B", "B→T"
            mask_type: "Vertical" or "Horizontal"
            frame_width, frame_height: video resolution
            depth: number of sampled frames
            mask_left/right/top/bottom: border insets
        """
        if not self._capturing:
            self._last_display_call = (
                "display_slitscan_planar",
                (texture_image, scan_direction, mask_type,
                 frame_width, frame_height, depth),
                {"mask_left": mask_left, "mask_right": mask_right,
                 "mask_top": mask_top, "mask_bottom": mask_bottom},
            )

        self._start_scene([texture_image])

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        # Wireframe cuboid
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # Mask region bounds
        my1 = float(mask_top)
        my2 = float(frame_height - mask_bottom)
        mx1 = float(mask_left)
        mx2 = float(frame_width - mask_right)

        # Build a diagonal plane: the slit sweeps from one edge to the other
        # across time (Z axis). We subdivide into a grid for proper texture mapping.
        n_sub = 32

        if mask_type == "Vertical":
            # Slit sweeps horizontally: at Z=0 slit is at start_x, at Z=D at end_x
            if scan_direction in ("L→R", ""):
                start_x, end_x = mx1, mx2
            else:
                start_x, end_x = mx2, mx1

            # Mirror X to compensate for VTK camera right-vector convention
            # (camera right-vector has negative x, so YZ-plane faces appear mirrored).
            start_x_m = W - start_x
            end_x_m = W - end_x

            # 4 corners of the diagonal plane
            p0 = np.array([start_x_m, H - my1, 0], dtype=np.float32)  # top-near
            p1 = np.array([end_x_m,   H - my1, D], dtype=np.float32)  # top-far
            p2 = np.array([end_x_m,   H - my2, D], dtype=np.float32)  # bot-far
            p3 = np.array([start_x_m, H - my2, 0], dtype=np.float32)  # bot-near
        else:
            # Slit sweeps vertically
            if scan_direction in ("T→B", ""):
                start_y, end_y = my1, my2
            else:
                start_y, end_y = my2, my1

            # The picture is mirrored below, and so are the borders beside it
            mx1, mx2 = W - mx2, W - mx1
            p0 = np.array([mx1, H - start_y, 0], dtype=np.float32)
            p1 = np.array([mx2, H - start_y, 0], dtype=np.float32)
            p2 = np.array([mx2, H - end_y,   D], dtype=np.float32)
            p3 = np.array([mx1, H - end_y,   D], dtype=np.float32)

        # When time is inverted: reverse the plane's sweep direction
        # AND counter-flip the texture's time axis so the image stays
        # visually unchanged while the plane shifts.
        if self._time_inverted:
            if mask_type == "Vertical":
                start_x, end_x = end_x, start_x
                start_x_m = W - start_x
                end_x_m = W - end_x
                p0 = np.array([start_x_m, H - my1, 0], dtype=np.float32)
                p1 = np.array([end_x_m,   H - my1, D], dtype=np.float32)
                p2 = np.array([end_x_m,   H - my2, D], dtype=np.float32)
                p3 = np.array([start_x_m, H - my2, 0], dtype=np.float32)
                texture_image = np.fliplr(texture_image)
            else:
                start_y, end_y = end_y, start_y
                p0 = np.array([mx1, H - start_y, 0], dtype=np.float32)
                p1 = np.array([mx2, H - start_y, 0], dtype=np.float32)
                p2 = np.array([mx2, H - end_y,   D], dtype=np.float32)
                p3 = np.array([mx1, H - end_y,   D], dtype=np.float32)
                texture_image = np.flipud(texture_image)

        # Correct for camera viewing convention: the camera right-vector has
        # negative x, so XZ-plane faces (horizontal mask) appear horizontally
        # mirrored.  YZ-plane faces (vertical mask) are handled by mirroring
        # the geometry coordinates above.
        tex_src = texture_image
        if mask_type == "Horizontal":
            tex_src = np.fliplr(texture_image)
        # p0 is the top left of the picture, so the first edge has v = 1
        lines = np.linspace(0, 1, n_sub + 1)
        self._add_textured_surface(
            bilinear_position(p3, p2, p1, p0), self._fit(tex_src),
            us=lines, vs=lines)

        self._finish_scene()

    # ------------------------------------------------------------------
    # Slitscan: Oblique 3D preview with texture (post-generation)
    # ------------------------------------------------------------------

    def display_slitscan_oblique_textured(self, texture_image, oblique_points,
                                           frame_width, frame_height, depth,
                                           initial_frame=0, last_frame=None):
        """Render the oblique cut plane with the generated texture.

        Args:
            texture_image: (H, W, 3) uint8 — the generated oblique slitscan
            oblique_points: list of 4 (x, y, frame_idx) tuples
            frame_width, frame_height: video resolution
            depth: number of sampled frames
            initial_frame, last_frame: absolute frame range
        """
        if not self._capturing:
            self._last_display_call = (
                "display_slitscan_oblique_textured",
                (texture_image, oblique_points, frame_width, frame_height, depth),
                {"initial_frame": initial_frame, "last_frame": last_frame},
            )

        self._start_scene([texture_image])

        W = float(frame_width)
        H = float(frame_height)
        D = float(depth)
        self._dims = (W, H, D)

        if last_frame is None:
            last_frame = initial_frame + depth - 1
        frame_span = max(1, last_frame - initial_frame)

        # Wireframe cuboid
        box_verts = np.array([
            [0, 0, 0], [W, 0, 0], [W, H, 0], [0, H, 0],
            [0, 0, D], [W, 0, D], [W, H, D], [0, H, D],
        ], dtype=np.float32)
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for a, b in edges:
            line = pv.Line(box_verts[a], box_verts[b])
            self.plotter.add_mesh(line, color="#555555", line_width=1)

        # When time is inverted, reverse the Z ordering of the quad
        # corners so the plane sweeps in the opposite direction.
        if self._time_inverted:
            # Reverse the quad: swap top-edge (0,1) with bottom-edge (2,3)
            oblique_points = [
                oblique_points[2], oblique_points[3],
                oblique_points[0], oblique_points[1],
            ]

        # Build textured quad from the 4 oblique points
        if len(oblique_points) >= 4:
            pts_3d = []
            for pt in oblique_points:
                x, y, fi = pt
                z = D * (fi - initial_frame) / frame_span if frame_span > 0 else 0
                pts_3d.append([
                    float(np.clip(x, 0, W)),
                    float(H - np.clip(y, 0, H)),
                    float(np.clip(z, 0, D)),
                ])

            # Subdivide the quad into a grid for better texture mapping
            n_sub = 32
            lines = np.linspace(0, 1, n_sub + 1)
            self._add_textured_surface(
                bilinear_position(*pts_3d[:4]), self._fit(texture_image),
                us=lines, vs=lines)

        self._finish_scene()

    def close(self):
        self.recorder.finish()
        self.moves_panel.leave()
        self.camera.stop()
        self.scan.close()
        self.sound.close()
        self._fill.close()
        self.plotter.close()
        super().close()
