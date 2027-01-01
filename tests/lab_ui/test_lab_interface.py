"""The window of the Lab: what its bar and menus answer, and the way for somebody new."""

import json
import os
import subprocess
import sys
from collections import defaultdict

import pytest
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

from lab import coding
from lab.model import Annotation
from tests.conftest import run_interface, wait
from tests.lab_ui.conftest import settle, with_shots
from tests.test_fits import ROOT, cut_off
from ui.commands import ANALYSE, FROM_LAB, LAB_HELP, PAGES

_RUN = """
import os, sys, tempfile
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, {root!r})
import tests.lab_ui.test_lab_interface as interface
interface.report()
"""


@pytest.fixture
def lab(qapp):
    from ui.lab.workspace import LabWorkspace
    lab = LabWorkspace()
    lab.resize(1280, 860)
    lab.show()
    lab.activateWindow()
    run_interface(0.05)
    yield lab
    lab.session.close()
    lab.shut()
    lab.close()


@pytest.fixture
def filled(lab, film_files):
    lab.session.add_film(film_files[0])
    settle(lab.session)
    run_interface(0.05)
    return lab


def button(top, text):
    """The visible button with this text."""
    return next(each for each in top.findChildren(QAbstractButton)
                if each.isVisible() and each.text() == text)


def same_words(top):
    """The texts that stand on more than one visible button."""
    seen = defaultdict(list)
    for each in top.findChildren(QAbstractButton):
        if each.isVisible() and each.text() and not each.visibleRegion().isEmpty():
            seen[each.text()].append(each)
    return {text for text, buttons in seen.items() if len(buttons) > 1}


# -- what the menus ask ---------------------------------------------------------------------

def test_every_command_of_the_lab_has_an_answer(filled):
    names = [command.name for command in (*ANALYSE, *FROM_LAB, *LAB_HELP)]
    names += [command.name for _, command in PAGES]
    names += ["new", "open", "save", "save_as", "undo", "redo", "add_film", "import",
              "left", "tables", "right"]
    assert set(names) <= set(filled._works())
    for name in names:
        assert filled.can(name) is not bool(filled.why_not(name))


def test_what_cannot_be_done_says_what_it_needs(lab):
    for name in ("analyse", "find", "export_tables", "export_view", "undo"):
        assert not lab.can(name) and lab.why_not(name)
    lab.do("export_tables")
    assert lab._words.text() == lab.why_not("export_tables")


def test_a_page_and_a_panel_can_be_asked_for_by_name(filled):
    heard = []
    filled.stands_changed.connect(lambda: heard.append(filled.is_on("films")))
    for number, command in PAGES:
        filled.do(command.name)
        assert filled.pages.currentIndex() == number and filled.is_on(command.name)
        assert filled.bar.pages.button(number).isChecked()
        run_interface(0.1)
    assert True in heard
    filled.do("one_film")
    was = filled.is_on("tables")
    filled.do("tables")
    assert filled.is_on("tables") is not was
    assert filled.tables.isVisible() is not was


# -- the tools ------------------------------------------------------------------------------

def test_the_menu_shows_the_tool_however_it_was_taken(filled):
    page = filled.page
    page.tools.take("line")
    assert page.tool_button.text() == "Line" and page.tool_button.isChecked()
    assert "Escape" in page.hint.text()
    page._takes["region"].trigger()
    assert page.tools.current.name == "region" and page.tool_button.text() == "Region"
    page.tools.take("select")
    assert page.tool_button.text() == "Select" and not page.tool_button.isChecked()


# -- the panels of each page ------------------------------------------------------------------

def test_each_page_keeps_its_own_panels(filled):
    assert filled.is_on("left") and filled.is_on("tables")
    filled.show_page(3)
    assert not filled.is_on("left") and not filled.is_on("right")
    filled.do("right")
    filled.show_page(0)
    filled.do("left")
    filled.show_page(3)
    assert filled.is_on("right")
    filled.show_page(0)
    assert not filled.is_on("left")


def test_the_panels_of_an_older_project_are_on_every_page(filled, tmp_path):
    state = filled.state()
    assert set(state["page_panels"]) <= {"one_film", "films", "sections", "pictures", "charts"}
    del state["page_panels"]
    state["panels"] = {"left": True, "tables": False, "right": False}
    filled._restore(state)
    for number, _ in PAGES:
        filled.show_page(number)
        assert [filled.is_on(name) for name in ("left", "tables", "right")] == [True, False, False]


def test_a_low_window_leaves_the_tables_closed_until_somebody_opens_them(filled):
    filled.resize(1100, 650)
    assert not filled.is_on("tables")
    filled.resize(1280, 760)            # the Lab in a window of 1280 x 860
    assert filled.is_on("tables")
    filled.resize(1100, 650)
    filled.do("tables")
    filled.show_page(1)
    filled.show_page(0)
    assert filled.is_on("tables")


def test_the_volume_shows_all_its_buttons_in_a_low_window(filled):
    filled.resize(1100, 665)
    filled.do("tables")
    run_interface(0.1)
    assert filled.is_on("tables")
    volume = filled.page.volume
    bar = volume.save.parentWidget()
    assert volume.save.geometry().bottom() < bar.height()
    assert bar.geometry().bottom() < volume.height()


def test_a_grey_button_says_what_it_needs(filled):
    marked = filled.page.stretch.marked
    usual = "Show only what is between"
    assert not marked.isEnabled() and marked.toolTip().startswith("Mark a beginning")
    filled.session.set_marks((10, 40))
    run_interface(0.05)
    assert marked.isEnabled() and marked.toolTip().startswith(usual)


# -- the first minutes --------------------------------------------------------------------------

