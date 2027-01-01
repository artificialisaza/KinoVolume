"""A slice, or the sides of a cuboid laid flat: zoom, move, turn, background, and a picture."""

import math

import numpy as np
from PIL import Image

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from export import backdrop
from ui import commands
from ui.widgets import background_menu
from ui.widgets.view_bar import ViewBar
from utils.captures import capture_path, captures_dir
from utils.language import tr

_PICTURE = commands.Command("picture", tr("Picture"), "camera",
                            tr("Save the whole picture as PNG, at its own size"))
_BACKGROUND = commands.Command("background", tr("Background"), "background",
                               tr("Change background colour"))
_KEY_STEP = 60         # the arrow keys move the picture by this many points


class SlicePreview(QWidget):
    """Displays a generated slice image or unfolded cuboid faces."""

    captured = Signal(str)  # a picture of the view was saved here
    stands_changed = Signal()   # what can() or is_on() answers may be different now

    FIT = "fit"
    ACTUAL = "1:1"
    FILL = "fill"

    ZOOM_STEP = 1.25

    # Background colour: None → use interface default (#1e1e1e)
    _DEFAULT_BG = QColor("#1e1e1e")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None
        self._mode = self.FIT
        self._custom_scale = 1.0
        self._offset = QPointF(0, 0)
        self._drag_start = None
        self._drag_offset = QPointF(0, 0)
        self._bg_color = QColor(self._DEFAULT_BG)
        self._rotation = 0  # 0 / 90 / 180 / 270

        # Capture output directory (set by main_window before a result is drawn)
        self._output_dir = None
        self._capture_name = ""

        # Cuboid unfolded state
        self._face_images = None
        self._face_visible = dict.fromkeys(("right", "top", "left", "bottom"), True)
        self._flipped = True            # so that the sides continue each other
        self._see_through = None        # a slice with clear parts, before it has a background

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.bar = self._make_bar()
        layout.addWidget(self.bar)
        self._canvas = _Canvas(self)
        layout.addWidget(self._canvas, 1)
        # Only a cuboid has sides; below the picture they are always in sight
        self.sides = ViewBar()
        self.sides.setObjectName("sidesBar")
        self.sides.asked.connect(self.do)
        label = QLabel(tr("Sides:"))
        label.setObjectName("infoLabel")
        self.sides.add_widget(label)
        self.sides.add(commands.SIDES_2D[:4], words=False, line=False)
        self.sides.add(commands.SIDES_2D[4:], words=False)
        self.sides.add_stretch()
        self.sides.setVisible(False)
        layout.addWidget(self.sides)
        self.stands_changed.connect(self._show_stands)
        self._show_stands()

    def _make_bar(self):
        bar = ViewBar()
        bar.asked.connect(self.do)
        fit, actual, fill, *turns = commands.PICTURE_2D
        bar.add((fit, actual, fill))
        bar.add(commands.ZOOM, words=False)
        self._percent = QLabel()
        self._percent.setObjectName("infoLabel")
        self._percent.setMinimumWidth(self._percent.fontMetrics().horizontalAdvance("1000 %"))
        bar.add_widget(self._percent)
        bar.add(turns)
        self.background_menu = background_menu.BackgroundMenu(parent=self)
        self.background_menu.chosen.connect(self._set_bg_color)
        bar.add_line()
        bar.add_menu(_BACKGROUND, self.background_menu)
        bar.add_stretch()
        bar.add((_PICTURE,), line=False)
        return bar

    def _show_stands(self):
        for bar in (self.bar, self.sides):
            for name, button in bar.buttons.items():
                if button.isCheckable():
                    bar.show_on(name, self.is_on(name))
                bar.set_enabled(name, self.can(name), self.why_not(name))
        self._show_percent()

    def _show_percent(self):
        self._percent.setText(
            "" if self._pixmap is None else f"{round(100 * self.shown_scale())} %")

    # ------------------------------------------------------------------
    # What can be done, by the names of ui/commands.py
    # ------------------------------------------------------------------

    def do(self, name):
        """Do what the command *name* says; one that is on is switched off."""
        if not self.can(name):
            return
        if name in _MODES:
            self._set_mode(_MODES[name])
        elif name.startswith("side_"):
            self._on_face_btn(name.removeprefix("side_"))
        else:
            {"zoom_in": self._zoom_in, "zoom_out": self._zoom_out,
             "turn_left": self._rotate_ccw, "turn_right": self._rotate_cw,
             "flip_sides": self._flip_sides, "picture": self._save_preview}[name]()
        self.stands_changed.emit()

    def is_on(self, name):
        """Whether the command *name* is switched on."""
        if name.startswith("side_"):
            return self._face_images is not None and self._face_visible[
                name.removeprefix("side_")]
        if name == "flip_sides":
            return self._flipped
        if name == "actual":
            return self._mode == self.ACTUAL and self._custom_scale == 1.0
        return _MODES.get(name) == self._mode

    def can(self, name):
        """Whether the command *name* can be used now."""
        return not self.why_not(name)

    def why_not(self, name):
        """What the command *name* needs before it can be used; empty if nothing."""
        if self._pixmap is None:
            return tr("Make a picture first")
        if name in _SIDES and self._face_images is None:
            return tr("Only a cuboid has sides")
        return ""

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_output_dir(self, output_dir: str, name: str = ""):
        """Tell the preview where captures go, and what their names begin with."""
        self._output_dir = output_dir
        self._capture_name = name

    def load_image(self, path):
        """Load and display a single image (slice mode)."""
        self._face_images = None
        self.sides.setVisible(False)
        self._rotation = 0
        pil_img = Image.open(path)
        self._see_through = pil_img.copy() if pil_img.mode == "RGBA" else None
        if self._see_through is None:
            self._set_pixmap_from_array(np.array(pil_img.convert("RGB")))
        else:
            self._set_pixmap_from_array(self._on_background())
        self.stands_changed.emit()

    def _on_background(self):
        """The slice with the background where it is clear; without one it stays clear."""
        color, picture = self._bg_color, self._see_through
        if color.alpha() == 0:
            return np.array(picture)
        whole = Image.new("RGB", picture.size, (color.red(), color.green(), color.blue()))
        whole.paste(picture, mask=picture.split()[3])
        return np.array(whole)

    def load_cuboid_faces(self, face_images):
        """Load cuboid face images for unfolded 2D preview.

        face_images: dict name->(H,W,3) uint8 numpy array
        """
        self._face_images = {k: v.copy() for k, v in face_images.items()}
        self._face_visible = dict.fromkeys(self._face_visible, True)
        self._see_through = None
        self._flipped = True
        self.sides.setVisible(True)
        self._rebuild_unfolded()
        self.stands_changed.emit()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _rebuild_unfolded(self):
        """Compose the visible face strips into one image and display."""
        if self._face_images is None:
            return

        def _to_rgb(img):
            if img.ndim == 3 and img.shape[2] == 4:
                return img[:, :, :3]
            return img

        # Order: Right, Top, Left, Bottom
        # top/bottom: (num_frames, mask_w, C) -> rotate so time = horizontal
        top = np.rot90(_to_rgb(self._face_images["top"]), k=1)
        bottom = np.rot90(_to_rgb(self._face_images["bottom"]), k=1)
        left = _to_rgb(self._face_images["left"])
        right = _to_rgb(self._face_images["right"])

        # Apply continuity flips when auto-flip is enabled
        if self._flipped:
            bottom = np.flipud(bottom)
            right = np.flipud(right)

        order = [
            ("right", right),
            ("top", top),
            ("left", left),
            ("bottom", bottom),
        ]

        visible = [(n, img) for n, img in order if self._face_visible.get(n, True)]
        if not visible:
            self._set_pixmap_from_array(np.zeros((100, 100, 3), dtype=np.uint8))
            return

        max_w = max(img.shape[1] for _, img in visible)
        separator = np.full((2, max_w, 3), 50, dtype=np.uint8)

        parts = []
        for i, (_name, img) in enumerate(visible):
            if i > 0:
                parts.append(separator)
            if img.shape[1] < max_w:
                pad = np.full((img.shape[0], max_w - img.shape[1], 3), 30, dtype=np.uint8)
                img = np.hstack([img, pad])
            parts.append(img)

        combined = np.vstack(parts)
        self._set_pixmap_from_array(combined)

    def _set_pixmap_from_array(self, arr):
        self._pixmap = _pixmap(arr)
        self._offset = QPointF(0, 0)
        self._custom_scale = 1.0
        self._canvas.update()

    def _set_mode(self, mode):
        self._mode = mode
        self._offset = QPointF(0, 0)
        self._custom_scale = 1.0
        self._canvas.update()

    def _sizes(self):
        """The canvas as the picture sees it, which may lie on its side, and the picture."""
        canvas = self._canvas.width(), self._canvas.height()
        if self._rotation % 180:
            canvas = canvas[::-1]
        return canvas, (max(1, self._pixmap.width()), max(1, self._pixmap.height()))

    def shown_scale(self):
        """Points on screen for each pixel of the picture."""
        if self._mode == self.ACTUAL:
            return self._custom_scale
        canvas, picture = self._sizes()
        return (min if self._mode == self.FIT else max)(
            canvas[0] / picture[0], canvas[1] / picture[1])

    def zoom_by(self, factor):
        """Larger or smaller, from what is on screen now; the middle stays where it is."""
        if self._pixmap is None:
            return
        before = self.shown_scale()
        # The picture stays at least 16 px in its smaller dimension
        least = max(16.0 / min(self._sizes()[1]), 0.01)
        scale = min(max(before * factor, least), max(before, 64.0))
        self._mode, self._custom_scale = self.ACTUAL, scale
        self._offset *= scale / before
        self._canvas.update()
        self.stands_changed.emit()

    def _zoom_in(self):
        self.zoom_by(self.ZOOM_STEP)

    def _zoom_out(self):
        self.zoom_by(1 / self.ZOOM_STEP)

    def move_by(self, dx, dy, start=None):
        """Move the picture on the screen, from where it is or from the offset *start*.

        There is nothing to move while all of it is seen.
        """
        if self._pixmap is None or self._mode == self.FIT:
            return
        a = math.radians(self._rotation)        # the offset turns with the picture
        ca, sa = math.cos(a), math.sin(a)
        offset = (self._offset if start is None else start) + QPointF(
            ca * dx + sa * dy, -sa * dx + ca * dy)
        if self._mode == self.FILL:             # the window stays filled
            scale = self.shown_scale()
            over = [max(0.0, (side * scale - room) / 2) for room, side in zip(*self._sizes())]
            offset = QPointF(min(max(offset.x(), -over[0]), over[0]),
                             min(max(offset.y(), -over[1]), over[1]))
        self._offset = offset
        self._canvas.update()

    def _rotate_cw(self):
        self._rotation = (self._rotation + 90) % 360
        self._offset = QPointF(0, 0)
        self._canvas.update()

    def _rotate_ccw(self):
        self._rotation = (self._rotation - 90) % 360
        self._offset = QPointF(0, 0)
        self._canvas.update()

    def _set_bg_color(self, color):
        """From the menu: None is the colour of the interface."""
        if not isinstance(color, QColor):
            color = QColor(0, 0, 0, 0) if color == backdrop.CLEAR else QColor(
                color or self._DEFAULT_BG)
        self._bg_color = color
        if self._see_through is not None:
            self._pixmap = _pixmap(self._on_background())
        self._canvas.update()

    # ------------------------------------------------------------------
    # Face toggle logic  (solo / add / reset)
    # ------------------------------------------------------------------

    def _on_face_btn(self, name):
        """Handle face button click with solo-first-then-add logic.

        - All visible + click one  → solo that face.
        - Some visible + click hidden one → add it.
        - Click the only visible face → reset: show all.
        """
        all_visible = all(self._face_visible.values())
        currently_visible = self._face_visible[name]
        num_visible = sum(self._face_visible.values())

        if all_visible:
            # Solo: show only the clicked face
            for k in self._face_visible:
                self._face_visible[k] = (k == name)
            # Auto-disable flip when soloing a flipped face
            if name in ("right", "bottom"):
                self._flipped = False
            else:
                self._flipped = True
        elif currently_visible and num_visible == 1:
            # Only this one is visible → reset to all
            for k in self._face_visible:
                self._face_visible[k] = True
            self._flipped = True
        elif not currently_visible:
            # Add this face
            self._face_visible[name] = True
        else:
            # Remove this face (others still visible)
            self._face_visible[name] = False

        self._rebuild_unfolded()

    def _flip_sides(self):
        self._flipped = not self._flipped
        self._rebuild_unfolded()

    def _save_preview(self):
        """Save the whole picture at its own size."""
        if self._pixmap is None:
            return
        path = capture_path(captures_dir(self._output_dir), self._capture_name, "2d", "png")
        self._pixmap.save(path, "PNG")
        self.captured.emit(path)


