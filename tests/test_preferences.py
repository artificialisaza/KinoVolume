"""The settings of the app: they are kept, they count, and nothing breaks if one is odd."""

import json
import os

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QLabel, QMessageBox

from tests.conftest import run_interface, show_fill, wait
from models.result import result_kind
from ui import preferences_window
from ui.preview import look
from utils import captures, language, preferences, restart, settings
from utils.settings import load_setting, save_setting


@pytest.fixture
def window(fake_interactor, tmp_path):
    from ui.main_window import MainWindow
    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    yield window
    window.close()


@pytest.fixture
def dialog(window):
    return window.preferences_desk.open()


def choose(box, value):
    """As somebody does with the mouse."""
    at = box.findData(value)
    assert at >= 0, [box.itemData(row) for row in range(box.count())]
    box.setCurrentIndex(at)


def box_of(dialog, name):
    """The list on the page that belongs to the row *name*."""
    return next(box for box in dialog.findChildren(preferences_window.QComboBox)
                if box.accessibleName() == name)


def check_of(dialog, text):
    return next(box for box in dialog.findChildren(preferences_window.QCheckBox)
                if box.text() == text)


# -- the values -----------------------------------------------------------------------------


def test_every_usual_value_fits_and_can_be_kept():
    for name, preference in preferences.PREFERENCES.items():
        assert preference.fits(preference.usual), name
        assert preferences.get(name) == preference.usual
        preferences.put(name, preference.usual)
        assert preferences.get(name) == preference.usual
    assert preferences.is_usual()


@pytest.mark.parametrize("name, odd", (
    ("language", "fr"), ("language", None), ("at_start", 3), ("image_format", "gif"),
    ("zoom_speed", "fast"), ("zoom_speed", 90.0), ("zoom_speed", float("nan")),
    ("fill_memory", 1), ("fill_memory", True), ("scroll_zooms", 1), ("start_look", ["app:"]),
    ("start_look", "x"), ("video_rate", 0), ("captures_folder", {}), ("paper", "A9")))
def test_what_makes_no_sense_counts_as_not_chosen(name, odd):
    save_setting(name, odd)
    assert preferences.get(name) == preferences.PREFERENCES[name].usual


def test_a_damaged_file_does_no_harm(tmp_path):
    with open(settings.SETTINGS_FILE, "w", encoding="utf-8") as file:
        file.write('{"zoom_speed": ')
    assert preferences.get("zoom_speed") == 1.0
    preferences.put("zoom_speed", 2)
    assert json.load(open(settings.SETTINGS_FILE, encoding="utf-8"))["zoom_speed"] == 1.0
    preferences.put("zoom_speed", 2.0)
    assert preferences.get("zoom_speed") == 2.0


def test_a_whole_number_is_a_speed_too():
    save_setting("zoom_speed", 2)
    assert preferences.get("zoom_speed") == 2.0


def test_as_at_the_beginning_leaves_language_and_folders():
    for name, value in (("language", "es"), ("captures_folder", "/here"), ("paper", "A3"),
                        ("video_rate", 60), ("scroll_zooms", True)):
        preferences.put(name, value)
    save_setting("recent", ["a film"])
    assert not preferences.is_usual()
    preferences.reset()
    assert preferences.is_usual() and preferences.get("paper") == "A4"
    assert preferences.get("language") == "es" and preferences.get("captures_folder") == "/here"
    assert load_setting("recent") == ["a film"]


def test_the_memory_leaves_half_of_the_computer(monkeypatch):
    monkeypatch.setattr(os, "sysconf", lambda name: 1000 if name == "SC_PAGE_SIZE" else 8_000_000)
    assert preferences.memory_choices() == (750, 1500, 3000)
    monkeypatch.setattr(os, "sysconf", lambda name: 1000 if name == "SC_PAGE_SIZE" else 1_000_000)
    assert preferences.memory_choices() == (750, 1500)          # the usual one is always there


# -- the window -----------------------------------------------------------------------------


def test_it_opens_from_everywhere(window):
    desk = window.preferences_desk
    window.start_page.settings_button.click()
    assert desk._dialog.isVisible()
    desk._dialog.close()
    window._btn_settings.click()
    assert desk._dialog.isVisible() and desk._dialog.pages.currentRow() == 0
    desk._dialog.close()
    desk.action.trigger()
    assert desk._dialog.isVisible()
    desk._dialog.close()
    window._show_from_guide("settings")
    assert desk._dialog.isVisible()
    desk._dialog.close()
    window._ensure_lab().settings_wanted.emit()
    assert desk._dialog.isVisible()
    assert desk._dialog.pages.currentRow() == preferences_window.LAB


