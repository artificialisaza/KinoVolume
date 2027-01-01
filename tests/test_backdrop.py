"""Backgrounds of the 3D view with two colours, and where they go."""

import numpy as np
import pytest
from PIL import Image
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QPushButton

from export import backdrop
from export.comparison_sheet import Entry
from tests.conftest import run_interface
from ui.preview import look as looks
from ui.preview.two_colors import TwoColors
from ui.widgets.preview_toolbar import PreviewToolbar

RED_BLUE = "#ff0000-#0000ff"


@pytest.mark.parametrize("name", [None, "clear", "#102030", RED_BLUE])
def test_what_can_be_a_background(name):
    assert backdrop.read(name) == name
    assert looks.clean({"colours": {"background": name}}) == {"colours": {"background": name}}


@pytest.mark.parametrize("name", [
    "", "red", "#12345", "#12345g", "#102030-", "-#102030", f"{RED_BLUE}-#00ff00", 7,
    ["#102030"]])
def test_what_can_not(name):
    with pytest.raises(ValueError):
        backdrop.read(name)
    look = {"colours": {"background": name, "opacity": 0.5}}
    assert looks.clean(look) == {"colours": {"opacity": 0.5}}


def test_one_colour_of_two():
    assert backdrop.middle("#102030") == "#102030" and backdrop.middle(None) == "#1e1e1e"
    assert backdrop.middle("#000000-#204060") == "#102030"
    assert backdrop.is_light(backdrop.LIGHT) and not backdrop.is_light(backdrop.DARK)
    assert not backdrop.is_light("clear") and not backdrop.is_light(None)
    assert backdrop.is_gradient(RED_BLUE) and not backdrop.is_gradient("#ff0000-#ff0000")


def seen(view):
    view.plotter.render()
    return view.plotter.screenshot(return_img=True).astype(int)[:, :, :3]


def is_red_above_blue(picture):
    left = picture[:, 1]
    return (np.abs(left[0] - (255, 0, 0)).max() < 6 and np.abs(left[-1] - (0, 0, 255)).max() < 6
            and np.abs(left[len(left) // 2] - (127, 0, 127)).max() < 6)


def test_the_view_draws_both_and_goes_back_to_one(preview3d):
    preview3d.set_background(RED_BLUE)
    assert is_red_above_blue(seen(preview3d))
    preview3d.set_background("#204060")
    assert (seen(preview3d) == (0x20, 0x40, 0x60)).all()
    preview3d.set_background(None)
    assert (seen(preview3d) == 0x1e).all()


def test_pictures_have_it_and_give_it_back(preview3d):
    preview3d.set_background(RED_BLUE)
    director = preview3d.director
    director.start_pictures()
    picture = director.take((120, 90)).astype(int)
    director.end_pictures()
    assert picture.shape == (90, 120, 3) and is_red_above_blue(picture)
    director.start_pictures(background="#00ff00")
    assert (director.take((60, 40)) == (0, 255, 0)).all()   # nothing is left of the two
    director.end_pictures()
    director.start_pictures(clear=True)
    assert (director.take((60, 40))[:, :, 3] == 0).all()
    director.end_pictures()
    assert is_red_above_blue(seen(preview3d))


def test_the_menu_of_the_view_offers_them(preview3d, monkeypatch):
    menus = []
    monkeypatch.setattr("ui.widgets.preview_toolbar._BgColorPopover.show",
                        lambda menu: menus.append(menu))
    preview3d._toolbar._show_bg_menu()
    buttons = {button.text(): button for button in menus[-1].findChildren(QPushButton)}
    buttons["Light gradient"].click()
    assert preview3d.background() == backdrop.LIGHT
    buttons["Black"].click()
    assert preview3d.background() == "#000000"
    PreviewToolbar(preview3d)._show_bg_menu()               # over a flat picture
    assert not {"Light gradient", "Two colours…"} & {
        button.text() for button in menus[-1].findChildren(QPushButton)}


@pytest.mark.parametrize("keep", [True, False])
def test_two_colours_are_seen_while_they_are_chosen(preview3d, monkeypatch, keep):
    chosen = []

    def answer(dialog):
        assert preview3d.background() == dialog.name() == backdrop.DARK
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#ff0000"))
        dialog.buttons[0].click()
        chosen.append(preview3d.background())
        monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor())
        dialog.buttons[1].click()                           # Cancel changes nothing
        assert preview3d.background() == chosen[0] == dialog.name()
        dialog.swap.click()
        chosen.append(preview3d.background())
        return keep

    monkeypatch.setattr(TwoColors, "exec", answer)
    preview3d.set_background("#123456")
    preview3d._toolbar.two_colors_clicked.emit()
    run_interface(0.01)
    dark = backdrop.colors(backdrop.DARK)[1]
    assert chosen == [f"#ff0000-{dark}", f"{dark}-#ff0000"]
    assert preview3d.background() == (chosen[1] if keep else "#123456")


def test_the_question_begins_with_what_there_is(preview3d, monkeypatch):
    names = []
    monkeypatch.setattr(TwoColors, "exec", lambda dialog: names.append(dialog.name()))
    preview3d.set_background(RED_BLUE)
    preview3d._choose_two_colors()
    assert names == [RED_BLUE] and preview3d.background() == RED_BLUE


def test_a_sheet_has_it_behind_the_part_that_is_shown(tmp_path):
    picture = np.zeros((40, 20, 4), np.uint8)
    picture[:, 10:] = 255, 255, 255, 255
    Image.fromarray(picture).save(tmp_path / "a.png")
    shown = Entry("", path=str(tmp_path / "a.png"), box=(0, 0.25, 1, 0.75), paper=RED_BLUE).read()
    assert shown.shape == (20, 20, 3) and shown.dtype == np.uint8
    assert (shown[0, 0] == (255, 0, 0)).all() and (shown[-1, 0] == (0, 0, 255)).all()
    assert (np.diff(shown[:, 0, 2].astype(int)) > 0).all() and (shown[:, 10:] == 255).all()
