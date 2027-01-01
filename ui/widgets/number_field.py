"""A field for a number with decimals."""

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDoubleSpinBox


class NumberField(QDoubleSpinBox):
    """Shows a point, as all texts of the program do; a comma is understood as well."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))

    def validate(self, text, position):
        return super().validate(text.replace(",", "."), position)