def test_every_page_fits_without_scrolling_sideways(dialog):
    for page in range(dialog.pages.count()):
        dialog.open_page(page)
        run_interface(0.02)
        area = dialog._stack.widget(page)
        assert area.widget().minimumSizeHint().width() <= area.viewport().width()


def test_opening_it_changes_nothing(window):
    save_setting("zoom_speed", 1.69)
    window.preferences_desk.open()
    assert json.load(open(settings.SETTINGS_FILE, encoding="utf-8")) == {"zoom_speed": 1.69}


def test_sidebar_and_settings_say_the_same(window, dialog):
    side = window.export_controls
    choose(box_of(dialog, "Image Format"), "tiff")
    choose(box_of(dialog, "3D Format"), "OBJ (Wavefront)")
    choose(box_of(dialog, "Paper"), "A3")
    choose(box_of(dialog, "What happens"), "next")
    check_of(dialog, "Include video location in metadata").click()
    assert (window.state.image_format, window.state.mesh_format) == ("tiff", "OBJ (Wavefront)")
    assert side.format_combo.currentText() == "TIFF" and side.paper_combo.currentText() == "A3"
    assert side.keep_combo.currentData() == "next" and not window.state.include_video_path
    side.keep_combo.setCurrentIndex(side.keep_combo.findData("keep"))
    dialog.refresh()
    assert box_of(dialog, "What happens").currentData() == "keep"
    # changing the format for one result in the sidebar is no change of the settings
    side.format_combo.setCurrentText("PNG")
    assert preferences.get("image_format") == "tiff"


def test_new_windows_begin_with_the_chosen_files(fake_interactor):
    from ui.main_window import MainWindow
    preferences.put("image_format", "tiff")
    preferences.put("mesh_format", "OBJ (Wavefront)")
    preferences.put("paper", "Legal")
    window = MainWindow()
    side = window.export_controls
    assert (window.state.image_format, side.format_combo.currentText()) == ("tiff", "TIFF")
    assert window.state.mesh_format == side.mesh_combo.currentText() == "OBJ (Wavefront)"
    assert side.paper_combo.currentText() == "Legal"
    window.close()


def test_the_reset_shows_in_both_places(window, dialog):
    choose(box_of(dialog, "Paper"), "A3")
    assert dialog.reset.isEnabled()
    dialog.sure = lambda *_: True
    dialog.reset.click()
    assert window.export_controls.paper_combo.currentText() == "A4"
    assert box_of(dialog, "Paper").currentData() == "A4" and not dialog.reset.isEnabled()


# -- folders --------------------------------------------------------------------------------


def test_the_folder_for_results_is_the_one_in_the_sidebar(window, dialog, tmp_path, monkeypatch):
    monkeypatch.setattr(preferences_window.QFileDialog, "getExistingDirectory",
                        lambda *_: str(tmp_path / "all"))
    dialog._choose_output()
    assert window.state.output_dir == window.export_controls.dir_edit.text() == str(
        tmp_path / "all") == dialog.output.text()
    assert settings.load_last_output_dir() == str(tmp_path / "all")


def test_a_remembered_folder_is_shown_in_the_sidebar(fake_interactor, tmp_path):
    from ui.main_window import MainWindow
    settings.save_last_output_dir(str(tmp_path))
    window = MainWindow()
    assert window.export_controls.dir_edit.text() == window.state.output_dir == str(tmp_path)
    window.close()


def test_pictures_go_to_an_own_folder_while_it_is_there(window, dialog, tmp_path, monkeypatch):
    out = window.state.output_dir
    assert captures.captures_dir(out) == os.path.join(out, "Captures")
    assert not dialog.beside.isVisible()
    own = tmp_path / "Stills"
    own.mkdir()
    monkeypatch.setattr(preferences_window.QFileDialog, "getExistingDirectory",
                        lambda *_: str(own))
    dialog._choose_captures()
    dialog.open_page(preferences_window.SAVING)
    assert captures.captures_dir(out) == str(own) == dialog.captures.text()
    window._report_capture(str(own / "a.png"))
    assert window.statusBar().currentMessage() == "Saved a.png in Stills"
    own.rmdir()                         # a disk that was taken away
    dialog.refresh()
    assert captures.captures_dir(out) == os.path.join(out, "Captures") == dialog.captures.text()
    assert "isn't there now" in dialog._captures_note.text()
    assert dialog.beside.isVisible()
    dialog.beside.click()
    assert preferences.get("captures_folder") == "" and not dialog.beside.isVisible()


