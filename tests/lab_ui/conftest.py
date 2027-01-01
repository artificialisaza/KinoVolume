import numpy as np
import pytest
from PySide6.QtCore import Qt

from tests.conftest import wait
from tests.lab.conftest import write_film

SIZE = 160, 90
_SHADES = (40, 200, 90, 240)


def scenes(frames, length, size=SIZE):
    """Pictures with a cut every *length* frames and a white square that moves right."""
    pictures = np.zeros((frames, size[1], size[0], 3), np.uint8)
    for index, picture in enumerate(pictures):
        picture[:] = _SHADES[index // length % len(_SHADES)]
        picture[:, :, index // length % 3] //= 2
        left = index % length * 2
        picture[40:60, left:left + 10] = 255
    return pictures


@pytest.fixture(autouse=True)
def no_key_stays_held():
    """Qt remembers the keys that came with the last simulated event, for the next test too."""
    yield
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
    if QApplication.instance() is not None and QApplication.keyboardModifiers():
        QTest.mouseMove(widget := QWidget())
        QTest.mouseClick(widget, Qt.LeftButton, Qt.NoModifier)


@pytest.fixture(scope="session")
def film_files(tmp_path_factory):
    """Two films: 120 frames at 25 fps in four shots, 60 frames at 10 fps in two."""
    folder = tmp_path_factory.mktemp("films")
    return (write_film(folder / "first.mp4", scenes(120, 30)),
            write_film(folder / "second.mp4", scenes(60, 30, (128, 96)), 10))


@pytest.fixture
def session(film_files):
    from ui.lab.session import LabSession
    session = LabSession()
    session.notes = []
    session.message.connect(session.notes.append)
    session.add_film(film_files[0])
    yield session
    session.close()


def settle(session, timeout=20.0):
    """Let the work in the background end."""
    wait(lambda: not session.is_analysing() and not session._calculate.isActive(), timeout)


def with_shots(session, length=30):
    """Shots of equal length for the film that is shown."""
    from lab.model import Shot
    count = session.source.frame_count
    session.history.add(*[Shot(source=session.source_id, start=start, end=start + length)
                          for start in range(0, count, length)], text="Shots")
    return session.project.in_source("shots", session.source_id)
