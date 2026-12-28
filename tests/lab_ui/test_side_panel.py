import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QMessageBox

from lab import codebooks, coding
from tests.lab_ui.conftest import with_shots
from ui.lab import actions, side_panel
from ui.lab.film_view import Tools
from ui.lab.side_panel import FilmList, TrackList


@pytest.fixture
def tracks(session):
    panel = TrackList(session, Tools())
    yield panel
    panel.deleteLater()


def entries(tree):
    return [(top.text(0), [top.child(place).text(0) for place in range(top.childCount())])
            for top in map(tree.topLevelItem, range(tree.topLevelItemCount()))]


class TestTracks:
    def test_the_starter(self, session, tracks):
        tracks.add_starter()
        found = entries(tracks.tree)
        assert len(found) == 2 and all(words for _, words in found)

    def test_words_are_renamed_in_place(self, session, tracks):
        tracks.add_track("category")
        tracks.add_word()
        word = next(iter(session.project.categories.values()))
        tracks.tree.topLevelItem(0).child(0).setText(0, "Close-up")
        assert session.project.categories[word.id].name == "Close-up"
        tracks.tree.topLevelItem(0).child(0).setText(0, "  ")       # refused
        assert tracks.tree.topLevelItem(0).child(0).text(0) == "Close-up"

    def test_two_words_swap_keys(self, session, tracks):
        tracks.add_track("category")
        tracks.add_word()
        tracks.add_word()
        first, second = session.project.categories.values()
        tracks.tree.topLevelItem(0).child(0).setText(1, second.key)
        keys = [word.key for word in session.project.categories.values()]
        assert keys == [second.key, first.key]
        tracks.tree.topLevelItem(0).child(0).setText(1, "x")
        assert "digit" in session.notes[-1]
        session.undo()
        assert [word.key for word in session.project.categories.values()] == [
            first.key, second.key]

    def test_uses_are_counted_and_a_double_click_codes(self, session, tracks):
        with_shots(session)
        tracks.add_starter()
        child = tracks.tree.topLevelItem(0).child(0)
        tracks.tree.itemDoubleClicked.emit(child, 0)
        assert child.text(2) == "1" and tracks.tree.topLevelItem(0).text(2) == "1"

    def test_the_box_hides_a_track(self, session, tracks):
        tracks.add_starter()
        entry = tracks.tree.topLevelItem(1)
        entry.setCheckState(0, Qt.Unchecked)
        assert tracks.tools.hidden == {entry.data(0, Qt.UserRole)}
        entry.setCheckState(0, Qt.Checked)
        assert not tracks.tools.hidden

    def test_a_used_word_is_deleted_only_with_consent(self, session, tracks, monkeypatch):
        with_shots(session)
        tracks.add_starter()
        word = tracks.tree.topLevelItem(0).child(0).data(0, Qt.UserRole)
        actions.code(session, word)
        tracks.choose(word)
        asked = []
        monkeypatch.setattr(QMessageBox, "question", lambda *args: asked.append(args[2]) or
                            QMessageBox.No)
        tracks.delete()
        assert word in session.project.categories and "1 section uses" in asked[0]
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
        tracks.delete()
        assert word not in session.project.categories and session.project.annotations

    def test_a_codebook_goes_to_another_project(self, session, tracks, tmp_path, monkeypatch):
        tracks.add_starter()
        path = tmp_path / "mine"
        monkeypatch.setattr(side_panel.QFileDialog, "getSaveFileName",
                            lambda *args: (str(path), ""))
        tracks.save()
        before = entries(tracks.tree)
        session.new()
        assert not entries(tracks.tree)
        monkeypatch.setattr(side_panel.QFileDialog, "getOpenFileName",
                            lambda *args: (f"{path}{codebooks.SUFFIX}", ""))
        tracks.load()
        assert entries(tracks.tree) == before

    def test_choosing_a_word_makes_its_track_active(self, session, tracks):
        tracks.add_starter()
        entry = tracks.tree.topLevelItem(1)
        tracks.tree.setCurrentItem(entry.child(0))
        assert session.track_id == entry.data(0, Qt.UserRole)
        assert entry.font(0).bold() and not tracks.tree.topLevelItem(0).font(0).bold()

    def test_another_key(self, session, tracks, monkeypatch):
        tracks.add_starter()
        tracks.tree.setCurrentItem(tracks.tree.topLevelItem(0).child(0))
        monkeypatch.setattr(QInputDialog, "getText", lambda *args, **values: ("0", True))
        tracks.change_key()
        assert coding.category_for_key(
            session.project, session.track_id, "0").id == tracks.current_id()


class TestFilms:
    def test_a_volume_shows_its_stretch(self, session, film_files):
        panel = FilmList(session)
        volume = session.add_volume(session.source_id, label="Cuboid", start=20, end=80)
        session.add_film(film_files[1])
        assert [title for title, _ in entries(panel.tree)] == [
            source.title for source in session.project.sources.values()]
        panel.open(volume.id)
        assert session.source_id == volume.source and session.window == (20, 80)

    def test_removing_a_film_with_work_in_it_asks(self, session, monkeypatch):
        panel = FilmList(session)
        with_shots(session)
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
        panel.remove()
        assert session.project.sources
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
        panel.remove()
        assert not session.project.sources and not session.project.shots
        session.undo()
        assert len(session.project.shots) == 4

    def test_a_moved_film_is_found_and_another_needs_consent(self, session, film_files, tmp_path,
                                                             monkeypatch):
        panel, source = FilmList(session), session.source
        moved = shutil.copy(film_files[0], tmp_path / "moved.mp4")
        panel.use_file(source, str(moved))
        assert session.file_of(source.id) == str(moved)
        monkeypatch.setattr(side_panel, "confirm_other_film", lambda *args: False)
        panel.use_file(source, film_files[1])
        assert session.file_of(source.id) == str(moved)
        monkeypatch.setattr(side_panel, "confirm_other_film", lambda *args: True)
        panel.use_file(source, film_files[1])
        assert session.source.frame_count == 60 and session.source.accepted
        panel.use_file(session.source, str(tmp_path / "nothing.mp4"))
        assert "can't be used" in session.notes[-1]