# -- the language ---------------------------------------------------------------------------


def test_the_start_page_offers_both_languages(window):
    asked = []
    window.preferences_desk.ask_to_restart = lambda code: asked.append(code)
    page = window.start_page
    assert page.languages["en"].isChecked() and not page.languages["es"].isChecked()
    page.languages["es"].click()
    assert asked == ["es"] and preferences.get("language") == "es"
    assert page.languages["en"].isChecked()         # still the one that is spoken
    page.languages["en"].click()
    assert asked == ["es"] and preferences.get("language") == "en"


def test_the_settings_offer_to_restart_in_the_other_language(window, dialog):
    assert not dialog.restart.isVisible()
    choose(dialog.language, "es")
    assert dialog.restart.isVisible() and dialog.restart.text() == "Reiniciar ahora"
    assert "próxima vez" in dialog._language_note.text()
    choose(dialog.language, "en")
    assert not dialog.restart.isVisible()
    choose(dialog.language, "es")
    dialog.restart.click()
    assert window.preferences_desk.restart_wanted and not window.isVisible()


def test_somebody_who_stays_is_not_restarted(window, dialog, monkeypatch):
    monkeypatch.setattr(type(window), "close", lambda self: False)      # "Cancel"
    choose(dialog.language, "es")
    dialog.restart.click()
    assert not window.preferences_desk.restart_wanted
    monkeypatch.undo()


def test_nothing_is_restarted_while_a_result_is_made(window, dialog, monkeypatch):
    monkeypatch.setattr(window, "_generating_mode", "Slice")
    window.preferences_desk.restart()
    assert not window.preferences_desk.restart_wanted
    assert "Wait until" in window.statusBar().currentMessage()
    monkeypatch.undo()


def test_the_question_is_asked_in_the_new_language(window, monkeypatch):
    seen = []

    def look_at(box):
        seen.append((box.text(), box.informativeText(), [b.text() for b in box.buttons()]))
    monkeypatch.setattr(QMessageBox, "exec", look_at)
    assert not window.preferences_desk.ask_to_restart("es")
    text, more, buttons = seen[0]
    assert "Español" in text and "Reiniciar ahora" in buttons and "Más tarde" in buttons
    assert more == ""                               # nothing is open


def test_the_new_one_opens_like_this_one(monkeypatch):
    program, arguments = restart.command(True)
    assert os.path.exists(program) and arguments[0].endswith("main.py")
    assert os.path.exists(arguments[0]) and arguments[1:] == [restart.GO_ON]
    assert restart.command(False)[1] == arguments[:1]
    monkeypatch.setattr(restart.sys, "frozen", True, raising=False)
    monkeypatch.setattr(restart.sys, "platform", "darwin")
    monkeypatch.setattr(restart.sys, "executable", "/A/KinoVolume.app/Contents/MacOS/KinoVolume")
    assert restart.command(True) == (
        "/usr/bin/open", ["-n", "/A/KinoVolume.app", "--args", restart.GO_ON])
    monkeypatch.setattr(restart.sys, "platform", "win32")
    monkeypatch.setattr(restart.sys, "executable", "/A/KinoVolume.exe")
    assert restart.command(False) == ("/A/KinoVolume.exe", [])


# -- how the app begins ---------------------------------------------------------------------


@pytest.fixture
def last_time(numbered_video, fake_interactor):
    """A film was open when the window closed."""
    from ui.main_window import MainWindow
    window = MainWindow()
    window.video_panel.open_path(numbered_video)
    window.close()
    assert window.session_desk.remembered
    return numbered_video


def test_it_begins_with_the_start_page_or_the_last_time(last_time, window):
    window.session_desk.begin()
    assert window.state.video_source is None
    window.session_desk.begin(go_on=True)               # after a restart
    assert window.state.video_source.file_path == last_time


def test_it_goes_on_if_that_was_chosen(last_time, window):
    preferences.put("at_start", preferences.GO_ON)
    window.session_desk.begin()
    assert window.state.video_source.file_path == last_time
    assert load_setting("going_on") is True
    window.session_desk._went_on()
    assert load_setting("going_on") is False


