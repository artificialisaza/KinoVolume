"""The menu bar and the menu “Export” lead to what the 3D View and the 2D View can do."""

import pytest

from models.video_source import VideoSource
from tests.conftest import run_interface
from tests.test_menus import _export, _make, _menu, window  # noqa: F401
from ui import commands
from utils.language import tr


@pytest.fixture
def made(window, numbered_video):  # noqa: F811
    """Returns the window with a result of the wanted kind in front."""
    window.video_panel.video_loaded.emit(VideoSource(str(numbered_video)))

    def make(kind):
        _make(window, kind)
        run_interface(0.2)
        return window
    return make


def _line(lines, command):
    text = command.line or command.text
    return lines[f"{text}  ({command.key})" if command.key else text]


def _explained(lines):
    return all(action.isEnabled() or action.toolTip() not in ("", name)
               for name, action in lines.items())


def test_the_menus_do_it_in_the_3d_view(made):
    window = made("cuboid_fill")  # noqa: F811
    view = window.volume_view()
    for command in commands.VIEWING[1:] + commands.LOOK_3D + commands.TOOLS_3D:
        menu = "result" if command in commands.TOOLS_3D else "view"
        line = _line(_menu(window, menu), command)
        assert line.isEnabled() == view.can(command.name), command.name
        if not line.isEnabled() or not command.checks:
            continue
        before = view.is_on(command.name)
        assert line.isChecked() == before, command.name
        line.trigger()
        assert view.is_on(command.name) != before, command.name
        assert _line(_menu(window, menu), command).isChecked() != before, command.name
        view.do(command.name)
    assert _explained(_menu(window, "view")) and _explained(_menu(window, "result"))


def test_a_filled_volume_can_be_saved_as_it_is_shown(made, monkeypatch):
    window = made("cuboid_fill")  # noqa: F811
    asked = []
    window.volume_view().export_view_clicked.connect(lambda: asked.append(True))
    monkeypatch.setattr("ui.fill_export_dialog.FillExportDialog.exec", lambda _dialog: 0)
    line = _export(window)[tr("3D File of This View…")]
    assert line.isEnabled()
    line.trigger()
    assert asked == [True]
    line = _export(made("cuboid_void"))[tr("3D File of This View…")]
    assert not line.isEnabled() and line.toolTip()


def test_the_menus_do_it_in_the_2d_view(made):
    window = made("rings")  # noqa: F811
    view = window.picture_view()
    assert view is not None
    actual, turn = commands.PICTURE_2D[1], commands.PICTURE_2D[3]
    _line(_menu(window, "view"), actual).trigger()
    assert view.is_on("actual") and _line(_menu(window, "view"), actual).isChecked()
    scale = view.shown_scale()
    _line(_menu(window, "view"), commands.ZOOM[0]).trigger()
    assert view.shown_scale() != scale
    _line(_menu(window, "view"), turn).trigger()
    lines = _export(window)
    assert lines[tr("Picture of This View")].isEnabled()
    assert not lines[tr("Record What I Do")].isEnabled()
    assert _explained(lines) and _explained(_menu(window, "view"))


def test_the_menus_choose_the_sides_of_a_cuboid(made):
    window = made("rings")  # noqa: F811
    lines = _menu(window, "view")
    assert not any(_line(lines, side).isEnabled() for side in commands.SIDES_2D)
    assert _explained(lines)
    window = made("cuboid_void")
    window.top_bar.places["2d"].click()
    run_interface(0.2)
    view = window.picture_view()

    def ticked():
        lines = _menu(window, "view")
        assert all(_line(lines, side).isEnabled() for side in commands.SIDES_2D)
        return [side.name for side in commands.SIDES_2D if _line(lines, side).isChecked()]

    def shown():
        return [side.name for side in commands.SIDES_2D if view.is_on(side.name)]
    right, top, *_, flip = commands.SIDES_2D
    assert len(shown()) == 5 and ticked() == shown()
    _line(_menu(window, "view"), right).trigger()
    assert ticked() == shown() == [right.name]  # alone it isn't mirrored
    _line(_menu(window, "view"), top).trigger()
    assert ticked() == shown() == [right.name, top.name]
    _line(_menu(window, "view"), flip).trigger()
    assert ticked() == shown() == [right.name, top.name, flip.name]


def test_the_menu_of_the_lab_has_a_tick_at_the_open_page(window):  # noqa: F811
    def ticked():
        lines = _menu(window, "lab")
        return [command.name for _, command in commands.PAGES if _line(lines, command).isChecked()]
    assert ticked() == []                       # the Lab isn't on screen
    for _, command in commands.PAGES:
        _line(_menu(window, "lab"), command).trigger()
        assert ticked() == [command.name]
