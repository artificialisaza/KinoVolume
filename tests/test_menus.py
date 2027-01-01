"""The top bar, the Export menu and the menu bar: everything is there, and says why it can't be."""

import pytest
from PySide6.QtGui import QAction, QKeySequence

from models.video_source import VideoSource
from tests.conftest import finish_exports, run_interface, wait
from ui import commands
from ui.sidebar.mode_selector import KINDS
from utils.language import tr


@pytest.fixture
def window(fake_interactor, tmp_path):
    from ui.main_window import MainWindow

    window = MainWindow()
    window.state.output_dir = str(tmp_path / "out")
    window.resize(1280, 860)
    window.show()
    yield window
    finish_exports(window)
    if window._lab is not None:
        window._lab.ask_about_changes = lambda: "discard"
    window.close()


def _menu(window, name):
    """The lines of a menu of the menu bar, as it opens."""
    return _lines(window.menus.named[name])


def _lines(menu):
    """Its lines with those of the menus inside it."""
    menu.aboutToShow.emit()
    lines = {}
    for action in menu.actions():
        if action.text():
            lines[action.text()] = action
            if action.menu():
                lines.update(_lines(action.menu()))
    return lines


def _export(window):
    menu = window.top_bar.export.menu()
    menu.aboutToShow.emit()
    return {action.text(): action for action in menu.actions() if action.isVisible()}


def _make(window, kind):
    window.mode_selector.tiles[kind].click()
    window._on_generate()
    wait(lambda: not window.is_generating(), 30)
    finish_exports(window)


# -- the top bar ------------------------------------------------------------------------


def test_nothing_is_hidden_before_there_is_a_film(window):
    bar = window.top_bar
    for button in (*bar.places.values(), bar.results, bar.save, bar.export, bar.settings):
        assert button.isVisible()
    for button in (bar.places["2d"], bar.places["3d"], bar.results, bar.save, bar.export,
                   window.generate_panel.generate_btn, window.generate_panel.queue_btn):
        assert not button.isEnabled() and button.toolTip(), button.text()
    assert not window.frame_scrubber.isVisible()