def test_what_ended_the_app_is_not_opened_again_and_again(last_time, window):
    preferences.put("at_start", preferences.GO_ON)
    save_setting("going_on", True)                      # it never came to an end the last time
    window.session_desk.begin()
    assert window.state.video_source is None
    assert "start page" in window.statusBar().currentMessage()
    window.session_desk.begin()                         # and the next time it tries again
    assert window.state.video_source.file_path == last_time


# -- the 3D view ----------------------------------------------------------------------------


def test_new_volumes_begin_with_the_chosen_look(window, dialog):
    desk, box = window.look_desk, box_of(dialog, "Look")
    values = [box.itemData(row) for row in range(box.count())]
    assert values[0] == "" and "app:Only what moves" in values
    window._last_result = {"result_mode": "Cuboid", "fill_mode": "Fill", "frames_dir": "/x"}
    assert result_kind(window._last_result) == "cuboid_fill" and desk.wanted("new") is None
    choose(box, "app:As at the start")                  # nothing stays of the one before it
    assert desk.wanted("new")[look.VISIBLE]["what"] == "all"
    assert desk.wanted("new")[look.COLOURS]["opacity"] == 1.0
    choose(box, "app:Only what moves")
    assert desk.wanted("new")[look.VISIBLE]
    window._last_result = {"result_mode": "Rings"}      # that has no frames inside
    assert desk.wanted("new") is None


def test_an_own_look_can_be_the_first_and_be_renamed(window, monkeypatch):
    desk = window.look_desk
    mine = look.clean({look.COLOURS: {"background": "#102030", "opacity": 0.5}})
    desk.store.save("3d", "Night", mine)
    assert ("Night", "own:Night") in desk.start_choices()
    preferences.put("start_look", "own:Night")
    assert desk.wanted("new")[look.COLOURS]["background"] == "#102030"
    monkeypatch.setattr("ui.look_desk.QInputDialog.getText", lambda *_, **__: ("Dusk", True))
    desk.rename("Night")
    assert preferences.get("start_look") == "own:Dusk" and desk.wanted("new")
    desk.store.delete("3d", "Dusk")
    assert desk.wanted("new") is None                   # gone: the usual one


@pytest.mark.parametrize("wanted, size", (
    (preferences.SCREEN, (800, 600)), (preferences.LARGE, (3840, 2880))))
def test_the_camera_button_takes_larger_pictures(preview3d, make_frames, tmp_path, wanted, size):
    show_fill(preview3d, *make_frames(6))
    preview3d.set_output_dir(str(tmp_path))
    preview3d._gpu_texture_limit = 16384    # of this Mac's window; the stand-in can't tell
    preferences.put("capture_size", wanted)
    taken = []
    preview3d.captured.connect(taken.append)
    preview3d._capture()
    with Image.open(taken[0]) as image:
        picture = np.asarray(image.convert("RGB"))
    assert picture.shape[1::-1] == size
    assert preview3d.plotter.render_window.GetSize() == (800, 600)
    # the same view: the volume covers as much of the picture as on screen
    screen = preview3d.plotter.screenshot(return_img=True)[..., :3]
    share = [np.mean(np.abs(p.astype(int) - p[2, 2]).max(axis=2) > 40) for p in (picture, screen)]
    assert share[0] > 0.02 and abs(share[0] - share[1]) < 0.02


def test_a_picture_is_never_larger_than_the_card_can_draw(preview3d, monkeypatch):
    preferences.put("capture_size", preferences.LARGE)
    monkeypatch.setattr(type(preview3d.director), "largest_side", lambda self: 2000)
    assert preview3d.capture_size() == (2000, 1500)
    monkeypatch.setattr(type(preview3d.director), "largest_side", lambda self: 500)
    assert preview3d.capture_size() == (800, 600)
    monkeypatch.setattr(type(preview3d.director), "largest_side", lambda self: 32768)
    assert preview3d.capture_size() == (3840, 2880)


def test_a_large_picture_can_be_transparent(preview3d, make_frames, tmp_path):
    show_fill(preview3d, *make_frames(6))
    preview3d.set_output_dir(str(tmp_path))
    preview3d._gpu_texture_limit = 16384
    preferences.put("capture_size", preferences.LARGE)
    preview3d.set_background("clear")
    taken = []
    preview3d.captured.connect(taken.append)
    preview3d._capture()
    with Image.open(taken[0]) as image:
        assert image.mode == "RGBA" and image.size == (3840, 2880)
        assert image.getpixel((2, 2))[3] == 0 and image.getextrema()[3][1] == 255