_MODES = {"fit": SlicePreview.FIT, "actual": SlicePreview.ACTUAL, "fill": SlicePreview.FILL}
_SIDES = tuple(command.name for command in commands.SIDES_2D)


def _pixmap(arr):
    """A pixmap from pixels with three or four channels."""
    arr = np.ascontiguousarray(arr)
    height, width, channels = arr.shape
    kind = QImage.Format_RGBA8888 if channels == 4 else QImage.Format_RGB888
    return QPixmap.fromImage(QImage(arr.data, width, height, width * channels, kind).copy())


class _Canvas(QWidget):
    """Internal painting surface for SlicePreview."""

    def __init__(self, preview):
        super().__init__(preview)
        self._preview = preview
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)     # for the arrow keys

    def showEvent(self, event):
        super().showEvent(event)
        self.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._preview._show_percent()

    def keyPressEvent(self, event):
        step = {Qt.Key_Left: (1, 0), Qt.Key_Right: (-1, 0),
                Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}.get(event.key())
        if step is not None and self._preview._mode != SlicePreview.FIT:
            self._preview.move_by(*(_KEY_STEP * way for way in step))
        elif event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self._preview.do("zoom_in")
        elif event.key() == Qt.Key_Minus:
            self._preview.do("zoom_out")
        elif event.key() == Qt.Key_F:                       # as in the 3D View
            self._preview.do("fit")
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        """Scrolling moves the picture, and zooms with ⌘ (Ctrl on other systems)."""
        if event.modifiers() & Qt.ControlModifier:
            self._preview.zoom_by(1.0015 ** event.angleDelta().y())
        else:
            way = event.pixelDelta() if not event.pixelDelta().isNull() else \
                event.angleDelta() / 2
            self._preview.move_by(way.x(), way.y())

    def event(self, event):
        if event.type() == QEvent.NativeGesture and \
                event.gestureType() == Qt.ZoomNativeGesture:
            self._preview.zoom_by(1 + event.value())
            return True
        return super().event(event)

    def paintEvent(self, event):
        p = self._preview
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        # Fill background (respects user colour choice)
        bg = p._bg_color
        if bg.alpha() == 0:
            # Transparent: draw a checkerboard pattern
            self._draw_checkerboard(painter)
        else:
            painter.fillRect(self.rect(), bg)
        if p._pixmap is None:
            return

        # Around the middle of the canvas, where the turned picture has its own axes
        pw, ph = p._pixmap.width(), p._pixmap.height()
        scale = p.shown_scale()
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(p._rotation)
        sw, sh = pw * scale, ph * scale
        x, y = p._offset.x() - sw / 2, p._offset.y() - sh / 2
        painter.drawPixmap(QRectF(x, y, sw, sh), p._pixmap, QRectF(0, 0, pw, ph))
        painter.end()

    def _draw_checkerboard(self, painter):
        """Draw a grey checkerboard to indicate transparency."""
        size = 12
        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), QColor("#555555"))
        painter.setPen(Qt.NoPen)
        dark = QColor("#444444")
        for row in range(0, h // size + 1):
            for col in range(0, w // size + 1):
                if (row + col) % 2 == 0:
                    painter.fillRect(col * size, row * size, size, size, dark)

    def mousePressEvent(self, event):
        p = self._preview
        if event.button() == Qt.LeftButton and p._mode != SlicePreview.FIT:
            p._drag_start = event.position()
            p._drag_offset = QPointF(p._offset)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        p = self._preview
        if p._drag_start is not None:
            delta = event.position() - p._drag_start
            p.move_by(delta.x(), delta.y(), start=p._drag_offset)
        elif p._mode != SlicePreview.FIT:
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        p = self._preview
        if event.button() == Qt.LeftButton:
            p._drag_start = None
            if p._mode != SlicePreview.FIT:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
