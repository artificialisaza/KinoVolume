"""The interface speaks Spanish too, and only what is shown is translated."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QMenu, QTabBar,
)

from scripts import check_language
from ui.widgets.choice import Choice
from utils import language
from utils.language import counted, tr
from utils.settings import load_setting

ROOT = Path(__file__).resolve().parent.parent
CODES = sorted(path.stem for path in (ROOT / "resources/language").glob("*.json"))


def words(code):
    return json.loads((ROOT / f"resources/language/{code}.json").read_text(encoding="utf-8"))


@pytest.fixture
def speak():
    """Another language for one test."""
    before = language.language()
    yield language.use
    language.use(before)


# -- the module -----------------------------------------------------------------------------


def test_english_is_the_text_itself(speak):
    speak("en")
    assert tr("Saved {name}", name="a.png") == "Saved a.png"
    assert tr("{100 %}") == "{100 %}"               # no values: nothing is put in
    assert counted(1, "{n} film", "{n} films") == "1 film"
    assert counted(0, "{n} film", "{n} films") == "0 films"


def test_spanish_has_its_own_order_and_senses(speak):
    speak("es")
    assert tr("Generate") == "Generar"
    assert tr("shot") != tr("Sections") and tr("shot", sense="value") == "plano"
    assert not language.missing
    assert tr("Never written {n}", n=3) == "Never written 3"
    assert language.missing == {"Never written {n}"}


def test_thousands_are_no_decimals_in_spanish(speak):
    speak("es")
    made = tr("{n:,} of {total:,} frames, {speed:.1f}", n=1234, total=20000, speed=1.5)
    assert "," not in made.replace(", 1.5", "") and "1.5" in made
    speak("en")
    assert "1,234" in tr("{n:,} of {total:,}", n=1234, total=20000)


def test_a_language_that_is_not_there_is_english(speak):
    speak("xx")
    assert language.language() == "en" and tr("Generate") == "Generate"


@pytest.mark.parametrize("chosen, computer, spoken", (
    ("", ("es-419", "en-CO"), "es"), ("en", ("es-419",), "en"), ("es", (), "es"),
    ("", ("fr-FR", "es-ES"), "es"), ("", ("ja-JP",), "en"),
    (None, ("es-ES",), "en"), ("nonsense", ("es-ES",), "en")))
def test_the_choice_counts_and_the_computer_only_if_it_was_chosen(chosen, computer, spoken):
    assert language.best(chosen, computer) == spoken


# -- the words ------------------------------------------------------------------------------


@pytest.mark.parametrize("code", CODES)
def test_every_text_has_a_translation(code):
    missing, unused, wrong = check_language.differences(code)
    assert not missing and not unused and not wrong


@pytest.mark.parametrize("code", CODES)
def test_two_names_in_a_list_are_never_the_same(code):
    spoken = words(code)
    for place, names in check_language.lists().items():
        shown = {}
        for name in names:
            if place == "columns" or place.endswith("import"):
                continue                            # headings and column names may repeat
            shown.setdefault(spoken.get(name, name), set()).add(name)
        assert not {text: found for text, found in shown.items() if len(found) > 1}, place


@pytest.mark.parametrize("code", CODES)
def test_what_a_text_names_is_called_so_in_the_app(code):
    """“Save Result” in a sentence is what the button says."""
    spoken = words(code)
    shown = {text.rstrip(".… ▾:").casefold() for text in spoken.values()}
    shown |= {"captures", "read me.txt", "pictures.csv"}
    shown |= {"backup", "hacia atrás", "promedio ± desviación", "z", "cielo con primer plano",
              "primer plano con cielo", "no anotado", "no aparece",
              "sonoridad integrada", "i"}                              # examples, no names
    lost = {}
    for key, text in spoken.items():
        named = re.findall(r"“([^”{]+)”", key)
        for name in re.findall(r"“([^”{]+)”", text) if named else ():
            plain = name.rstrip(".,… ").casefold()
            if plain not in shown and not any(
                    label.startswith((plain + " (", plain + ":")) for label in shown):
                lost[name] = text[:60]
    assert not lost


_NAMES = """
import sys
sys.path.insert(0, {root!r})
from utils import language
language.use("es")
from lab import figures, tables, wording
from lab.sound import MEASURES
from models import presets, recipe
from utils.captures import FOLDER
names = [*tables.OBSERVATIONS, *tables.SHOTS, *MEASURES, *recipe.FIELDS, FOLDER]
names += [name for made in presets.BUILT_IN.values() for name in made]
names += [str(look["map"]) for look in figures._LOOKS.values()]
spanish = {{word for text, word in language._words.items() if word != text}}
odd = [name for name in names if not name.isascii() or name in spanish]
assert not odd, odd
assert wording.unit_name("frames") == "fotogramas"
"""


def test_names_in_files_stay_english(speak):
    """What programs read is the same on every computer."""
    from lab import package
    from lab.model import LabProject
    speak("es")
    assert package._unit(LabProject(), "shot") == "shot"
    assert package.unit_title(LabProject(), "shot") == "plano"
    seen = subprocess.run([sys.executable, "-B", "-c", _NAMES.format(root=str(ROOT))],
                          capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert seen.returncode == 0, seen.stderr[-2000:]


# -- lists of names -------------------------------------------------------------------------


def test_a_list_shows_spanish_and_speaks_english(qapp, speak):
    speak("es")
    heard = []
    box = Choice(["Cuboid", "Rings"])
    box.name_changed.connect(heard.append)
    box.addItem("Cylinder", 7)
    box.setCurrentText("Rings")
    assert heard == ["Rings"] and box.currentText() == "Rings"
    assert QComboBox.currentText(box) == "Anillos"
    assert [box.itemText(row) for row in range(3)] == ["Cuboid", "Rings", "Cylinder"]
    assert box.findText("Cylinder") == 2 and box.itemData(2) == 7
    box.setCurrentText("Anillos")                   # a shown text is no name
    assert box.currentText() == "Rings"


# -- the windows ----------------------------------------------------------------------------


_SEEN = """
import os, sys
sys.path.insert(0, {root!r})
from utils import language
language.use({code!r})
import tests.test_language as seen
seen.report()
"""


def report():
    """Run in a process of its own: many texts are made while the modules load."""
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from tests.conftest import FakeInteractor
    from ui.main_window import MainWindow
    from ui.preview import preview_3d
    preview_3d.QtInteractor = FakeInteractor
    window = MainWindow()
    window.show()
    view = preview_3d.Preview3D()
    found = texts_of(view)
    for kind in window.mode_selector.tiles:
        window.mode_selector.choose(kind)
        app.processEvents()
        found |= texts_of(window)
    window.show_lab()
    for page in range(5):
        window._lab.show_page(page)
        app.processEvents()
        found |= texts_of(window)
    window._lab.ask_about_changes = lambda: "discard"
    print(json.dumps({"found": sorted(found), "missing": sorted(language.missing)}))
    sys.stdout.flush()
    import os
    os._exit(0)


def texts_of(window):
    """Everything that a window says, also in tooltips and menus."""
    found = set()
    for widget in window.findChildren(object):
        if isinstance(widget, (QLabel, QAbstractButton, QAction)):
            found.add(widget.text())
        if isinstance(widget, (QGroupBox, QMenu)):
            found.add(widget.title())
        if isinstance(widget, QLineEdit):
            found.add(widget.placeholderText())
        if isinstance(widget, QComboBox):
            found |= {QComboBox.itemText(widget, row) for row in range(widget.count())}
        if isinstance(widget, QTabBar):
            found |= {widget.tabText(row) for row in range(widget.count())}
        for ask in ("toolTip", "accessibleName", "statusTip"):
            if hasattr(widget, ask):
                found.add(getattr(widget, ask)())
    return found


def windows_in(code):
    done = subprocess.run([sys.executable, "-B", "-c", _SEEN.format(root=str(ROOT), code=code)],
                          capture_output=True, text=True, timeout=120, cwd=ROOT,
                          env={**os.environ, "KINOVOLUME_LANGUAGE": code})
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


#: what stays as it is in every language
_AS_IT_IS = re.compile(
    r"English|Español|Language · Idioma|KinoVolume|PNG|TIFF|glTF/GLB|OBJ \(Wavefront\)"
    r"|(PNG|TIFF)( · (GLB|OBJ))? · .+|→ .+/"        # kinds of file, and names of folders
    r"|Scroll (Left|Right)")                        # the last are Qt's, which has its own words


def test_no_text_was_forgotten():
    """In the marked language each text is in brackets; what isn't was never translated."""
    seen = windows_in(language.MARK)
    bare = {text for text in seen["found"] if "⟦" not in text}
    bare = {text for text in bare if re.search(r"[A-Za-z]{2}", re.sub(r"<[^>]+>", "", text))}
    assert not {text for text in bare if not _AS_IT_IS.fullmatch(text.strip())}


