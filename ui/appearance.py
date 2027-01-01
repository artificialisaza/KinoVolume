"""The same look on every computer: how the controls are drawn and which colours they begin with.

The stylesheet (``resources/styles/theme.qss``) colours nearly everything.  What it doesn't name is
drawn by Qt in the style of the computer: macOS leaves air around some controls and not around
others, so the edges of a column don't meet, and a light desktop gives light patches.  The tests
and the pictures of the guide are made without a desktop, where Qt uses "Fusion"; the program now
uses it too.  What the system shows itself (opening a file, the menu bar) stays as it is.
"""

from PySide6.QtGui import QColor, QPalette

STYLE = "Fusion"

_COLOURS = {  # those of the stylesheet
    QPalette.Window: "#1e1e1e", QPalette.WindowText: "#e0e0e0",
    QPalette.Base: "#1e1e1e", QPalette.AlternateBase: "#262626", QPalette.Text: "#e0e0e0",
    QPalette.Button: "#333333", QPalette.ButtonText: "#e0e0e0", QPalette.BrightText: "#ffffff",
    QPalette.ToolTipBase: "#333333", QPalette.ToolTipText: "#e0e0e0",
    QPalette.PlaceholderText: "#999999",
    QPalette.Highlight: "#703030", QPalette.HighlightedText: "#ffffff",
}
_UNUSABLE = "#666666"


def dress(app):
    """Before the first window."""
    app.setStyle(STYLE)
    palette = app.palette()
    for role, colour in _COLOURS.items():
        palette.setColor(role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(_UNUSABLE))
    app.setPalette(palette)