def test_an_empty_lab_shows_three_steps_and_asks_for_a_film(lab, film_files, monkeypatch):
    assert lab.welcome.isVisible() and lab.next_step.isHidden()
    monkeypatch.setattr(lab.films, "add", lambda: lab.session.add_film(film_files[0]))
    lab.welcome.add.click()
    run_interface(0.05)
    assert not lab.welcome.isVisible() and lab.page.isVisible()
    assert lab.next_step.isVisible() and "Analyse" in lab.next_step.button.text()


def test_the_next_step_changes_with_the_work_and_then_goes(filled, monkeypatch):
    with_shots(filled.session)
    run_interface(0.05)
    asked = []
    monkeypatch.setattr(filled.tracks, "add_word", lambda: asked.append("word"))
    filled.next_step.button.click()
    assert asked == ["word"]
    filled.tracks.add_starter()
    run_interface(0.05)
    assert filled.next_step.isHidden() == bool(filled.session.project.annotations)


def test_a_film_that_nobody_analysed_gets_no_tick_for_another_film(filled):
    from ui.lab.welcome import NextStep
    with_shots(filled.session)
    line = NextStep()
    line.renew("one_film", filled.session.project, filled.session.source_id)
    assert line.button.text() == "Add a First Word"
    line.renew("one_film", filled.session.project, "another")
    assert line.button.text() == "Analyse the Film"


def test_each_new_film_offers_its_analysis(filled, film_files):
    session, line = filled.session, filled.next_step
    with_shots(session)
    track = coding.add_track(session.history, "Places")
    word = coding.add_category(session.history, track.id, "Street")
    session.history.add(Annotation(source=session.source_id, track=track.id, category=word.id,
                                   start=0, end=30), text="A word")
    run_interface(0.05)
    assert line.isHidden()                          # there are shots and words
    session.add_film(film_files[1])
    run_interface(0.05)
    assert line.isVisible() and line.button.text() == "Analyse the Film"
    filled.show_page(3)
    run_interface(0.05)
    assert line.isHidden()                          # charts have the shots of the other film
    filled.show_page(0)
    run_interface(0.05)
    line.button.click()
    run_interface(0.05)
    assert line.isHidden()                          # it happens now, and then there are shots
    wait(lambda: not session.is_analysing())
    run_interface(0.05)
    assert session.project.in_source("shots", session.source_id) and line.isHidden()


def test_the_line_of_steps_stays_closed(filled):
    close = next(each for each in filled.next_step.findChildren(QAbstractButton)
                 if each.accessibleName() == "Close this line")
    close.click()
    assert filled.next_step.isHidden()
    with_shots(filled.session)
    run_interface(0.05)
    assert filled.next_step.isHidden()
    from ui.lab.welcome import NextStep
    fresh = NextStep()
    fresh.renew("one_film", filled.session.project)
    assert fresh.isHidden()


def test_a_page_that_lacks_something_says_so(filled):
    for name in ("films", "sections", "charts"):
        filled.do(name)
        assert filled.next_step.isVisible(), name
        assert filled.next_step.button.isEnabled()
        assert any(each.text() for each in filled.next_step.findChildren(QLabel))


def test_the_walk_points_at_what_is_visible_and_gives_everything_back(filled):
    filled.show_page(3)
    before = filled.places()
    filled.do("lab_steps")
    assert filled.tour.is_running() and filled.tour.strip.isVisible()
    for number, step in enumerate(filled.tour.steps):
        run_interface(0.02)
        assert filled.tour.number == number
        assert step.where().isVisible(), step.title
        assert filled.next_step.isHidden()
        filled.tour.strip.next_button.click()
    assert not filled.tour.is_running() and not filled.tour.strip.isVisible()
    assert filled.places() == before


# -- words ----------------------------------------------------------------------------------------

def test_no_two_buttons_have_the_same_word(filled):
    with_shots(filled.session)
    filled.tracks.add_starter()
    for number, command in PAGES:
        filled.show_page(number)
        for name in ("left", "tables", "right"):
            if not filled.is_on(name):
                filled.do(name)
        run_interface(0.05)
        assert not same_words(filled), command.text


def report():
    """What a small window lacks in Spanish, as JSON.  Runs in a process of its own."""
    app = QApplication([])
    app.setStyleSheet((ROOT / "resources/styles/theme.qss").read_text(encoding="utf-8"))
    from ui.lab.workspace import LabWorkspace
    from ui.tour import example_film
    lab, found = LabWorkspace(), {}
    lab.resize(1100, 750)
    lab.show()

    def look(name):
        for _ in range(6):
            app.processEvents()
        if texts := cut_off(lab):
            found[name] = texts

    look("empty")
    lab.session.add_film(example_film())
    for number, command in PAGES:
        lab.show_page(number)
        look(command.name)
    lab.show_around()
    for number in range(len(lab.tour.steps)):
        lab.tour.go(number)
        look(f"walk {number + 1}")
    print(json.dumps({"cut": found, "size": [lab.width(), lab.height()],
                      "least": [lab.minimumSizeHint().width(), lab.minimumSizeHint().height()]}))
    sys.stdout.flush()
    os._exit(0)


def test_a_small_window_has_room_for_the_spanish_words():
    done = subprocess.run([sys.executable, "-B", "-c", _RUN.format(root=str(ROOT))],
                          capture_output=True, text=True, timeout=120, cwd=ROOT,
                          env={**os.environ, "KINOVOLUME_LANGUAGE": "es"})
    assert done.returncode == 0, done.stderr[-2000:]
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert not seen["cut"]
    assert seen["size"] == [1100, 750]
    assert seen["least"][0] <= 1100 and seen["least"][1] <= 750
