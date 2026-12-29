"""Asking a program for speech, faces and the like, and checking what it found."""

from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtWidgets import QPushButton

from lab import on_screen, speech_music
from processing import models
from processing.sound_reader import NoSound
from tests.lab_ui.conftest import settle, with_shots
from tests.lab_ui.test_workspace import lab, make  # noqa: F401
from ui.lab import find_dialog


@pytest.fixture
def asked(lab, monkeypatch):  # noqa: F811
    """The Lab, with a stand-in that finds speech at the beginning and at the end."""
    lab.asked = []

    def look(path, source, cache, progress):
        lab.asked.append(source.id)
        if source.fps == 10:
            raise NoSound("This film has no sound")
        progress(1, 2)
        scores = np.zeros((round(source.frame_count / float(source.fps) / speech_music.STEP), 2),
                          np.float32)
        scores[0:3, 0] = scores[7:10, 0] = 0.4
        return scores

    def see(path, source, cache, progress):
        """A large face from the first picture to the last."""
        lab.seen.append(source.id)
        return np.array([on_screen.row(frame, [(0.9, 0.5)], [])
                         for frame in range(2, source.frame_count, 5)])
    lab.seen = []
    sound, people, things = find_dialog.FINDERS
    monkeypatch.setattr(find_dialog, "FINDERS", (
        replace(sound, look=look, cache=lambda path: None),
        replace(people, look=see, cache=lambda path: None), things))
    yield lab
    if lab.dialog is not None:
        lab.dialog.reject()     # an open question holds back what later tests wait for


def tick(dialog, *names):
    for name, box in dialog.boxes.items():
        box.setChecked(name in names)


def button(lab, text):  # noqa: F811
    return next(entry for entry in lab.inspector.widget().findChildren(QPushButton)
                if entry.text() == text)


def test_the_menu_asks_first(asked):
    names = [action.text() for action in asked._analyse_menu.actions()]
    assert "Find automatically…" in names
    asked.ask_find()
    assert asked.dialog.find.isEnabled() and not asked.asked
    words = asked.dialog.words.text()
    assert "huggingface.co (16.1 MB)" in words and "Nothing of the film leaves" in words
    tick(asked.dialog)
    assert not asked.dialog.find.isEnabled()
    asked.dialog.reject()
    assert asked.dialog is None and not asked.asked


def test_without_a_film_there_is_nothing_to_ask(make):  # noqa: F811
    lab = make()  # noqa: F811
    lab.ask_find()
    assert lab.dialog is None


def test_what_is_found_can_be_checked(asked):
    session, said = asked.session, []
    session.message.connect(said.append)
    asked.ask_find()
    asked.dialog.accept()
    settle(session)
    first, second = session.project.in_source("annotations", session.source_id)
    assert {first.origin, second.origin} == {"auto"}
    assert said[-1] == "Found in first.mp4: Speech 2, Music 0"
    assert [track.name for track in session.project.tracks.values()] == ["Speech"]
    session.select(first.id)
    button(asked, "It's right").click()                 # the next one comes by itself
    assert session.project.annotations[first.id].origin == "manual"
    assert session.selection == (second.id,) and session.cursor.frame == second.start
    button(asked, "Delete").click()
    assert list(session.project.annotations) == [first.id] and session.selection == ()
    session.undo()
    assert session.project.annotations[second.id].origin == "auto"


def test_after_the_last_one_it_stays_where_it_is(asked):
    session = asked.session
    asked.ask_find()
    asked.dialog.accept()
    settle(session)
    first, second = session.project.in_source("annotations", session.source_id)
    session.select(first.id, second.id)
    button(asked, "They're right").click()
    assert session.selection == (first.id, second.id)
    assert {item.origin for item in session.project.annotations.values()} == {"manual"}


