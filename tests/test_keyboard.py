"""Everything can be reached with the Tab key, and one sees where it went."""

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLineEdit,
    QScrollBar, QTableView,
    QToolTip, QWidget,
)

from models.video_source import VideoSource
from tests.conftest import finish_exports, wait
from ui.widgets.focus_ring import came_by_key
from utils.language import tr

_CONTROLS = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit)


@pytest.fixture
def window(fake_interactor, numbered_video, tmp_path):
    from ui.main_window import MainWindow

    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    window.resize(1280, 860)
    window.show()
    window.activateWindow()
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    wait(window.frame_viewer.hasFocus)
    yield window
    finish_exports(window)
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()


def _tab():
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    return QApplication.focusWidget()


def _reached(window):
    found = []
    while (here := _tab()) not in found:
        found.append(here)
    return found


def _controls(window):
    """What can be used now.  Of a group of buttons the chosen one: arrows lead to the others."""
    for widget in window.findChildren(QWidget):
        if not isinstance(widget, _CONTROLS):
            continue
        inside = isinstance(widget.parent(), (QAbstractSpinBox, QComboBox, QTableView))
        if widget.isVisible() and widget.isEnabled() and not inside and not isinstance(
                widget, QScrollBar):
            if widget.objectName() == "sectionTitle" and widget.icon().isNull():
                continue                # a title that doesn't fold
            group = widget.group() if isinstance(widget, QAbstractButton) else None
            if group is None or widget.isChecked():
                yield widget


def _missing(window):
    reached = _reached(window)
    return [(type(widget).__name__, widget.accessibleName() or widget.toolTip())
            for widget in _controls(window) if widget not in reached]


def test_tab_goes_everywhere_while_setting_up(window):
    assert not _missing(window)


def test_tab_goes_everywhere_in_the_lab(window):
    lab = window.show_lab()
    for page in range(5):
        lab.show_page(page)
        window.top_bar.settings.setFocus()
        assert not _missing(window), page


def test_the_ring_is_there_after_tab_and_not_after_a_click(window):
    here = _tab()
    assert came_by_key(here)
    ring = here.findChild(QWidget, "focusRing")
    assert ring.isVisible() and ring.size() == here.size()
    box = window.frame_scrubber.initial_spin
    QTest.mouseClick(box.lineEdit(), Qt.LeftButton)
    assert QApplication.focusWidget() is not here and not came_by_key(here)


def test_space_presses_what_tab_went_to(window):
    button = window.generate_panel.many_btn
    pressed = []
    button.clicked.disconnect()
    button.clicked.connect(lambda: pressed.append(1))
    while _tab() is not button:
        pass
    QTest.keyClick(button, Qt.Key_Space)
    assert pressed and not window.playback.is_playing()
    button.clearFocus()
    window.frame_viewer.setFocus()
    QTest.keyClick(window.frame_viewer, Qt.Key_Space)
    assert window.playback.is_playing()
    window.playback.pause()


def test_arrows_go_from_kind_to_kind_after_tab(window):
    tiles = window.mode_selector.tiles
    while _tab() is not tiles[window.mode_selector.kind()]:
        pass
    at, kind = window.frame_scrubber.playhead(), window.mode_selector.kind()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Right)
    assert window.mode_selector.kind() != kind and window.frame_scrubber.playhead() == at
    assert came_by_key(tiles[window.mode_selector.kind()])      # and the ring goes along


def test_what_is_held_says_why(window, monkeypatch):
    said = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, *_: said.append(text))

    def point_at(widget):
        QApplication.sendEvent(widget, QHelpEvent(QEvent.ToolTip, QPoint(3, 3), QPoint(3, 3)))
    window._set_controls_enabled(False)
    wait_for = tr("Wait until the result is finished, or cancel it.")
    for widget in (window.video_panel.open_button, window.mode_selector.preset_button,
                   window.frame_scrubber.initial_spin,
                   window.frame_scrubber.transport.buttons["play"]):
        point_at(widget)
        assert said.pop() == wait_for
    window._set_controls_enabled(True)
    point_at(window.mode_selector.preset_button)
    assert not said                     # the button shows its own tip again


def test_slit_tear_waits_for_a_line(window):
    panel = window.generate_panel
    window.mode_selector.tiles["slit_tear"].click()
    for button in (panel.generate_btn, panel.queue_btn):
        assert not button.isEnabled()
        assert button.toolTip() == tr("Draw a line on the picture first.")
    window._drawing_canvas.set_lines([[(10, 10), (60, 90)]])
    assert panel.generate_btn.isEnabled() and panel.queue_btn.isEnabled()
    window._drawing_canvas.clear()
    assert not panel.generate_btn.isEnabled()
    window.mode_selector.tiles["slice"].click()
    assert panel.generate_btn.isEnabled()


def test_the_time_is_never_cut(window):
    readout = window.frame_scrubber.transport.readout
    window.frame_scrubber.go_to(70)
    whole = tr("Frame {frame} / {max}    {timecode}", frame=70, max=119,
               timecode=readout.text()[-11:])
    readout.resize(400, readout.height())
    assert readout.text() == whole
    readout.resize(readout.minimumWidth(), readout.height())
    assert readout.text() != whole and readout.text().startswith("70 / 119")
    assert readout.fontMetrics().horizontalAdvance(readout.text()) <= readout.width()


def test_the_settings_keep_their_width_when_they_scroll(window):
    bar = window._sidebar_scroll.verticalScrollBar()
    window.mode_selector.tiles["slit_scan"].click()
    window.resize(1280, 1400)
    wait(lambda: not bar.isVisible())
    wide = window.mode_selector.width()
    window.resize(1280, 640)
    wait(bar.isVisible)
    QApplication.processEvents()
    assert window.mode_selector.width() == wide


def test_whole_film_says_why_it_is_grey(window, numbered_video):
    window.show_lab()
    lab = window._lab
    lab.session.add_film(str(numbered_video))
    whole = next(each for each in lab.findChildren(QAbstractButton) if each.text() == "Whole Film")
    assert not whole.isEnabled() and "shown already" in whole.toolTip()