def test_quality_and_mouse_count_at_once(window, dialog):
    from ui.preview.navigation import NavigationSettings
    kept = NavigationSettings()
    choose(box_of(dialog, "Quality"), "Low")
    assert window.state.preview_quality == "Low"        # before there is any 3D view
    assert window.cylinder_controls.preview_quality_combo.currentText() == "Low"
    dialog.speed.setValue(150)
    check_of(dialog, "Two-finger scroll zooms").click()
    assert kept.zoom_speed == 1.5 and kept.scroll_zooms
    view = window._ensure_preview_3d()
    choose(box_of(dialog, "Quality"), "Ultra")
    choose(box_of(dialog, "Memory"), 750)
    assert view.quality() == "Ultra" == window.state.preview_quality
    assert view._fill._budget == 750_000_000


# -- videos, the Lab and what lies on the disk ----------------------------------------------


def test_videos_begin_with_the_chosen_size(window, dialog):
    from ui.preview.render_video import VideoSettings
    assert VideoSettings.at_start() == VideoSettings()
    choose(box_of(dialog, "Size"), "1080x1920")
    view = window._ensure_preview_3d()
    assert view.moves_panel.settings.size == (1080, 1920)
    choose(box_of(dialog, "Speed"), 60)
    choose(box_of(dialog, "File"), "PNG frames")
    made = view.moves_panel.settings
    assert (made.size, made.fps, made.kind) == ((1080, 1920), 60, "PNG frames")


def test_a_kind_that_cannot_be_written_here_is_no_start(monkeypatch):
    from ui.preview import render_video
    preferences.put("video_kind", render_video.PRORES)
    monkeypatch.setattr(render_video, "find_ffmpeg", lambda: None)
    assert render_video.VideoSettings.at_start().kind == render_video.MP4


@pytest.mark.parametrize("wanted", (False, True))
def test_the_lab_analyses_new_films_if_that_is_wanted(qapp, numbered_video, wanted):
    from ui.lab.session import LabSession
    preferences.put("analyse_new_films", wanted)
    session = LabSession()
    session.add_film(numbered_video)
    assert session.is_analysing() is wanted
    wait(lambda: not session.is_analysing(), 30)
    assert session.features(session.source_id).done.any() == wanted
    if wanted:
        wait(lambda: session.project.in_source("shots", session.source_id), 30)
    session.close()


def test_what_the_app_fetched_and_calculated_can_be_deleted(window, tmp_path, monkeypatch):
    from lab.features import local_folder
    from processing import models
    monkeypatch.setattr(models, "DETECTION_MODEL_CACHE_DIR", str(tmp_path / "models"))
    os.makedirs(tmp_path / "models")
    fetched = tmp_path / "models" / models.U2NET.file
    fetched.write_bytes(b"model")
    os.makedirs(local_folder(), exist_ok=True)
    kept = os.path.join(local_folder(), "film.npz")
    other = os.path.join(local_folder(), "note.txt")
    for path in (kept, other):
        with open(path, "wb") as file:
            file.write(b"0" * 2_000_000)
    dialog = window.preferences_desk.open(preferences_window.STORAGE)
    assert any("u2net" in label.text() for label in dialog._models.findChildren(QLabel))
    assert "1 file" in dialog.kept.text()

    answers = [False, False, True, True]
    dialog.sure = lambda *_: answers.pop(0)
    dialog._delete_model(models.U2NET)
    dialog.forget.click()
    assert fetched.exists() and os.path.exists(kept)
    dialog._delete_model(models.U2NET)
    dialog.forget.click()
    assert not fetched.exists() and not os.path.exists(kept) and os.path.exists(other)
    assert dialog.kept.text() == "None is kept now." and not dialog.forget.isVisible()


def test_models_that_come_with_the_app_stay():
    from processing import models
    ours = [model for model in vars(models).values() if isinstance(model, type(models.U2NET))
            and os.path.exists(models.resource_path("models", model.file))]
    assert ours
    for model in ours:
        assert models.is_here(model) and not models.is_fetched(model)
        models.delete(model)
        assert models.is_here(model)


def test_the_list_of_recent_films_can_be_cleared(window, numbered_video):
    from utils import recent
    window.video_panel.open_path(numbered_video)
    assert recent.entries()
    dialog = window.preferences_desk.open(preferences_window.STORAGE)
    dialog.sure = lambda *_: True
    dialog.clear_recent.click()
    assert not recent.entries() and not dialog.clear_recent.isEnabled()


def test_the_language_setting_has_the_words_of_the_module():
    assert set(language.LANGUAGES) == {"en", "es"} and preferences.get("language") == "en"
