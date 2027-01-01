"""No text is cut off, in any language: a translation is often a third longer than the English.

Each language runs in a process of its own, because many texts are made while modules load.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QWidget,
)

ROOT = Path(__file__).resolve().parents[1]
SIZE = 1280, 860                    # a small notebook
_ARROW = 24                         # beside the text of a list or of a box for numbers

_RUN = """
import os, sys, tempfile
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, {root!r})
from utils import language
language.use({code!r})
import tests.test_fits as fits
fits.report()
"""


def cut_off(top):
    """The texts in the window *top* that have less room than they need."""
    found = []
    for widget in top.findChildren(QWidget):
        if not widget.isVisible() or widget.visibleRegion().isEmpty():
            continue
        if isinstance(widget, (QComboBox, QAbstractSpinBox, QAbstractButton)):
            high, room = widget.minimumSizeHint().height(), widget.parentWidget().rect()
            if isinstance(widget, QComboBox):       # the list beside a player is a low one
                high = widget.fontMetrics().height() + 8
            name = widget.accessibleName() or widget.objectName() or type(widget).__name__
            if widget.height() < high - 1:
                found.append(f"{name} ({widget.height()} of {high} high)")
            if not (room.top() <= widget.y() and widget.geometry().bottom() <= room.bottom()):
                found.append(f"{name} (reaches out of its row)")
        if isinstance(widget, (QComboBox, QAbstractSpinBox)):
            text = (QComboBox.currentText(widget) if isinstance(widget, QComboBox)
                    else widget.text())
            need = widget.fontMetrics().horizontalAdvance(text) + _ARROW if text else 0
        elif isinstance(widget, QAbstractButton) or (
                type(widget).__name__ != "ShortLabel" and isinstance(widget, QLabel)
                and not widget.wordWrap()):
            text = widget.text()
            need = widget.sizeHint().width() if text else 0
        elif isinstance(widget, QLabel) and widget.wordWrap() and widget.text():
            need = widget.heightForWidth(widget.width())
            if widget.height() < need - 1:
                found.append(f"{widget.text()} ({widget.height()} of {need} high)")
            continue
        else:
            continue
        if widget.width() < need - 1:
            found.append(f"{text} ({widget.width()} of {need})")
    return found


def report():
    app = QApplication([])
    from ui.appearance import dress
    dress(app)
    app.setStyleSheet((ROOT / "resources/styles/theme.qss").read_text(encoding="utf-8"))
    from ui.lab.export_dialog import CHARTS, PACKAGE, TABLES
    from ui.main_window import MainWindow
    from ui.tour import example_film
    from ui.widgets.section import Section
    from utils.language import tr
    window, found = MainWindow(), {}
    window.resize(*SIZE)
    window.show()

    def settle():
        for _ in range(5):
            app.processEvents()

    def look(name):
        settle()
        texts = cut_off(window)
        if texts:
            found[name] = texts

    look("start")
    window.video_panel.open_path(example_film())
    stack, gaps = window.mode_controls_stack, {}
    for section in window.sidebar_widget.findChildren(Section):
        section.set_open(True)
    for mode in (*window.mode_selector.tiles, "cuboid_void"):
        window.mode_selector.choose(mode)
        look(mode)
        page = stack.currentWidget()
        lists = [box for box in page.findChildren(QComboBox) if box.isVisible()]
        for box in lists:
            before = box.currentIndex()
            for row in range(box.count()):
                box.setCurrentIndex(row)
                for tick in page.findChildren(QCheckBox):
                    if tick.isVisible():
                        tick.setChecked(True)
                look(f"{mode}, {QComboBox.itemText(box, row)}")
                wide = window.sidebar_widget.minimumSizeHint().width()
                if wide > window._sidebar_scroll.viewport().width():
                    found.setdefault("wider than the sidebar", []).append(f"{mode}, {row}")
            box.setCurrentIndex(before)
        settle()
        above, below = window.mode_selector.geometry(), window.export_controls.geometry()
        gaps[mode] = below.top() - above.bottom() - page.sizeHint().height()
    for button, number in ((window._btn_results, 88), (window.queue_desk.button, None)):
        if number:
            button.save_all_btn.setText(tr("Save All ({waiting})", waiting=number))
            button.discard_all_btn.setText(
                tr("Move All Unsaved to Trash ({waiting})", waiting=number))
        button.open()
        settle()
        if texts := cut_off(button.popup):
            found[type(button).__name__] = texts
        button.popup.hide()
    window.show_lab()
    for number, name in enumerate(("One Film", "Films", "Sections", "Charts", "Pictures")):
        window._lab.show_page(number)
        look(f"Lab, {name}")
    lab = window._lab
    lab.ask_about_changes = lambda: "discard"

    def ask(name, question, *given):
        """Look at the window that *question* opens and waits for."""
        def seen():
            for asked in app.topLevelWidgets():
                if isinstance(asked, QDialog) and asked.isVisible():
                    settle()
                    if texts := cut_off(asked):
                        found[name] = texts
                    dialogs.append(name)
                    asked.reject()
        QTimer.singleShot(400, seen)
        question(*given)
        while name not in dialogs:                      # some don't wait for the answer
            app.processEvents()

    dialogs = []
    lab.session.show_film(lab.session.add_film(example_film()))
    for kind in (CHARTS, TABLES, PACKAGE):
        ask(f"Lab export {kind}", lab.export, kind)
    ask("many films", window.queue_desk.ask_for_films)
    print(json.dumps({"cut": found, "dialogs": dialogs, "gaps": gaps, "width": window.width(),
                      "lab": window._lab.minimumSizeHint().width()}))
    sys.stdout.flush()
    os._exit(0)


@pytest.mark.parametrize("code", ["en", "es"])
def test_every_text_has_its_room(code):
    done = subprocess.run([sys.executable, "-B", "-c", _RUN.format(root=str(ROOT), code=code)],
                          capture_output=True, text=True, timeout=180, cwd=ROOT)
    assert done.returncode == 0, done.stderr[-2000:]
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert not seen["cut"] and len(seen["dialogs"]) == 4
    assert max(seen["gaps"].values()) < 40, seen["gaps"]      # nothing but the usual space
    assert seen["lab"] <= SIZE[0] and seen["width"] == SIZE[0]
