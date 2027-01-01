"""Draws the small pictures that the style sheet needs as files: a tick, arrows.

    QT_QPA_PLATFORM=offscreen .venv/bin/python -B scripts/theme_icons.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from ui.icons import picture  # noqa: E402

#: file -> icon, size in points, colour, width of its lines
WANTED = {"tick": ("check", 14, "#ffffff", 3.2), "tick-off": ("check", 14, "#707070", 3.2),
          "chevron": ("down", 12, "#a8a8a8", 2.4), "chevron-off": ("down", 12, "#5c5c5c", 2.4)}


def main():
    app = QApplication.instance() or QApplication([])
    for file, (name, size, color, width) in WANTED.items():
        for scale, ending in ((1, ""), (2, "@2x")):
            picture(name, size, color, width, scale).save(
                os.path.join(ROOT, "resources", "icons", f"{file}{ending}.png"))
    app.quit()


if __name__ == "__main__":
    main()