def test_all_films_and_what_was_chosen_last(asked, film_files):
    session = asked.session
    shown = session.source_id
    other = session.add_film(film_files[1])
    session.show_film(shown)
    asked.ask_find()
    dialog = asked.dialog
    dialog.films.setCurrentIndex(dialog.films.findData("all"))
    dialog.boxes["music"].setChecked(False)
    dialog.sensitivity.setCurrentIndex(dialog.sensitivity.findData("few"))
    dialog.accept()
    settle(session)
    assert asked.asked == [shown, other]                # the second is silent: only a message
    assert not session.project.annotations              # 0.4 isn't clear enough
    asked.ask_find()
    assert not asked.dialog.boxes["music"].isChecked()
    assert asked.dialog.sensitivity.currentData() == "few"
    assert asked.dialog.films.currentData() == "this"


def test_a_page_explains_it(asked):
    asked.ask_find()
    next(entry for entry in asked.dialog.findChildren(QPushButton)
         if entry.text() == "How it works").click()
    assert asked._methods.isVisible() and "YAMNet" in asked._methods.words.toPlainText()


def test_what_is_fetched_depends_on_what_is_ticked(asked):
    asked.ask_find()
    dialog = asked.dialog
    tick(dialog, "faces", "people")
    assert models.is_here(models.YUNET)
    assert dialog.words.text() == "Everything happens on this computer."
    tick(dialog, "faces", "animals")
    assert "needs YOLOX-S, fetched from github.com (35.9 MB)" in dialog.words.text()
    tick(dialog, "speech", "vehicles")
    assert "YAMNet and YOLOX-S" in dialog.words.text() and "(52.0 MB)" in dialog.words.text()


def test_the_scale_needs_shots(asked, film_files):
    session = asked.session
    first = session.source_id
    second = session.add_film(film_files[1])
    session.show_film(first)
    with_shots(session)
    asked.ask_find()
    dialog = asked.dialog
    tick(dialog, "faces")
    dialog.films.setCurrentIndex(dialog.films.findData("all"))
    assert "find the cuts first" not in dialog.words.text()
    tick(dialog, "scale")
    assert "find the cuts first" in dialog.words.text()         # the second film has none
    dialog.films.setCurrentIndex(dialog.films.findData("this"))
    assert "find the cuts first" not in dialog.words.text()
    dialog.accept()
    settle(session)
    assert asked.seen == [first] and second not in asked.seen
    project = session.project
    shots = [(shot.start, shot.end) for shot in project.in_source("shots", first)]
    found = project.in_source("annotations", first)
    assert [(item.start, item.end) for item in found] == shots
    assert {project.categories[item.category].name for item in found} == {"Close-up"}
    assert {project.tracks[item.track].name for item in found} == {"Shot scale"}


def test_sound_and_pictures_together(asked):
    session, said = asked.session, []
    session.message.connect(said.append)
    asked.ask_find()
    tick(asked.dialog, "speech", "faces", "people")
    asked.dialog.accept()
    settle(session)
    assert "Found in first.mp4: Speech 2" in said
    assert "Found in first.mp4: Faces 1, People 1" in said
    assert {track.name for track in session.project.tracks.values()} == {
        "Speech", "Faces", "People"}
    session.undo()                                              # each search is one step
    assert {track.name for track in session.project.tracks.values()} == {"Speech"}


@pytest.mark.parametrize("name, words", [("scale", "YuNet"), ("vehicles", "YOLOX-S")])
def test_each_search_has_its_page(asked, name, words):
    asked.ask_find()
    tick(asked.dialog, name)
    next(entry for entry in asked.dialog.findChildren(QPushButton)
         if entry.text() == "How it works").click()
    assert words in asked._methods.words.toPlainText()


def test_no_words_are_cut_off(asked):
    asked.ask_find()
    dialog = asked.dialog
    tick(dialog, "faces")
    low = dialog.height()
    tick(dialog, *dialog.boxes)                                 # now it has two more paragraphs
    assert dialog.height() >= dialog.layout().totalHeightForWidth(dialog.width())
    assert dialog.height() > low
