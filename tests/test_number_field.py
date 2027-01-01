"""Numbers look the same in fields and in texts, whatever the computer is set to."""

import pytest
from PySide6.QtCore import QLocale, Qt
from PySide6.QtTest import QTest

from ui.widgets.number_field import NumberField


@pytest.fixture
def colombian():
    before = QLocale()
    QLocale.setDefault(QLocale("es_CO"))
    yield
    QLocale.setDefault(before)


@pytest.mark.parametrize("typed", ["2.5", "2,5"])
def test_a_point_is_shown_and_a_comma_understood(qapp, colombian, typed):
    field = NumberField()
    field.setRange(0, 100)
    field.setDecimals(1)
    field.setSuffix(" s")
    field.setValue(7.5)
    assert field.text() == "7.5 s"
    field.selectAll()
    QTest.keyClicks(field, typed)
    QTest.keyClick(field, Qt.Key_Return)
    assert field.value() == 2.5 and field.text() == "2.5 s"
