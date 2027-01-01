"""The program looks the same on every computer."""

import os
import re

from PySide6.QtGui import QPalette

from ui import appearance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _theme():
    with open(os.path.join(ROOT, "resources", "styles", "theme.qss"), encoding="utf-8") as file:
        return file.read()


def test_the_style_of_the_computer_is_not_used(qapp):
    assert qapp.style().name() == appearance.STYLE.lower()


def test_a_light_desktop_leaves_no_light_patches(qapp):
    palette = qapp.palette()
    for ground, text in ((QPalette.Window, QPalette.WindowText), (QPalette.Base, QPalette.Text),
                         (QPalette.Button, QPalette.ButtonText),
                         (QPalette.ToolTipBase, QPalette.ToolTipText)):
        assert palette.color(ground).lightness() < 80 < 180 < palette.color(text).lightness()


def test_no_colour_that_the_theme_does_not_have():
    theme = {colour.lower() for colour in re.findall(r"#[0-9a-fA-F]{6}", _theme())}
    used = {*appearance._COLOURS.values(), appearance._UNUSABLE}
    assert used <= theme


def test_the_program_dresses_before_its_first_window():
    with open(os.path.join(ROOT, "main.py"), encoding="utf-8") as file:
        source = file.read()
    assert source.index("appearance.dress(app)") < source.index("window = MainWindow()")