def test_a_filled_volume_says_why_it_has_no_flat_view(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    _make(window, "cuboid_fill")
    places = window.top_bar.places
    assert places["3d"].isEnabled() and not places["2d"].isEnabled()
    assert places["2d"].toolTip() == tr(
        "A filled volume has no flat pictures. Turn it in the 3D View.")


def test_undo_in_the_menu_is_about_what_is_on_screen(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    assert _menu(window, "edit")[tr("Undo")].toolTip() == tr("Nothing to undo")
    window.mode_selector.tiles["rings"].click()
    lab = window.show_lab()
    menu = window.menus.named["edit"]
    menu.aboutToShow.emit()
    undo = menu.actions()[0]
    assert undo.text() == f"{tr('Undo')}: {lab.session.history.undo_text()}"
    assert lab.session.project.sources          # the film came along
    undo.trigger()
    assert not lab.session.project.sources and window.mode_selector.kind() == "rings"
    window.top_bar.places["frame"].click()
    menu.aboutToShow.emit()
    wait(undo.isEnabled)
    undo.trigger()
    assert window.mode_selector.kind() != "rings"


def test_a_picture_says_why_it_has_no_volume(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    _make(window, "rings")
    places = window.top_bar.places
    assert places["2d"].isEnabled() and not places["3d"].isEnabled()
    assert places["3d"].toolTip() == tr("{kind} gives a picture, not a volume.", kind=tr("Rings"))


def test_in_the_lab_the_bar_is_about_the_project(window):
    window.show_lab()
    bar = window.top_bar
    assert bar.save.text() == tr("Save Project") and bar.save.isEnabled()
    assert not bar.sidebar.isVisible() and not bar.results.isVisible()
    assert bar.export.isEnabled()
    bar.places["frame"].click()
    assert bar.save.text() == tr("Save Result") and not bar.save.isEnabled()
    assert bar.sidebar.isVisible() and bar.results.isVisible()


# -- the kinds --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_sets_its_mode_and_has_its_settings(window, kind):
    window.mode_selector.tiles[kind].click()
    assert window.state.current_mode == KINDS[kind].mode
    if KINDS[kind].mode == "Cuboid":
        assert (window.state.cuboid_fill_mode == "Fill") == (kind == "cuboid_fill")
    names = [name for name, action in _menu(window, "make").items() if action.isChecked()]
    assert names == [KINDS[kind].text]


def test_undo_goes_back_from_one_cuboid_to_the_other(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    window.mode_selector.tiles["cuboid_fill"].click()
    run_interface(0.7)
    assert window.mode_selector.kind() == "cuboid_fill"
    window.settings_desk.undo()
    assert window.mode_selector.kind() == "cuboid_void"
    assert window.mode_selector.tiles["cuboid_void"].isChecked()


def test_another_kind_leads_back_to_the_film(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    _make(window, "cuboid_void")
    assert window.current_view() == "3d"
    window.mode_selector.tiles["cuboid_fill"].click()
    assert window.current_view() == "frame" and window.frame_scrubber.isVisible()


# -- what comes out ---------------------------------------------------------------------


def test_what_can_be_exported_depends_on_the_result(window, numbered_video):
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    _make(window, "cuboid_void")
    lines = _export(window)
    assert lines[tr("For Blender…")].isEnabled() and lines[tr("Paper Model (PDF)…")].isEnabled()
    assert not lines[tr("For 3D Printing…")].isEnabled()
    assert "Cuboid Fill" in lines[tr("For 3D Printing…")].toolTip() or tr("Cuboid") != "Cuboid"
    _make(window, "slice")
    lines = _export(window)
    assert not lines[tr("For Blender…")].isEnabled()
    assert not lines[tr("Paper Model (PDF)…")].isEnabled()
    assert all(action.isEnabled() or action.toolTip() != name for name, action in lines.items())
    assert lines[tr("Comparison Sheet…")].isEnabled() and lines[tr("Show in Folder")].isEnabled()


def test_the_lab_has_its_own_exports(window):
    window.show_lab()
    assert tr("Tables…") in _export(window) and tr("For Blender…") not in _export(window)
    window.top_bar.places["frame"].click()
    assert tr("Tables…") not in _export(window) and tr("For Blender…") in _export(window)


# -- the menu bar -----------------------------------------------------------------------


def test_the_menus_are_complete_and_say_why_something_cannot_be(window):
    titles = [action.text() for action in window.menuBar().actions()]
    assert titles == [tr(name) for name in ("&File", "&Edit", "&View", "&Make", "&Result",
                                            "&Lab", "&Help")]
    for menu in ("view", "make", "result", "lab", "help"):
        for name, action in _menu(window, menu).items():
            if not action.isEnabled():
                assert action.toolTip() not in ("", name), name


def test_all_that_a_view_or_the_lab_can_do_is_in_the_menu_bar(window):
    lines = {line.split("  (")[0] for menu in window.menus.named for line in _menu(window, menu)}
    for command in (*commands.LOOK_FROM, *commands.VIEWING, *commands.TOOLS_3D, *commands.LOOK_3D,
                    *commands.ZOOM, *commands.PICTURE_2D, *(page for _, page in commands.PAGES),
                    *commands.PROJECT, *commands.INTO_LAB, *commands.ANALYSE, *commands.FROM_LAB,
                    *commands.LAB_HELP):
        assert (command.line or command.text) in lines, command.name


def test_a_mac_leaves_every_line_where_it_is(window):
    """It moves lines that begin with words such as "Settings", and knows a "Cut" of its own."""
    def roles(menu):
        for action in menu.actions():
            yield action.text(), action.menuRole()
            if action.menu():
                yield from roles(action.menu())
    window.settings_desk.menu.aboutToShow.emit()        # a list that is made anew
    window.session_desk.recent_menu.addAction("Settings of a film.mp4")
    found = [role for menu in window.menus.named.values() for role in roles(menu)]
    assert ("Settings of a film.mp4", QAction.NoRole) in found
    assert [text for text, role in found if role == QAction.PreferencesRole] == [
        window.preferences_desk.action.text()]
    assert all(role == QAction.NoRole or text == window.preferences_desk.action.text()
               for text, role in found)


def test_the_keys_go_to_the_four_places(window, numbered_video):
    keys = {action.shortcut().toString(): action for action in _menu(window, "view").values()}
    window.menus.named["view"].aboutToHide.emit()
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))
    keys["Ctrl+3"].trigger()
    assert window.current_view() == "frame", "there is nothing to turn yet"
    _make(window, "cuboid_void")
    keys["Ctrl+1"].trigger()
    assert window.current_view() == "frame"
    keys["Ctrl+3"].trigger()                # also without opening the menu in between
    assert window.current_view() == "3d"
    keys["Ctrl+4"].trigger()
    assert window.current_view() == "lab"


def test_no_key_is_given_twice(window):
    seen = {}
    for action in window.findChildren(type(window.settings_desk.undo_action)):
        key = action.shortcut().toString()
        if key:
            assert seen.setdefault(key, action.text()) == action.text(), key
    assert QKeySequence("Ctrl+Return").toString() in seen


def test_a_page_of_the_lab_opens_from_the_menu(window):
    _menu(window, "lab")[tr("Charts")].trigger()
    assert window.current_view() == "lab" and window._lab.pages.currentIndex() == 3