@pytest.mark.parametrize("code", CODES)
def test_the_windows_open_without_a_missing_text(code):
    seen = windows_in(code)
    assert not seen["missing"]
    assert "Generar" in seen["found"] and "Generate" not in seen["found"]


# -- choosing -------------------------------------------------------------------------------


def test_the_language_is_chosen_in_the_help_menu(qapp, isolated_user_files):
    from ui.main_window import MainWindow
    language.know_computer(("es-CO",))
    window = MainWindow()
    asked = []
    window.preferences_desk.ask_to_restart = lambda code: asked.append(code)    # "Later"
    menu = next(menu for menu in window.findChildren(QMenu) if "Idioma" in menu.title())
    english, spanish, computer = menu.actions()
    assert english.isChecked() and [english.text(), spanish.text()] == ["English", "Español"]
    spanish.trigger()
    assert load_setting(language.SETTING) == "es" and asked == ["es"]
    assert not window.preferences_desk.restart_wanted
    english.trigger()                   # what is spoken already: nothing to ask
    assert load_setting(language.SETTING) == "en" and asked == ["es"]
    computer.trigger()
    assert load_setting(language.SETTING) == "" and computer.isChecked() and asked == ["es"] * 2
    window.close()
    language.know_computer(())


def test_the_app_starts_in_english_and_then_in_the_chosen_language(monkeypatch, speak):
    import main
    monkeypatch.delenv("KINOVOLUME_LANGUAGE", raising=False)
    from utils.settings import save_setting
    monkeypatch.setattr(main.QLocale, "uiLanguages", lambda self: ["es-CO"], raising=False)
    main._choose_language()
    assert language.language() == "en"                      # a Spanish computer, nothing chosen
    save_setting(language.SETTING, "es")
    main._choose_language()
    assert language.language() == "es"
    save_setting(language.SETTING, "en")
    main._choose_language()
    assert language.language() == "en"
    monkeypatch.setenv("KINOVOLUME_LANGUAGE", "es")         # for this one time
    main._choose_language()
    assert language.language() == "es" and load_setting(language.SETTING) == "en"


def test_the_built_app_has_the_words():
    spec = (ROOT / "macos.spec").read_text(encoding="utf-8")
    assert "resources/language" in spec and "'es'" in spec
