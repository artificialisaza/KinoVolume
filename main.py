import logging
import os
import sys

from PIL import Image
from PySide6.QtCore import QLibraryInfo, QLocale, QTimer, QTranslator
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from utils import crash_log, fonts, language, preferences, restart

# A whole film in one picture can have more pixels than Pillow takes for an attack, and the only
# pictures that are opened here are results.
Image.MAX_IMAGE_PIXELS = None


def _configure_opengl():
    """Request a hardware-accelerated OpenGL context before QApplication is created.

    On macOS, Qt 6 defaults to OpenGL 4.1 Core Profile, but VTK may still fall
    back to software rendering if the surface format isn't set explicitly.
    Setting this *before* ``QApplication()`` ensures every QWindow (including
    the VTK render window inside ``QtInteractor``) inherits a hardware-accelerated
    context.
    """
    fmt = QSurfaceFormat()
    fmt.setVersion(4, 1)  # OpenGL 4.1 Core — the maximum on macOS
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setSamples(4)  # 4× MSAA for smoother edges
    fmt.setSwapBehavior(QSurfaceFormat.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(fmt)


def _choose_language():
    """Before any window is imported: many texts are made while their module loads."""
    chosen = os.environ.get("KINOVOLUME_LANGUAGE") or preferences.get(language.SETTING)
    computer = language.know_computer((*QLocale.system().uiLanguages(), QLocale().name()))
    language.use(language.best(chosen, computer))


def _translate_qt(app):
    """The buttons that Qt writes itself, such as "Cancel"."""
    translator = QTranslator(app)
    if translator.load(f"qtbase_{language.language()}",
                       QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)


def main():
    # First, so that a failure while the interface loads is recorded too.
    crash_log.install()
    fonts.keep_the_list()
    _choose_language()
    from ui import appearance
    from ui.garbage import GarbageCollector
    from ui.main_window import MainWindow

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    _configure_opengl()
    app = QApplication(sys.argv)
    appearance.dress(app)
    _translate_qt(app)
    GarbageCollector(app)
    window = MainWindow()
    window.show()
    QTimer.singleShot(0, lambda: window.session_desk.begin(restart.GO_ON in sys.argv))
    ended = app.exec()
    if window.preferences_desk.restart_wanted:
        restart.start_again(go_on=window.session_desk.remembered)
    sys.exit(ended)


if __name__ == "__main__":
    main()
