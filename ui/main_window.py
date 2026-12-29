import logging
import os
import shutil
from functools import partial

import numpy as np
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QActionGroup, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class _AdaptiveStack(QStackedWidget):
    """QStackedWidget that sizes to the *current* page, not the largest."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(self._page_changed)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        w = self.currentWidget()
        if w:
            return self._as_high_as_needed(w, w.sizeHint())
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        w = self.currentWidget()
        if w:
            return self._as_high_as_needed(w, w.minimumSizeHint())
        return super().minimumSizeHint()

    def _as_high_as_needed(self, page, size):
        """With the text wrapped as it is at this width."""
        if page.hasHeightForWidth():
            size.setHeight(page.heightForWidth(max(self.width(), size.width())))
        return size

    def hasHeightForWidth(self):
        """Asked for it, Qt takes the highest of all pages and leaves gaps around the others."""
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()

    def width_needed(self):
        """What the widest page needs, so that the sidebar stays as it is from mode to mode."""
        return max(self.widget(i).minimumSizeHint().width() for i in range(self.count()))

    def _page_changed(self, _index):
        for i in range(self.count()):
            self.widget(i).setSizePolicy(
                QSizePolicy.Preferred,
                QSizePolicy.Ignored if i != _index else QSizePolicy.Preferred,
            )
        self.updateGeometry()
        self.adjustSize()

from config import APP_NAME, MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT, SIDEBAR_WIDTH
from export.export_result import export_result, has_mesh, save_fill, save_orthogonal, save_print
from export.loaded_pictures import LoadedPictures
from models.project_state import ProjectState
from models.result import (
    picture_of, result_kind, result_mode, result_views, scene_id, tag_result,
)
from models import recipe
from models.result_shelf import ResultShelf
from models.time_map import TimeMap
from ui.locate_video import ask_for_video
from ui.look_desk import LookDesk
from ui.queue_desk import QueueDesk
from ui.session_desk import SessionDesk
from ui.settings_desk import SettingsDesk
from ui.start_page import StartPage
from ui.tour import Tour, TourStrip
from ui.results_list import THUMBNAIL, KeepDialog, ResultsButton, readable_size
from ui.sidebar.video_panel import VideoPanel
from ui.sidebar.mode_selector import ModeSelector
from ui.sidebar.slice_controls import SliceControls
from ui.sidebar.cuboid_controls import CuboidControls
from ui.sidebar.cylinder_controls import CylinderControls
from ui.sidebar.rings_controls import RingsControls
from ui.sidebar.slittear_controls import SlitTearControls
from ui.sidebar.slitscan_controls import SlitscanControls
from ui.sidebar.export_controls import ExportControls
from ui.sidebar.generate_panel import GeneratePanel
from ui.preview.frame_viewer import FrameViewer
from ui.preview.frame_scrubber import FrameScrubber
from ui.preview.playback import Playback
from ui.widgets.drawing_canvas import DrawingCanvas
from ui.widgets.export_status import ExportStatus
from utils import language, recent, unsaved
from utils.captures import capture_name, captures_dir, default_output
from utils.crash_log import log_dir
from processing.export_job import ExportQueue
from processing.generation import complete, prepare
from utils.language import tr
from utils.settings import load_setting, save_setting

logger = logging.getLogger(__name__)

# Unsaved results that are together larger than this are a reason to ask
_MANY_BYTES = 5_000_000_000


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)

        self.state = ProjectState(self)
        self._last_result = None
        self._generating_mode = None  # mode of the generation in progress
        self._generating_folder = ""  # where it writes to

        # Drawing canvas model for Slit-Tear mode
        self._drawing_canvas = DrawingCanvas(self)

        self.shelf = ResultShelf(self)
        self._to_discard = []  # chosen in the question on closing
        self.exports = ExportQueue(self)
        self._closing_after_exports = False
        self._looked = False  # for what the last session left

        self._load_stylesheet()
        self._build_ui()
        self.settings_desk = SettingsDesk(self)
        self.look_desk = LookDesk(self)
        self.session_desk = SessionDesk(self)
        self.queue_desk = QueueDesk(self)
        self._preview_toolbar.insertWidget(
            self._preview_toolbar.indexOf(self._btn_results), self.queue_desk.button)
        self.tour = Tour(self, self._tour_strip)
        self._guide = None
        self._build_menus()
        self._connect_signals()
        self.setAcceptDrops(True)

    @property
    def _last_result(self):
        """The open result: what the previews and exports work on."""
        return self._open_result_data

    @_last_result.setter
    def _last_result(self, result):
        self._open_result_data = result
        self._pictures = LoadedPictures()  # those of the last one can go

    def _load_stylesheet(self):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        qss_path = os.path.join(base_dir, "resources", "styles", "theme.qss")
        if os.path.exists(qss_path):
            with open(qss_path, "r") as f:
                qss = f.read()
            # Resolve relative resource paths to absolute
            res_prefix = os.path.join(base_dir, "resources").replace("\\", "/")
            qss = qss.replace("url(resources/", f"url({res_prefix}/")
            self.setStyleSheet(qss)

    def _build_ui(self):
        # --- Sidebar (left) ---
        self.sidebar_widget = QWidget()
        self.sidebar_layout = QVBoxLayout(self.sidebar_widget)
        self.sidebar_layout.setContentsMargins(10, 8, 10, 8)
        self.sidebar_layout.setSpacing(6)

        # Video panel
        self.video_panel = VideoPanel()
        self.sidebar_layout.addWidget(self.video_panel)

        # Mode selector
        self.mode_selector = ModeSelector()
        self.sidebar_layout.addWidget(self.mode_selector)

        # Stacked widget for mode-specific control panels
        self.mode_controls_stack = _AdaptiveStack()
        self.slice_controls = SliceControls(self.state)
        self.cuboid_controls = CuboidControls(self.state)
        self.cylinder_controls = CylinderControls(self.state)
        self.rings_controls = RingsControls(self.state)
        self.slittear_controls = SlitTearControls(self.state)
        self.slitscan_controls = SlitscanControls(self.state)
        self.mode_controls_stack.addWidget(self.cuboid_controls)    # index 0
        self.mode_controls_stack.addWidget(self.cylinder_controls)  # index 1
        self.mode_controls_stack.addWidget(self.rings_controls)     # index 2
        self.mode_controls_stack.addWidget(self.slice_controls)     # index 3
        self.mode_controls_stack.addWidget(self.slitscan_controls)  # index 4
        self.mode_controls_stack.addWidget(self.slittear_controls)  # index 5
        # Default to Cuboid controls (index 0)
        self.mode_controls_stack.setCurrentIndex(0)
        self.sidebar_layout.addWidget(self.mode_controls_stack)

        # Export controls
        self.export_controls = ExportControls(self.state)
        self.sidebar_layout.addWidget(self.export_controls)

        self.sidebar_layout.addStretch()

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sidebar_scroll.setWidget(self.sidebar_widget)
        self._sidebar_scroll = sidebar_scroll

        # Below the settings, always in sight however many there are
        self.generate_panel = GeneratePanel(self.state)
        self._sidebar = QWidget()
        column = QVBoxLayout(self._sidebar)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(sidebar_scroll, 1)
        foot = QVBoxLayout()
        foot.setContentsMargins(10, 6, 10, 8)
        foot.addWidget(self.generate_panel)
        column.addLayout(foot)
        self._sidebar.setMaximumWidth(500)
        self.sidebar_widget.installEventFilter(self)    # see _fit_sidebar
        self._sidebar.resize(SIDEBAR_WIDTH, 0)

        # --- Preview area (right) ---
        preview_container = QWidget()
        preview_layout = QVBoxLayout(preview_container)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(0)

        # Preview toggle toolbar (top-left of preview area)
        self._preview_toolbar = QHBoxLayout()
        self._preview_toolbar.setContentsMargins(8, 4, 8, 4)
        self._preview_toolbar.setSpacing(4)

        self._btn_mask = QToolButton()
        self._btn_mask.setText(tr("Mask Selection"))
        self._btn_mask.setCheckable(True)
        self._btn_mask.setChecked(True)
        self._btn_mask.setToolTip(tr("Show the video frame with mask overlay and frame range "
                                     "controls"))

        self._btn_2d = QToolButton()
        self._btn_2d.setText(tr("2D Preview"))
        self._btn_2d.setCheckable(True)
        self._btn_2d.setToolTip(tr("Show generated textures laid out flat (time on horizontal "
                                   "axis)"))
        self._btn_2d.setEnabled(False)

        self._btn_3d = QToolButton()
        self._btn_3d.setText(tr("3D Preview"))
        self._btn_3d.setCheckable(True)
        self._btn_3d.setToolTip(tr("Show the 3D cuboid preview (Cuboid mode only)"))
        self._btn_3d.setEnabled(False)
        self._btn_3d.setVisible(False)

        self._btn_lab = QToolButton()
        self._btn_lab.setText(tr("Lab"))
        self._btn_lab.setCheckable(True)
        self._btn_lab.setToolTip(tr("Measure films, describe them and compare them"))

        self._preview_btn_group = QButtonGroup(self)
        self._preview_btn_group.setExclusive(True)
        self._preview_btn_group.addButton(self._btn_mask, 0)
        self._preview_btn_group.addButton(self._btn_2d, 1)
        self._preview_btn_group.addButton(self._btn_3d, 2)
        self._preview_btn_group.addButton(self._btn_lab, 3)

        # Sidebar toggle button (hamburger icon, left of preview tabs)
        self._btn_sidebar = QToolButton()
        self._btn_sidebar.setIcon(
            QIcon(
                os.path.join(
                    os.path.dirname(os.path.dirname(__file__)),
                    "resources", "icons", "hamburger.png",
                )
            )
        )
        self._btn_sidebar.setToolTip(tr("Toggle sidebar"))
        self._btn_sidebar.setCheckable(True)
        self._btn_sidebar.setChecked(True)
        self._preview_toolbar.addWidget(self._btn_sidebar)
        self._preview_toolbar.addSpacing(8)
        self._preview_toolbar.addWidget(self._btn_mask)
        self._preview_toolbar.addWidget(self._btn_2d)
        self._preview_toolbar.addWidget(self._btn_3d)
        self._preview_toolbar.addWidget(self._btn_lab)
        self._preview_toolbar.addStretch()

        self._btn_save = QToolButton()
        self._btn_save.setText(tr("Save Result"))
        self._btn_save.setToolTip(
            tr("Keep this result. Otherwise you are asked about it later, and it can go to the "
               "Trash"))
        self._btn_save.setVisible(False)
        self._btn_results = ResultsButton(self.shelf)
        self._preview_toolbar.addWidget(self._btn_save)
        self._preview_toolbar.addWidget(self._btn_results)

        preview_layout.addLayout(self._preview_toolbar)
        self._tour_strip = TourStrip()
        preview_layout.addWidget(self._tour_strip)

        # Stacked widget: page 0 = placeholder, page 1 = frame viewer
        self.preview_stack = QStackedWidget()

        # Page 0: the ways to begin
        self.start_page = StartPage()
        self.preview_stack.addWidget(self.start_page)  # index 0

        # Page 1: frame viewer
        self.frame_viewer = FrameViewer()
        self.preview_stack.addWidget(self.frame_viewer)  # index 1

        # Lazy-loaded preview widgets
        self._preview_3d = None   # 3D cuboid viewer
        self._orthogonal_frames = None  # whole frames shown in it
        self._slice_preview = None  # 2D image viewer (slice or unfolded cuboid)
        self._lab = None            # the Lab workspace

        preview_layout.addWidget(self.preview_stack, 1)

        # Frame scrubber (bottom of preview area)
        self.frame_scrubber = FrameScrubber()
        self.frame_scrubber.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        preview_layout.addWidget(self.frame_scrubber)

        # --- Splitter (resizable but not collapsible) ---
        self._splitter = QSplitter(Qt.Horizontal)
        self._splitter.addWidget(self._sidebar)
        self._splitter.addWidget(preview_container)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setCollapsible(0, False)
        self._splitter.setCollapsible(1, False)
        self._splitter.setSizes([SIDEBAR_WIDTH, self.width() - SIDEBAR_WIDTH])

        self.setCentralWidget(self._splitter)

    def _connect_signals(self):
        self.statusBar().addPermanentWidget(ExportStatus(self.exports, self))
        self.statusBar().setVisible(False)
        self.exports.changed.connect(self._on_exports_changed)
        self.statusBar().messageChanged.connect(lambda _: self._on_exports_changed())

        # Video loaded → update state, configure scrubber, show first frame
        self.video_panel.video_loaded.connect(self._on_video_loaded)

        # Timeline, playback and its keys
        self.playback = Playback(self, self.frame_viewer, self.frame_scrubber)
        self.playback.frame_shown.connect(self._on_frame_shown)
        self.preview_stack.currentChanged.connect(self._on_view_changed)
        self._on_view_changed()
        for box in self.findChildren(QAbstractSpinBox):
            # After Enter, the keyboard belongs to the picture again.
            box.findChild(QLineEdit).returnPressed.connect(
                self.frame_viewer.setFocus, Qt.QueuedConnection)
        self.frame_scrubber.range_changed.connect(self._on_range_changed)
        self.frame_scrubber.sampling_changed.connect(self._on_sampling_changed)

        # Mode changed → update state and swap control panels
        self.mode_selector.mode_changed.connect(self._on_mode_changed)

        # Update export panel visibility based on mode
        self.export_controls.set_mode(self.state.current_mode)

        # Slice controls settings changed → repaint overlay
        self.slice_controls.settings_changed.connect(self.frame_viewer.update)

        # Cuboid controls settings changed → repaint overlay
        self.cuboid_controls.settings_changed.connect(self.frame_viewer.update)
        self.cuboid_controls.settings_changed.connect(self.generate_panel.update_estimate)
        self.cuboid_controls.settings_changed.connect(self._on_chroma_settings_changed)

        # Cylinder controls settings changed → repaint overlay
        self.cylinder_controls.settings_changed.connect(self.frame_viewer.update)

        # Rings controls settings changed → repaint overlay
        self.rings_controls.settings_changed.connect(self.frame_viewer.update)

        # Slitscan controls settings changed → repaint overlay + update 3D button
        self.slitscan_controls.settings_changed.connect(self.frame_viewer.update)
        self.slitscan_controls.settings_changed.connect(self._on_slitscan_settings_changed)

        # Slit-Tear controls signals
        self.slittear_controls.settings_changed.connect(self.frame_viewer.update)
        self.slittear_controls.undo_requested.connect(self._on_slittear_undo)
        self.slittear_controls.clear_requested.connect(self._on_slittear_clear)
        self._drawing_canvas.lines_changed.connect(self._on_slittear_lines_changed)
        self.settings_desk.watch()
        self.settings_desk.history.changed.connect(self.session_desk.refresh_title)

        # FrameViewer drag signals → update sidebar spinboxes
        self.frame_viewer.slit_dragged.connect(self.slice_controls.set_position_from_drag)
        self.frame_viewer.ortho_slit_dragged.connect(self.slice_controls.set_ortho_position_from_drag)
        self.frame_viewer.cuboid_border_dragged.connect(self.cuboid_controls.set_borders_from_drag)
        self.frame_viewer.slitscan_border_dragged.connect(
            self.slitscan_controls.set_borders_from_drag)
        self.frame_viewer.cylinder_center_dragged.connect(
            self.cylinder_controls.set_center_from_drag)
        self.frame_viewer.cylinder_radius_dragged.connect(
            self.cylinder_controls.set_radius_from_drag)
        self.frame_viewer.rings_center_dragged.connect(self.rings_controls.set_center_from_drag)

        # Eyedropper: cuboid chroma color picker
        self.cuboid_controls.eyedropper_requested.connect(
            self.frame_viewer.activate_eyedropper
        )
        self.frame_viewer.color_sampled.connect(self._on_color_sampled)

        # Object extraction: preview mask, point prompt, model download
        self.cuboid_controls.preview_mask_requested.connect(self._on_preview_mask)
        self.cuboid_controls.prompt_point_requested.connect(self._on_prompt_point_mode)
        self.cuboid_controls.download_model_requested.connect(self._on_download_model)
        self.frame_viewer.point_sampled.connect(self._on_point_sampled)

        # Orthogonal toggle → show/hide 3D button
        self.slice_controls.orthogonal_toggled.connect(self._on_orthogonal_toggled)

        # PDF export
        self.export_controls.export_pdf_clicked.connect(self._on_export_pdf)

        # Generate pipeline
        self.generate_panel.generate_btn.clicked.connect(self._on_generate)
        self.generate_panel.generation_finished.connect(self._on_generation_finished)
        self.generate_panel.generation_cancelled.connect(self._on_generation_stopped)
        self.generate_panel.generation_failed.connect(self._on_generation_stopped)

        # The results of the session
        self.shelf.changed.connect(self._refresh_save_button)
        self.shelf.changed.connect(self.session_desk.refresh_title)
        self._btn_save.clicked.connect(lambda: self._save_results([self.shelf.current]))
        self._btn_results.chosen.connect(self._open_shelved)
        self._btn_results.save_wanted.connect(self._save_results)
        self._btn_results.rename_wanted.connect(self._rename_result)
        self._btn_results.reveal_wanted.connect(lambda item: self._reveal(item.folder))
        self._btn_results.settings_wanted.connect(self._use_settings_of)
        self._btn_results.discard_wanted.connect(self._discard_results)
        self._btn_results.compare_wanted.connect(self.compare_results)

        # Preview toggle buttons
        self._preview_btn_group.idClicked.connect(self._on_preview_toggle)

        # Sidebar toggle button
        self._btn_sidebar.toggled.connect(self._on_sidebar_toggle)

        # Load preview
        self.video_panel.preview_loaded.connect(self._on_preview_loaded)

    def _build_menus(self):
        file_menu = self.menuBar().addMenu(tr("&File"))
        self.session_desk.build_menu(file_menu)
        file_menu.addSeparator()
        file_menu.addAction(tr("Save for Blender…"), self._save_for_blender)
        file_menu.addAction(tr("Save for 3D Printing…"), self._save_for_printing)
        edit_menu = self.menuBar().addMenu(tr("&Edit"))
        edit_menu.addAction(self.settings_desk.undo_action)
        edit_menu.addAction(self.settings_desk.redo_action)
        help_menu = self.menuBar().addMenu(tr("&Help"))
        help_menu.addAction(tr("First Steps with an Example Film"), self.session_desk.first_steps)
        help_menu.addAction(tr("Guide to KinoVolume"), lambda: self.show_guide("app"))
        help_menu.addAction(tr("Guide to the Lab"), self._show_lab_guide)
        help_menu.addSeparator()
        self._build_language_menu(help_menu)
        help_menu.addAction(tr("Open Log Folder"), self._open_log_folder)

    def _build_language_menu(self, menu):
        """Named in every language, so that nobody is lost in a foreign one."""
        languages, group = menu.addMenu("Language · Idioma"), QActionGroup(self)
        chosen = load_setting(language.SETTING)
        for code, name in (("", tr("Like the computer")), *language.LANGUAGES.items()):
            action = languages.addAction(name)
            action.setCheckable(True)
            action.setChecked(code == (chosen if chosen in language.LANGUAGES else ""))
            action.triggered.connect(lambda _=False, code=code: self._choose_language(code))
            group.addAction(action)

    def _choose_language(self, code):
        save_setting(language.SETTING, code)
        self.statusBar().showMessage(language.said_in(
            code or language.language(),
            "KinoVolume uses this language the next time that you open it"), 8000)

    def _save_for_blender(self):
        """The volume on screen and its camera move as a Blender scene."""
        view = self._preview_3d
        if self.current_view() != "3d" or view is None or view.scene() is None:
            self.statusBar().showMessage(
                tr("First open a result as a volume, with “3D Preview”."), 6000)
            return
        from ui.preview.blender_job import BLENDER

        view.set_moves(True)
        view.moves_panel.open_dialog(BLENDER)

    def _save_for_printing(self):
        """What moves through a filled volume, as one solid body."""
        view, result = self._preview_3d, self._last_result
        if (self.current_view() != "3d" or view is None or not result
                or result_kind(result) != "cuboid_fill"):
            self.statusBar().showMessage(
                tr("First open a Cuboid Fill as a volume, with “3D Preview”. Only its frames can "
                   "become a solid body."), 8000)
            return
        from export.print_picture import side_of
        from ui.print_dialog import PrintDialog

        paths, layout, _ = view.fill_view()
        right, _, back = view.camera.goal().axes()
        dialog = PrintDialog(paths, layout, view.visible_parts(), self, side_of(right, back))
        if not dialog.exec():
            return
        path = self._ask_view_path("print", dialog.extension())
        if path:
            self._run_view_export(path, partial(
                save_print, dict(result), path, paths, layout, dialog.how(),
                show=dialog.show_parts(), colors=dialog.colors()))

    def show_guide(self, name, heading=""):
        """A guide in a window beside this one."""
        from ui.guide_window import GuideWindow

        if self._guide is None:
            self._guide = GuideWindow(self, name)
            self._guide.show_wanted.connect(self._show_from_guide)
        self._guide.open_guide(name)
        self._guide.show()
        self._guide.raise_()
        self._guide.activateWindow()
        if heading:
            self._guide.show_heading(heading)

    def _show_from_guide(self, place):
        if place == "first-steps":
            self.session_desk.first_steps()
        elif place == "lab":
            self._btn_lab.click()

    def _show_lab_guide(self):
        """The guide lies beside the Lab that it speaks of."""
        self._btn_lab.click()
        self._ensure_lab().show_guide()

    def _open_log_folder(self):
        folder = log_dir()
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _on_video_loaded(self, video_source):
        self.state.set_video_source(video_source)
        self.playback.open(video_source.file_path, video_source.frame_count)
        self.frame_scrubber.configure(video_source.frame_count, video_source.fps)
        # Switch to Mask Preview
        self._btn_mask.setChecked(True)
        self.preview_stack.setCurrentWidget(self.frame_viewer)
        self.frame_scrubber.setVisible(True)
        # Show the first frame
        frame = video_source.get_frame(0)
        if frame is not None:
            self.state.current_frame_index = 0
            self.frame_viewer.set_frame(frame)
        self.frame_viewer.setFocus()
        self.playback.update_shortcuts()
        # Configure overlay for current mode
        self.frame_viewer.configure_for_mode(self.state.current_mode, self.state)
        # Clear slit-tear lines for the new video and reconnect canvas
        self._drawing_canvas.clear()
        if self.state.current_mode == "Slit-tear":
            self.frame_viewer.set_drawing_canvas(self._drawing_canvas)
        self._show_lab_cuts()
        self.settings_desk.history.begin()
        recent.add(recent.FILM, video_source.file_path)
        self.session_desk.refresh_title()

    def _on_view_changed(self, *_):
        shown = self.preview_stack.currentWidget()
        self.playback.set_active(shown is self.frame_viewer)
        in_lab = self._lab is not None and shown is self._lab
        self.settings_desk.set_keys(not in_lab)
        self.session_desk.set_keys(not in_lab)

    def is_generating(self):
        return self._generating_mode is not None

    def current_view(self):
        """``frame``, ``2d``, ``3d`` or ``lab``."""
        return ("frame", "2d", "3d", "lab")[max(0, self._preview_btn_group.checkedId())]

    def show_lab(self):
        """Go to the Lab and return it."""
        self._btn_lab.click()
        return self._lab

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and not self.is_generating():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        # After the drop, which must end first: there may be a question.
        QTimer.singleShot(0, lambda: self.session_desk.drop(paths))

    def _on_frame_shown(self, frame_index):
        self.state.current_frame_index = frame_index

    def _on_range_changed(self, initial, last):
        self.state.initial_frame = initial
        self.state.last_frame = last
        self.state.settings_changed.emit()

    def _on_sampling_changed(self, rate):
        self.state.sampling_rate = rate
        self.state.settings_changed.emit()

    def _on_mode_changed(self, mode):
        self.state.current_mode = mode
        self.state.mode_changed.emit(mode)
        # Swap mode-specific control panel
        mode_index = {"Cuboid": 0, "Cylinder": 1, "Rings": 2, "Slice": 3, "Slit-scan": 4, "Slit-tear": 5}.get(mode, 0)
        self.mode_controls_stack.setCurrentIndex(mode_index)
        # Configure overlay drawing for the active mode
        self.frame_viewer.configure_for_mode(mode, self.state)
        # Set up drawing canvas for Slit-tear mode
        if mode == "Slit-tear":
            self.frame_viewer.set_drawing_canvas(self._drawing_canvas)
        else:
            self.frame_viewer.set_drawing_canvas(None)
        # Show/hide 3D format option
        self.export_controls.set_mode(mode)
        if mode == "Slice":
            self.export_controls.mesh_row.setVisible(self.state.orthogonal_enabled)
        # An open result stays viewable while another mode is being set up
        self._refresh_result_buttons()
        # Switch to Mask Preview when mode changes
        self._btn_mask.setChecked(True)
        self._on_preview_toggle(0)

    # --- Generate pipeline ---

    def _on_generate(self):
        self.playback.pause()
        self.frame_scrubber.commit_pending_edits()
        if not self.generate_panel.validate():
            return
        if self.queue_desk.queue.is_busy():
            self.queue_desk.add_current(show=True)
            return
        if not self.generate_panel.warn_memory():
            return

        output_dir = self.export_controls.get_output_dir()
        if not output_dir:
            return
        if self.exports.is_busy() and self._last_result and os.path.abspath(
                output_dir) == os.path.abspath(self._last_result.get("output_dir", "")):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(
                self, tr("Export Running"),
                tr("The last result is still being exported from this folder. Wait for it, cancel "
                   "it, or choose another folder."))
            return

        if not self._may_generate_again():
            return
        if not self.generate_panel.warn_disk_space(output_dir):
            return

        mode = self.state.current_mode
        if mode == "Slit-tear":
            # Sync drawn lines to state before processing
            self.state.slittear_lines = self._drawing_canvas.lines
            if not self.state.slittear_lines:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(
                    self, tr("No Lines"),
                    tr("Draw at least one line on the frame before generating."),
                )
                return
        processor = prepare(
            self.state, output_dir, self.export_controls.asks_what_to_keep(), self)
        if processor is None:
            return
        self.queue_desk.queue.hold(True)
        self._generating_folder = output_dir

        # Disable controls during generation
        self._generating_mode = mode
        self._set_controls_enabled(False)
        self.generate_panel.start_with_processor(processor)

    def _on_generation_finished(self, result):
        mode, self._generating_mode = self._generating_mode, None
        self._set_controls_enabled(True)

        if not result:
            self.queue_desk.queue.hold(False)
            return
        result = complete(result, self.state, mode)
        self._last_result = result
        self._shelve(result)
        self._open_result(result, self._preferred_view(result, respect_opt_out=True))
        self._export_mesh(result)
        self.queue_desk.queue.hold(False)

    # --- Presenting a result ---

    def _preferred_view(self, result, respect_opt_out=False):
        """The view to open a result in: ``"3d"``, ``"2d"`` or ``None``.

        With *respect_opt_out*, the sidebar's "no 3D preview" settings apply.
        They only stop 3D from opening by itself; its button still works.
        """
        kind = result_kind(result)
        views = result_views(result)
        wants_3d = "3d" in views and kind != "slittear"
        if respect_opt_out:
            if kind in ("cuboid_void", "cuboid_fill"):
                wants_3d = wants_3d and self.state.cuboid_preview_enabled
            elif kind == "cylinder":
                wants_3d = wants_3d and self.state.cylinder_preview_quality != "No preview"
        if wants_3d:
            return "3d"
        return "2d" if "2d" in views else None

    def _open_result(self, result, view):
        """Make *result* current: update the buttons and show it."""
        self._refresh_result_buttons()
        if view is None:
            return
        self.frame_scrubber.setVisible(False)
        self._set_sidebar_visible(False)
        (self._btn_3d if view == "3d" else self._btn_2d).setChecked(True)
        self._present_result(result, view)
        self._add_thumbnail(result)

    def _present_result(self, result, view):
        """Draw *result* as what it is.  The only place that picks a preview."""
        if view not in result_views(result):
            return
        kind = result_kind(result)
        if view == "3d":
            preview = self._ensure_preview_3d()
            preview.set_output_dir(self.state.output_dir, capture_name(result))
            preview.begin_scene(scene_id(result))
            preview.scan.set_result(result)
            preview.sound.set_result(result)
            preview.set_quality(self.state.preview_quality)
            {
                "cuboid_void": self._show_3d_preview,
                "cuboid_fill": self._show_cuboid_fill_3d,
                "cylinder": self._show_cylinder_3d_preview,
                "orthogonal": self._show_orthogonal_3d_preview,
                "slittear": self._show_slittear_3d_preview,
                "slitscan_planar": self._show_slitscan_3d_from_result,
            }[kind](result)
        elif kind == "orthogonal":
            self._show_orthogonal_2d_preview(result)
        elif kind == "cuboid_void":
            self._show_unfolded_preview(result)
        elif kind == "cylinder":
            self._show_slice_preview(result["face_paths"]["surface"])
        else:
            self._show_slice_preview(result["image_path"])

    def _refresh_result_buttons(self):
        """Offer the views of the open result, whichever mode is selected."""
        views = result_views(self._last_result)
        mode = self.state.current_mode
        mode_has_3d = (
            mode in ("Cuboid", "Cylinder", "Slit-scan", "Slit-tear")
            or (mode == "Slice" and self.state.orthogonal_enabled)
        )
        self._btn_2d.setEnabled("2d" in views)
        self._btn_3d.setEnabled("3d" in views)
        self._btn_3d.setVisible("3d" in views or mode_has_3d)
        self.export_controls.set_pdf_enabled("pdf" in views)

        source = result_mode(self._last_result)
        shown = tr("\nShowing: {source} result", source=tr(source)) if source else ""
        self._btn_2d.setToolTip(
            tr("Show generated textures laid out flat (time on horizontal axis)") + shown)
        self._btn_3d.setToolTip(tr("Show the result as a 3D volume") + shown)

    def _ensure_preview_3d(self):
        """Return the 3D widget, creating it on first use (it is slow to start)."""
        if self._preview_3d is None:
            from ui.preview.preview_3d import Preview3D
            self._preview_3d = Preview3D()
            self._preview_3d.quality_changed.connect(self._on_preview_quality_changed)
            self._preview_3d.fill_settings_changed.connect(
                self.cuboid_controls.show_fill_settings)
            self._preview_3d.export_view_clicked.connect(self._export_view)
            self._preview_3d.film_wanted.connect(self._locate_scan_film)
            self._preview_3d.captured.connect(self._report_capture)
            self.look_desk.serve(self._preview_3d)
            self.preview_stack.addWidget(self._preview_3d)
        return self._preview_3d

    def _on_preview_quality_changed(self, quality):
        """Remember the quality for every later 3D view."""
        self.state.preview_quality = quality
        self.cylinder_controls.show_preview_quality(quality)

    def _export_mesh(self, result, state=None, failed=None):
        """Start writing the 3D file that belongs to *result*, if it has one.

        For a result that isn't open: the *state* it was made with, and what to do if the file
        can't be written.
        """
        if not has_mesh(result):
            return
        pictures = self._pictures if state is None else LoadedPictures()
        state = state or self.state
        extension = self._mesh_extension(state)
        work = partial(
            export_result, dict(result), extension, pictures,
            fill_count=state.fill_count, fill_spacing=state.fill_spacing,
            fill_lock_length=state.fill_lock_length)
        self.exports.add(
            extension.upper(), work,
            saved=lambda path: self.statusBar().showMessage(
                tr("Saved {basename}", basename=os.path.basename(path)), 5000),
            failed=failed or (lambda error: self._report_export_failure(
                error, result.get("output_dir", ""))), folder=result.get("output_dir", ""))

    def _mesh_extension(self, state=None):
        return "obj" if "OBJ" in (state or self.state).mesh_format else "glb"

    def _on_exports_changed(self):
        """The status bar only takes room while there is something in it."""
        self.statusBar().setVisible(
            self.exports.is_busy() or bool(self.statusBar().currentMessage()))
        if self._closing_after_exports and not self.exports.is_busy():
            self._closing_after_exports = False
            self.close()

    def _report_export_done(self, path):
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setText(tr("Saved {basename}", basename=os.path.basename(path)))
        box.setInformativeText(f"{os.path.getsize(path) / 1e6:.1f} MB")
        box.addButton(QMessageBox.Ok)
        show = box.addButton(tr("Show in Folder"), QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton() is show:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _report_export_failure(self, error, folder, what=tr("3D file")):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(
            self, tr("{what} not saved", what=what),
            tr("The {what} couldn't be saved.\n\n{error}\n\nFolder: {folder}\n\n"
               "The generated images aren't affected.", what=what, error=error, folder=folder))

    def eventFilter(self, watched, event):
        if watched is self.sidebar_widget and event.type() == QEvent.LayoutRequest:
            self._fit_sidebar()
        return super().eventFilter(watched, event)

    def _fit_sidebar(self):
        """Never narrower than its texts, which are longer in some languages than in others."""
        edges = self.sidebar_layout.contentsMargins()
        needed = max(self.sidebar_widget.minimumSizeHint().width(),
                     self.mode_controls_stack.width_needed() + edges.left() + edges.right())
        bar = self._sidebar_scroll.verticalScrollBar().sizeHint().width()
        self._sidebar.setMinimumWidth(min(needed + bar, self._sidebar.maximumWidth()))

    def closeEvent(self, event):
        if (self._lab is not None and not self._lab.may_leave()) or (
                not self.session_desk.may_leave()):
            self._closing_after_exports = False
            event.ignore()
            return
        if not self.queue_desk.may_leave() or not self._decide_before_closing():
            self._closing_after_exports = False
            event.ignore()
            return
        for item in self._to_discard:
            self.exports.drop(item.folder)
        if self.exports.is_busy():
            answer = self._ask_about_exports()
            if answer == "stop":
                self.exports.stop_and_wait()
            else:
                self._closing_after_exports = answer == "finish"
                event.ignore()
                return
        self.playback.close()
        self.queue_desk.shut()
        if self._lab is not None:
            self._lab.shut()
        if self._orthogonal_frames is not None:
            self._orthogonal_frames.close()
        self.generate_panel.stop_and_wait()
        self._clear_away_the_rest()
        self._throw_away(self._to_discard)
        self._to_discard = []
        self.session_desk.remember_last()
        if self.state.video_source is not None:
            self.state.video_source.close()
        super().closeEvent(event)

    def _ask_about_exports(self):
        """The window closes during an export: ``finish``, ``stop`` or ``stay``."""
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setText(tr("A file is still being exported."))
        box.setInformativeText(tr("Stopping it leaves no half-written file behind."))
        finish = box.addButton(tr("Finish, Then Close"), QMessageBox.AcceptRole)
        stop = box.addButton(tr("Stop and Close"), QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        return {finish: "finish", stop: "stop"}.get(box.clickedButton(), "stay")

    def _on_generation_stopped(self):
        """Generation was cancelled or failed: give the controls back."""
        self._generating_mode = None
        self._clear_away_the_rest()
        self._set_controls_enabled(True)
        self.queue_desk.queue.hold(False)

    # --- The results of the session ---

    def _shelve(self, result, folder=None):
        """Put the open result in the list, saved unless its folder says otherwise."""
        folder = folder or result.get("output_dir")
        if folder:
            self.shelf.show(self.shelf.add(result, folder, not unsaved.is_marked(folder)))

    def _add_thumbnail(self, result):
        """A small picture for the list, once the big one has been read anyway."""
        item = self.shelf.current
        if item is None or item.result is not result or item.thumbnail is not None:
            return
        path = picture_of(result)
        try:
            if path:
                from PIL import Image
                picture = Image.fromarray(self._pictures.read_rgb(path))
                picture.thumbnail((2 * THUMBNAIL.width(), 2 * THUMBNAIL.height()))
                item.thumbnail = np.array(picture)
        except (OSError, ValueError):
            logger.warning("No small picture of %s", path)

    def _refresh_save_button(self):
        item = self.shelf.current
        self._btn_save.setVisible(item is not None and not item.saved)

    def compare_results(self, ticked=()):
        """Put results side by side on one page."""
        from export import comparison_sheet
        from ui.sheet_dialog import SheetDialog
        from ui.sheet_views import SheetViews

        self.playback.pause()
        views = SheetViews(self)
        dialog = SheetDialog(
            [item for item in self.shelf.items if item.result is not None], list(ticked),
            captures_dir(self.state.output_dir), self, views)
        wanted = dialog.exec()
        views.close(keep_files=bool(wanted))
        if wanted:
            sheet, path, width = dialog.chosen()

            def work(progress):
                try:
                    return comparison_sheet.save(sheet, path, width, progress)
                finally:
                    views.folder.cleanup()
            self.exports.add(
                "sheet", work,
                saved=self._report_export_done,
                failed=lambda error: self._report_export_failure(
                    error, os.path.dirname(path), tr("Comparison sheet")))
        dialog.deleteLater()
        views.deleteLater()

    def _use_settings_of(self, item):
        """Give the sidebar the settings that a result was made with."""
        from PySide6.QtWidgets import QMessageBox
        from utils.export_metadata import load_export_metadata
        try:
            made = recipe.from_metadata(load_export_metadata(item.folder))
            if made is None:
                raise ValueError(tr("This result doesn't say how it was made."))
            self.settings_desk.apply(made)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("Settings not used"), str(error))
            return
        self._btn_mask.click()
        self.statusBar().showMessage(tr("The settings of {name} are in the sidebar.",
                                        name=item.name), 6000)

    def _open_shelved(self, item, view=None):
        """Go back to a result of this session, in the view that is open now."""
        self.playback.pause()
        view = view or ("2d" if self._btn_2d.isChecked() else None)
        if not os.path.isdir(item.folder):
            self.statusBar().showMessage(tr("{name} isn't in its place any more.",
                                            name=item.name), 8000)
            return
        if item.result is None:
            self._on_preview_loaded(item.folder)
            if self.shelf.current is not item:
                self.statusBar().showMessage(
                    tr("{name} was never finished, so there is nothing to show.",
                       name=item.name), 8000)
            return
        self._last_result = item.result
        self.shelf.show(item)
        if view not in result_views(item.result):
            view = self._preferred_view(item.result)
        self._open_result(item.result, view)

    def _save_results(self, items):
        items = [item for item in items if item is not None and not item.saved]
        try:
            self.shelf.save(items)
        except OSError as error:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, tr("Not saved"),
                tr("The result couldn't be saved.\n\n{error}", error=error))
            return
        if items:
            what = items[0].folder if len(items) == 1 else tr("{items} results", items=len(items))
            self.statusBar().showMessage(tr("Saved {what}", what=what), 6000)

    def _keep_if_inside(self, path):
        """Exporting into the folder of the open result means wanting that result."""
        item = self.shelf.current
        if item is not None and not item.saved and (
                os.path.abspath(path) + os.sep).startswith(item.folder + os.sep):
            self._save_results([item])

    def _rename_result(self, item):
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        if self.exports.is_busy_with(item.folder):
            QMessageBox.information(self, tr("Export running"),
                                    tr("Wait until the export of this result has ended."))
            return
        name, done = QInputDialog.getText(
            self, tr("Rename result"), tr("Name of its folder:"), text=item.name)
        if not done or not name.strip():
            return
        old, shown = item.folder, item is self.shelf.current
        self.look_desk.remember()  # its scene gets another name, too
        try:
            self.shelf.rename(item, name)
        except ValueError as error:
            QMessageBox.warning(self, tr("Not renamed"), str(error))
            return
        if self._lab is not None:
            self._lab.result_moved(old, item.folder)
        if shown and item.result is not None:
            self._last_result = item.result
            if self._orthogonal_frames is not None:
                self._orthogonal_frames.leave()  # it knows the old paths
            if self._btn_2d.isChecked() or self._btn_3d.isChecked():
                self._present_result(item.result, "2d" if self._btn_2d.isChecked() else "3d")

    def _discard_results(self, items):
        """Move results to the Trash and show another one if the open one went."""
        looking = self._btn_2d.isChecked() or self._btn_3d.isChecked()
        self._throw_away(items)
        if self.shelf.current is None and looking:
            left = [item for item in self.shelf.items if item.result is not None]
            if left:
                self._open_shelved(left[-1])
            else:
                self._btn_mask.click()

    def _throw_away(self, items):
        items = [item for item in items if not item.saved]
        if not items:
            return
        if self.shelf.current in items:
            self._leave_result()
        for item in items:
            self.exports.drop(item.folder)
        stuck = self.shelf.discard(items)
        if stuck:
            self._report_stuck(stuck)
        else:
            what = items[0].name if len(items) == 1 else tr("{items} results", items=len(items))
            self.statusBar().showMessage(tr("Moved {what} to the Trash", what=what), 6000)

    def _report_stuck(self, items):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(
            self, tr("Not moved to the Trash"),
            tr("These results couldn't be moved to the Trash and are still in their place:\n\n")
            + "\n".join(item.folder for item in items))

    def _leave_result(self):
        """Nothing is open any more: its files may go."""
        self._last_result = None
        if self._orthogonal_frames is not None:
            self._orthogonal_frames.leave()
        if self._preview_3d is not None:
            self._preview_3d.empty()
        self._refresh_result_buttons()

    def _clear_away_the_rest(self):
        """What a cancelled or failed run left in the folder that was made for it."""
        folder, self._generating_folder = self._generating_folder, ""
        if folder and unsaved.is_marked(folder) and self.shelf.find(folder) is None:
            unsaved.throw_away(folder)

    def _may_generate_again(self):
        """Ask about the earlier results if the user wants that, or if they fill the disk."""
        waiting = self.shelf.unsaved()
        if not waiting:
            return True
        if self.export_controls.asks_before_each():
            question = tr("Keep the results you have before making a new one?")
        else:
            size = self.shelf.unsaved_size()
            base = self.state.output_dir or default_output()
            free = shutil.disk_usage(base).free if os.path.isdir(base) else size
            if size < min(_MANY_BYTES, free):
                return True
            question = (tr("The results that aren't saved take {readable_size}, and "
                           "{readable_size2} are free. Which do you want to keep?",
                           readable_size=readable_size(size), readable_size2=readable_size(free)))
        kept = self._ask_what_to_keep(waiting, question, tr("Go On"))
        if kept is None:
            return False
        self._save_results(kept)
        self._throw_away([item for item in waiting if item not in kept])
        return True

    def _decide_before_closing(self):
        """Ask once which unsaved results to keep.  False if the window has to stay."""
        waiting = self.shelf.unsaved()
        if not waiting or waiting == self._to_discard:
            return True
        self._to_discard = []
        count = len(waiting)
        kept = self._ask_what_to_keep(
            waiting, tr("Keep this result?") if count == 1
            else tr("Keep these {count} results?", count=count),
            tr("Close"))
        if kept is None:
            return False
        self._save_results(kept)
        self._to_discard = [item for item in waiting if not item.saved]
        return True

    def _ask_what_to_keep(self, items, question, go_on):
        """The items to keep, or None if the user changed their mind."""
        dialog = KeepDialog(items, question, self, go_on)
        return dialog.kept() if dialog.exec() else None

    def _look_for_unsaved(self):
        """Results that the last session left open come back into the list."""
        found = self.shelf.adopt(self.state.output_dir or default_output())
        from utils.export_metadata import load_result
        for item in found:
            try:
                item.result = load_result(item.folder)[0]
            except (OSError, ValueError, KeyError, TypeError):
                pass  # it was never finished
        if found:
            self.shelf.changed.emit()
            self.statusBar().showMessage(
                tr("1 result of last time wasn't saved. It is in the list under Results.")
                if len(found) == 1 else tr("{found} results of last time weren't saved. They are "
                                           "in the list under Results.", found=len(found)), 15000)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._looked:
            self._looked = True
            QTimer.singleShot(0, self._look_for_unsaved)

    def _reveal(self, folder):
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _report_capture(self, path):
        self.statusBar().showMessage(tr("Saved {basename} in Captures",
                                        basename=os.path.basename(path)), 5000)

    def _export_view(self):
        """Save the volume as it is on screen."""
        kind = result_kind(self._last_result)
        if kind == "cuboid_fill":
            self._export_fill_view()
        elif kind == "orthogonal":
            self._export_orthogonal_view()

    def _ask_view_path(self, stem, extension):
        """Suggest the next free name in the result's folder; None if cancelled."""
        from PySide6.QtWidgets import QFileDialog

        folder = self._last_result["output_dir"]
        number = 1
        while os.path.exists(os.path.join(folder, f"{stem}_{number:02d}.{extension}")):
            number += 1
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export this view"), os.path.join(folder, f"{stem}_{number:02d}.{extension}"),
            tr("3D file (*.{extension})", extension=extension))
        if path and not path.lower().endswith(f".{extension}"):
            path += f".{extension}"
        return path or None

    def _run_view_export(self, path, work, saved=None):
        """Save in the background and say how it went."""
        def done(value):
            if saved is not None:
                saved(value)
            self._report_export_done(path)

        self.exports.add(
            os.path.splitext(path)[1][1:].upper(), work, saved=done,
            failed=lambda error: self._report_export_failure(error, os.path.dirname(path)),
            folder=self._last_result.get("output_dir", ""))
        self._keep_if_inside(path)

    def _export_fill_view(self):
        """Save the fill volume as it is on screen, after asking how."""
        from ui.fill_export_dialog import FillExportDialog

        result = self._last_result
        paths, layout, opacities = self._preview_3d.fill_view()
        show = self._preview_3d.visible_parts()
        dialog = FillExportDialog(paths, layout, opacities, self.state.mesh_format, self,
                                  show)
        if not dialog.exec():
            return
        path = self._ask_view_path("fill_view", dialog.extension())
        if path:
            self._run_view_export(path, partial(
                save_fill, dict(result), path, paths, dialog.layout_to_export(),
                edges=dialog.edges(), max_texture=dialog.max_texture(),
                opacities=dialog.opacities(), show=show))

    def _show_cylinder_3d_preview(self, result):
        self._ensure_preview_3d()

        face_images = self._pictures.read_faces(result)

        self._preview_3d.display_cylinder(face_images, result["dimensions"])
        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _show_3d_preview(self, result):
        self._ensure_preview_3d()

        face_images = self._pictures.read_faces(result)

        self._preview_3d.display_cuboid(face_images, result["dimensions"])
        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _show_cuboid_fill_3d(self, result):
        self._ensure_preview_3d()

        # The sliders of the 3D view update the sidebar too, so the state is
        # always the latest choice.
        self._preview_3d.set_fill_settings(
            self.state.fill_count, self.state.fill_spacing, self.state.fill_lock_length)

        self._preview_3d.display_cuboid_fill(
            result["frames_dir"], result["dimensions"],
        )
        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _show_slice_preview(self, image_path):
        preview = self._ensure_slice_preview()
        preview.load_image(image_path)
        self.preview_stack.setCurrentWidget(preview)

    def _ensure_slice_preview(self):
        """The 2D view, ready to save captures of the open result."""
        if self._slice_preview is None:
            from ui.preview.slice_preview import SlicePreview
            self._slice_preview = SlicePreview()
            self._slice_preview.captured.connect(self._report_capture)
            self.preview_stack.addWidget(self._slice_preview)
        self._slice_preview.set_output_dir(
            self.state.output_dir, capture_name(self._last_result))
        return self._slice_preview

    def _show_unfolded_preview(self, result):
        """Show unfolded cuboid faces in the SlicePreview widget."""
        face_images = self._pictures.read_faces(result)

        preview = self._ensure_slice_preview()
        preview.load_cuboid_faces(face_images)
        self.preview_stack.setCurrentWidget(preview)

    def _on_preview_toggle(self, btn_id):
        """Switch between Mask(0), 2D(1) and 3D(2) previews and the Lab(3)."""
        if btn_id == 0:
            # Mask preview = frame viewer + scrubber visible; auto-show sidebar
            self.frame_scrubber.setVisible(True)
            self._set_sidebar_visible(True)
            if self.state.video_source is not None:
                self.preview_stack.setCurrentWidget(self.frame_viewer)
            else:
                self.preview_stack.setCurrentIndex(0)
        elif btn_id == 1:
            # 2D preview — hide scrubber, auto-hide sidebar
            self.frame_scrubber.setVisible(False)
            self._set_sidebar_visible(False)
            self._present_result(self._last_result, "2d")
        elif btn_id == 2:
            # 3D preview — hide scrubber, auto-hide sidebar
            self.frame_scrubber.setVisible(False)
            self._set_sidebar_visible(False)
            self._present_result(self._last_result, "3d")
        elif btn_id == 3:
            self.frame_scrubber.setVisible(False)
            self._set_sidebar_visible(False)
            lab = self._ensure_lab()
            self.preview_stack.setCurrentWidget(lab)
            video = self.state.video_source
            lab.bring(self._last_result, video.file_path if video is not None else None)

    # --- The Lab ---

    def _ensure_lab(self):
        if self._lab is None:
            from ui.lab.workspace import LabWorkspace
            self._lab = LabWorkspace()
            self._lab.cuts_changed.connect(self._show_lab_cuts)
            self.preview_stack.addWidget(self._lab)
            if self.session_desk.lab_path:
                self._lab.open(self.session_desk.lab_path)
        return self._lab

    def _show_lab_cuts(self):
        """The timeline shows the cuts that were corrected in the Lab, if it has them."""
        video = self.state.video_source
        if self._lab is None or video is None:
            return
        if not self._lab.shows(video.file_path):
            return
        cuts = self._lab.session.known_cuts()
        if cuts is not None:
            self.playback.correct_cuts(cuts)
        else:
            self.playback.reload_cuts()

    def _set_sidebar_visible(self, visible):
        """Show or hide the sidebar and sync the hamburger toggle button."""
        self._sidebar.setVisible(visible)
        self._btn_sidebar.blockSignals(True)
        self._btn_sidebar.setChecked(visible)
        self._btn_sidebar.blockSignals(False)

    def _on_sidebar_toggle(self, checked):
        """Manual sidebar toggle via hamburger button."""
        self._sidebar.setVisible(checked)

    def _on_preview_loaded(self, folder_path):
        """Load a previously generated preview from a folder."""
        # --- Try metadata.json first (full, mode-aware reconstruction) ---
        meta_path = os.path.join(folder_path, "metadata.json")
        if os.path.exists(meta_path):
            try:
                self._load_preview_from_metadata(folder_path)
                return
            except Exception as _meta_err:
                print(f"[Preview] metadata load failed, falling back to heuristic: {_meta_err}")

        # --- Heuristic fallback ---
        # Check if it's a cuboid output (has face PNGs)

        face_names = ["front", "back", "top", "bottom", "left", "right"]
        face_paths = {}
        for name in face_names:
            for ext in ("png", "tiff"):
                p = os.path.join(folder_path, f"{name}.{ext}")
                if os.path.exists(p):
                    face_paths[name] = p
                    break

        if len(face_paths) == 6:
            # Cuboid output — determine dimensions from face images
            front_img = self._pictures.read(face_paths["front"])
            top_img = self._pictures.read(face_paths["top"])
            dims = {
                "width": front_img.shape[1],
                "height": front_img.shape[0],
                "depth": top_img.shape[0],
            }
            self._last_result = tag_result({
                "output_dir": folder_path,
                "face_paths": face_paths,
                "dimensions": dims,
            }, "Cuboid")
            self._shelve(self._last_result)
            self._open_result(self._last_result, "3d")
            return

        # Check for slice output (single image file)
        for fname in sorted(os.listdir(folder_path)):
            if fname.lower().endswith((".png", ".tiff", ".tif")):
                # Skip face textures by name
                base = os.path.splitext(fname)[0].lower()
                if base in face_names:
                    continue
                img_path = os.path.join(folder_path, fname)
                self._last_result = {"image_path": img_path}
                self._shelve(self._last_result, folder_path)
                self._open_result(self._last_result, "2d")
                return

    def _load_preview_from_metadata(self, folder_path):
        """Reconstruct 2D/3D preview from a saved metadata.json.

        Called from ``_on_preview_loaded`` when a ``metadata.json`` file is
        found in the selected folder.  Raises on any unrecoverable error so the
        caller can fall back to the heuristic approach.
        """
        from utils.export_metadata import load_result

        result, settings = load_result(folder_path)
        if result_kind(result) == "cuboid_fill" and "fill_count" in settings:
            self.cuboid_controls.show_fill_settings(
                int(settings["fill_count"]), float(settings["fill_spacing"]),
                bool(settings["fill_lock_length"]))

        view = self._preferred_view(result)
        if view is None:
            raise ValueError(tr("Cannot restore preview for mode={result_mode!r}",
                                result_mode=result_mode(result)))

        self._last_result = result
        self._shelve(result)
        self._open_result(result, view)

    # --- Chroma helpers ---

    def _on_color_sampled(self, r, g, b):

        """Eyedropper picked a color — forward to the cuboid controls."""
        self.cuboid_controls.set_chroma_color(r, g, b)

    # --- Object extraction helpers ---

    def _on_preview_mask(self):
        """Run extraction on the current frame and show mask overlay."""
        self.playback.pause()
        frame = self.frame_viewer.current_frame()
        if frame is None:
            return

        s = self.state
        mode = s.extraction_mode
        if mode == "none":
            self.frame_viewer.show_mask_overlay(None)
            self._mask_overlay_active = False
            return

        self._mask_overlay_active = True

        # For chroma, generate a quick preview too
        if mode == "chroma":
            from processing.chroma_processor import apply_chroma_key
            rgba = apply_chroma_key(frame, s.chroma_color, s.chroma_tolerance, s.chroma_fade)
            # Extract alpha as mask for overlay
            mask = rgba[:, :, 3]
        else:
            from processing.object_detector import extract_mask
            mask = extract_mask(
                frame,
                mode=mode,
                prompt_point=s.extraction_prompt_point,
                invert=s.extraction_invert,
                canny_low=s.edge_canny_low,
                canny_high=s.edge_canny_high,
                dilate_iter=s.edge_dilate,
                min_area=s.edge_min_area,
                ai_model=s.ai_model,
                ai_confidence=s.ai_confidence,
            )

        self.frame_viewer.show_mask_overlay(mask, chroma_style=(mode == "chroma"))

    def _on_chroma_settings_changed(self):
        """Auto-refresh mask overlay when chroma settings change."""
        if self.state.extraction_mode == "chroma" and self._mask_overlay_active:
            self._on_preview_mask()

    _prompt_point_mode = False
    _mask_overlay_active = False

    def _on_prompt_point_mode(self):
        """Enter point-prompt mode: next click on frame picks extraction point."""
        self._prompt_point_mode = True
        self.frame_viewer.activate_point_prompt()

    def _on_point_sampled(self, x, y):
        """Handle click in point-prompt mode."""
        self._prompt_point_mode = False
        self.cuboid_controls.set_prompt_point(x, y)
        # Auto-run preview mask after setting the point
        self._on_preview_mask()

    def _on_download_model(self, model_name):
        """Download an AI model in a background thread."""
        from PySide6.QtWidgets import QMessageBox, QProgressDialog
        from PySide6.QtCore import QThread, Signal as QtSignal

        progress = QProgressDialog(
            tr("Downloading {model_name} model…", model_name=model_name), tr("Cancel"),
            0, 100, self
        )
        progress.setWindowTitle(tr("Model Download"))
        progress.setMinimumDuration(0)
        progress.setValue(0)

        class DownloadWorker(QThread):
            progress_update = QtSignal(int, int)
            finished = QtSignal(str)   # path or empty on error
            error = QtSignal(str)

            def __init__(self, name):
                super().__init__()
                self._model_name = name

            def run(self):
                try:
                    from processing.object_detector import download_model
                    path = download_model(
                        self._model_name,
                        progress_callback=lambda dl, total: self.progress_update.emit(dl, total),
                    )
                    self.finished.emit(str(path))
                except Exception as e:
                    self.error.emit(str(e))

        worker = DownloadWorker(model_name)

        def on_progress(downloaded, total):
            if total > 0:
                progress.setValue(int(downloaded * 100 / total))
            else:
                progress.setValue(0)

        def on_finished(path):
            progress.close()
            self.cuboid_controls.set_ai_download_complete()
            QMessageBox.information(self, tr("Download Complete"),
                                    tr("Model saved to:\n{path}", path=path))
            worker.deleteLater()

        def on_error(msg):
            progress.close()
            QMessageBox.critical(self, tr("Download Failed"), msg)
            worker.deleteLater()

        worker.progress_update.connect(on_progress)
        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        progress.canceled.connect(worker.terminate)
        worker.start()

    # --- Orthogonal helpers ---

    def _on_orthogonal_toggled(self, checked):
        """Show/hide 3D button when orthogonal checkbox is toggled."""
        if self.state.current_mode == "Slice":
            self._refresh_result_buttons()
            self.export_controls.mesh_row.setVisible(checked)

    def _export_orthogonal_view(self):
        """Save the frames shown now, and a 3D file with them."""
        path = self._ask_view_path("orthogonal_view", self._mesh_extension())
        if not path:
            return
        result, frames = self._last_result, self._preview_3d.display_frames()

        def saved(files):
            result["display_frames"] = {**(result.get("display_frames") or {}), **files}
            if result is self._last_result:
                self._orthogonal_frames.saved(files)

        self._run_view_export(path, partial(
            save_orthogonal, dict(result), path, frames,
            self._orthogonal_frames.video_path(), self._pictures), saved)

    def _locate_scan_film(self):
        """Ask for the film that a scan or the sound needs, once for the whole result."""
        scan = self._preview_3d.scan
        path, note = ask_for_video(self, *scan.source())
        if path is None:
            return
        if scan.is_film():
            scan.use_film(path, note)
        self._preview_3d.sound.use_film(path, note)
        if result_kind(self._last_result) == "orthogonal":
            self._orthogonal_frames.use_located(path, note)
        else:
            self._on_video_located(path)

    def _on_video_located(self, path):
        """Remember where the film of the open result is, if that is allowed."""
        from utils.export_metadata import METADATA_FILENAME, record_video_path

        folder = self._last_result["output_dir"]
        if self.state.include_video_path and os.path.exists(
                os.path.join(folder, METADATA_FILENAME)):
            try:
                record_video_path(folder, path)
            except (OSError, ValueError):
                logger.exception("Could not note the video in the metadata")

    def _show_orthogonal_3d_preview(self, result):
        preview = self._ensure_preview_3d()
        if self._orthogonal_frames is None:
            from ui.preview.orthogonal_frames import OrthogonalFrames
            self._orthogonal_frames = OrthogonalFrames(preview, preview.frame_strip, self)
            self._orthogonal_frames.video_located.connect(self._on_video_located)
        preview.display_orthogonal(
            self._pictures.read_rgb(result["vertical_path"]),
            self._pictures.read_rgb(result["horizontal_path"]),
            result["slit_position"], result["ortho_position"],
            result["frame_width"], result["frame_height"],
            result["frames_processed"], time_map=TimeMap.from_result(result),
        )
        self._orthogonal_frames.open(result)
        self.preview_stack.setCurrentWidget(preview)

    def _show_orthogonal_2d_preview(self, result):
        """Stack vertical and horizontal slice images vertically for 2D preview."""
        from PIL import Image as PILImage

        v_img = self._pictures.read_rgb(result["vertical_path"])
        h_img = self._pictures.read_rgb(result["horizontal_path"])

        # The two slices are stored with different time axes: the vertical slice
        # has time on its horizontal axis (columns = time), while the horizontal
        # slice has time on its vertical axis (rows = time).  That makes the
        # horizontal slice appear 90°-rotated relative to the vertical one.
        # Rotate ONLY the horizontal slice 90° counter-clockwise so both share
        # the same orientation (time runs left→right) in the 2D preview.
        # Preview only — the exported slice images on disk are left untouched.
        h_img = np.rot90(h_img, k=1)

        # Stack vertically with a small gap


        gap = 4
        max_w = max(v_img.shape[1], h_img.shape[1])
        total_h = v_img.shape[0] + gap + h_img.shape[0]
        # Use interface background colour (30, 30, 30) instead of black
        combined = np.full((total_h, max_w, 3), 30, dtype=np.uint8)
        combined[:v_img.shape[0], :v_img.shape[1]] = v_img
        combined[v_img.shape[0] + gap:, :h_img.shape[1]] = h_img

        # Save temp combined image
        temp_path = os.path.join(result["output_dir"], "_orthogonal_combined.png")
        PILImage.fromarray(combined).save(temp_path)
        self._show_slice_preview(temp_path)

    # --- PDF export ---

    def _on_export_pdf(self):
        """Export a printable PDF unfold for the last cuboid or cylinder result."""
        result = self._last_result
        if "pdf" not in result_views(result):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, tr("No Result"),
                tr("Generate a cuboid or cylinder first, then export PDF."),
            )
            return

        controls = self.export_controls
        self.exports.add(
            "PDF", partial(export_result, dict(result), "pdf", self._pictures,
                           paper_size=controls.paper_combo.currentText(),
                           scale_mode=controls.scale_combo.currentText().lower()),
            saved=self._report_export_done,
            failed=lambda error: self._report_export_failure(
                error, result.get("output_dir", ""), "PDF"),
            folder=result.get("output_dir", ""))
        self._keep_if_inside(result["output_dir"])

    # --- Slit-Tear helpers ---

    def _on_slittear_undo(self):
        self._drawing_canvas.undo()

    def _on_slittear_clear(self):
        self._drawing_canvas.clear()

    def _on_slittear_lines_changed(self):
        """Called when the DrawingCanvas model's lines change."""
        self.slittear_controls.update_line_list(self._drawing_canvas)
        self.frame_viewer.update()

    def _show_slittear_3d_preview(self, result):
        """Show slit-tear curtain meshes in the 3D viewer."""
        self._ensure_preview_3d()

        vs = self.state.video_source
        # Fall back to dimensions from the result when no video is loaded
        # (e.g. when restoring via "Open Result Folder").
        frame_w = result.get("frame_width") or (vs.width if vs else None)
        frame_h = result.get("frame_height") or (vs.height if vs else None)
        if frame_w is None or frame_h is None:
            return

        image_path = result.get("image_path")
        rasterized = result.get("rasterized_lines", [])
        pixel_counts = result.get("line_pixel_counts", [])
        depth = result.get("frames_processed", 1)

        if not image_path or not rasterized:
            return

        full_img = self._pictures.read_rgb(image_path)

        self._preview_3d.display_slittear(
            full_img, rasterized, pixel_counts, depth,
            frame_w, frame_h,
        )
        self.preview_stack.setCurrentWidget(self._preview_3d)


    def _show_slitscan_3d_from_result(self, result):
        """Show slitscan 3D preview with textured plane after generation."""
        self._ensure_preview_3d()

        vs = self.state.video_source
        # Fall back to frame dimensions stored in the result dict when no
        # video is loaded (e.g. when restoring via "Open Result Folder").
        frame_w = result.get("frame_width") or (vs.width if vs else None)
        frame_h = result.get("frame_height") or (vs.height if vs else None)
        if frame_w is None or frame_h is None:
            return

        image_path = result.get("image_path")
        if not image_path:
            return
        tex_img = self._pictures.read_rgb(image_path)

        sampling_mode = result.get("sampling_mode", "")
        mask_type = result.get("mask_type", "")
        depth = result.get("frames_processed", 1)

        if sampling_mode == "Oblique":
            oblique_points = result.get("oblique_points", [])
            if oblique_points:
                self._preview_3d.display_slitscan_oblique_textured(
                    tex_img, oblique_points,
                    frame_w, frame_h, depth,
                    initial_frame=result.get("initial_frame", self.state.initial_frame),
                    last_frame=result.get("last_frame", self.state.last_frame),
                )
        elif sampling_mode == "Planar cut (3D)":
            scan_dir = result.get("scan_direction", "L→R")
            self._preview_3d.display_slitscan_planar(
                tex_img, scan_dir, mask_type,
                frame_w, frame_h, depth,
                mask_left=result.get("mask_left", 0),
                mask_right=result.get("mask_right", 0),
                mask_top=result.get("mask_top", 0),
                mask_bottom=result.get("mask_bottom", 0),
            )

        self.preview_stack.setCurrentWidget(self._preview_3d)


    def _show_slitscan_3d_preview(self, result):
        """Show slitscan oblique 3D preview with void cuboid + cutting plane."""
        self._ensure_preview_3d()

        vs = self.state.video_source
        if vs is None:
            return

        oblique_points = result.get("oblique_points", [])
        if not oblique_points:
            return

        depth = result.get("frames_processed", 1)
        self._preview_3d.display_slitscan_oblique(
            oblique_points, vs.width, vs.height, depth,
        )
        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _show_slitscan_void_3d_preview(self, result):
        """Show slitscan void cuboid 3D preview for vertical/horizontal."""
        self._ensure_preview_3d()

        vs = self.state.video_source
        if vs is None:
            return

        dims = {
            "width": result.get("frame_width", vs.width),
            "height": result.get("frame_height", vs.height),
            "depth": result.get("frames_processed", 1),
            "mask_type": result.get("mask_type", "Vertical"),
        }
        self._preview_3d.display_slitscan_void(
            dims,
            result.get("mask_left", 0),
            result.get("mask_right", 0),
            result.get("mask_top", 0),
            result.get("mask_bottom", 0),
        )
        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _show_slitscan_mask_selector(self):
        """Show 3D wireframe preview for Slitscan Planar cut mode (pre-generation).

        Displays a wireframe cuboid with mask region visualization.
        """
        self._ensure_preview_3d()

        s = self.state
        vs = s.video_source
        if vs is None:
            return

        depth = max(1, (s.last_frame - s.initial_frame) // max(1, s.sampling_rate) + 1)

        dims = {
            "width": vs.width,
            "height": vs.height,
            "depth": depth,
            "mask_type": s.slitscan_mask_type,
        }
        self._preview_3d.display_slitscan_void(
            dims,
            s.slitscan_border_left,
            s.slitscan_border_right,
            s.slitscan_border_top,
            s.slitscan_border_bottom,
        )

        self.preview_stack.setCurrentWidget(self._preview_3d)

    def _on_slitscan_settings_changed(self):
        """Update 3D button when slitscan settings change.

        The 3D preview button is only enabled after generation completes.
        Pre-generation it stays disabled regardless of settings.
        """
        if self.state.current_mode != "Slit-scan":
            return
        # 3D is only enabled after generation — do nothing here

    def _set_controls_enabled(self, enabled):
        self.video_panel.setEnabled(enabled)
        self.mode_selector.setEnabled(enabled)
        self.mode_controls_stack.setEnabled(enabled)
        self.export_controls.setEnabled(enabled)
        self.frame_scrubber.setEnabled(enabled)
        self.playback.update_shortcuts()
        self.settings_desk.refresh()
