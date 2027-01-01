"""Floating panels must paint every pixel they claim, or old pictures show through."""

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage, QRegion
from PySide6.QtWidgets import QWidget

STALE = QColor(255, 0, 255)  # stands for whatever was on screen before


def draw_over_stale(widget):
    """Draw *widget* the way Qt does, over memory with an older picture in it."""
    image = QImage(widget.size(), QImage.Format_RGB32)
    image.fill(STALE)
    widget.render(image, QPoint(), QRegion(widget.rect()),
                  QWidget.DrawWindowBackground | QWidget.DrawChildren)
    return image


def stale_pixels(image, area=None):
    area = area or QRect(0, 0, image.width(), image.height())
    return [(x, y) for y in range(area.top(), area.bottom() + 1)
            for x in range(area.left(), area.right() + 1)
            if image.pixelColor(x, y) == STALE]


@pytest.mark.parametrize("collapsed", [False, True])
@pytest.mark.parametrize("name", ["_toolbar", "_overlay"])
def test_3d_panels_paint_all_their_pixels(preview3d, name, collapsed):
    panel = getattr(preview3d, name)
    if collapsed:
        (panel._toggle_collapse if name == "_toolbar"
         else preview3d._toggle_overlay_collapse)()
    panel.adjustSize()
    assert stale_pixels(draw_over_stale(panel)) == []


@pytest.mark.parametrize("background", [None, QColor("#ffffff")])
def test_empty_2d_view_paints_its_background(background):
    from ui.preview.slice_preview import SlicePreview
    view = SlicePreview()
    view.resize(500, 400)
    view.show()
    view._set_bg_color(background)
    image = draw_over_stale(view._canvas)
    assert stale_pixels(image) == []
    # The rounded corner of the toolbar shows the canvas behind it.
    corner = view._toolbar_widget.geometry().topLeft()
    assert image.pixelColor(corner) == view._bg_color
    view.close()
