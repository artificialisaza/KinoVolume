"""The shared parts of the interface: icons, the bar above a view, sections, explanations."""

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QWidget

from ui import commands, icons
from ui.commands import Command
from ui.explanations import EXPLANATIONS
from ui.guide_window import headings_of
from ui.widgets.info_button import Bubble, InfoButton
from ui.widgets.section import Section
from ui.widgets.view_bar import ViewBar
from utils import language, settings
from utils.language import tr

ROOT = Path(__file__).resolve().parent.parent
GROUPS = [value for value in vars(commands).values() if isinstance(value, tuple)]
COMMANDS = [entry if isinstance(entry, Command) else entry[1] for group in GROUPS
            for entry in group]


def _settle():
    for _ in range(3):
        QApplication.processEvents()


# -- icons ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", icons.SHAPES)
def test_every_icon_draws_something_inside_its_field(name):
    image = icons.picture(name, 24, "#ffffff", scale=2).toImage()
    inked = [(x, y) for x in range(48) for y in range(48) if image.pixelColor(x, y).alpha() > 60]
    assert len(inked) > 40
    assert all(0 < x < 47 and 0 < y < 47 for x, y in inked), "it is cut at the edge"


def test_no_two_icons_are_alike():
    drawn = {}
    for name in icons.SHAPES:
        picture = icons.picture(name, 24).toImage()
        drawn.setdefault(bytes(picture.constBits()), []).append(name)
    assert [names for names in drawn.values() if len(names) > 1] == []


def test_the_commands_have_icons_that_exist_and_names_of_their_own():
    assert COMMANDS
    for command in COMMANDS:
        assert command.icon == "" or command.icon in icons.SHAPES, command.name
        assert command.text
    for group in GROUPS:
        names = [(entry if isinstance(entry, Command) else entry[1]).name for entry in group]
        assert len(names) == len(set(names))


# -- the bar ----------------------------------------------------------------------------


@pytest.fixture()
def bar():
    made = ViewBar()
    made.add(commands.TOOLS_3D)
    made.add(commands.OUT_3D)
    made.add_stretch()
    made.add(commands.ZOOM, words=False)
    made.resize(1200, made.sizeHint().height())
    made.show()
    _settle()
    yield made
    made.close()


def _wordless(bar):
    return [name for name, button in bar.buttons.items()
            if button.toolButtonStyle() == Qt.ToolButtonIconOnly]


def test_the_bar_asks_and_leaves_the_answer_to_the_view(bar):
    asked = []
    bar.asked.connect(asked.append)
    bar.buttons["spin"].click()
    assert asked == ["spin"] and not bar.buttons["spin"].isChecked()
    bar.show_on("spin", True)
    bar.buttons["spin"].click()
    assert asked == ["spin", "spin"] and bar.buttons["spin"].isChecked()


def test_a_narrow_bar_gives_up_words_from_the_end_and_never_a_button(bar):
    assert _wordless(bar) == ["zoom_out", "zoom_in"]
    seen = []
    for width in range(1200, bar.minimumSizeHint().width(), -20):
        bar.resize(width, bar.height())
        _settle()
        assert bar.width() == width
        seen.append(len(_wordless(bar)))
        edge = max(button.geometry().right() for button in bar.buttons.values())
        assert edge <= width, f"a button sticks out at {width}"
    assert seen == sorted(seen) and seen[-1] == len(bar.buttons)
    bar.resize(1200, bar.height())
    _settle()
    assert _wordless(bar) == ["zoom_out", "zoom_in"], "the words come back"


def test_a_switched_off_tool_says_why(bar):
    usual = bar.buttons["scan"].toolTip()
    bar.set_enabled("scan", False, "no frames here")
    assert not bar.buttons["scan"].isEnabled() and bar.buttons["scan"].toolTip() == "no frames here"
    bar.set_enabled("scan", True)
    assert bar.buttons["scan"].toolTip() == usual


# -- sections ---------------------------------------------------------------------------


def _section(**more):
    section = Section("Files", **more)
    section.body.addWidget(QCheckBox("something"))
    section.set_summary("PNG, on the desktop")
    section.resize(300, 120)
    section.show()
    _settle()
    return section


def test_a_section_folds_to_what_it_is_set_to():
    section = _section(name="files")
    box = section.findChild(QCheckBox)
    assert section.is_open() and box.isVisible()
    summary = section.findChild(QLabel, "sectionSummary")
    assert summary.text() == ""
    high = section.sizeHint().height()
    section.title.click()
    _settle()
    assert not section.is_open() and not box.isVisible()
    assert summary.text() == "PNG, on the desktop" and section.sizeHint().height() < high
    section.close()


def test_a_section_stays_as_somebody_left_it():
    first = _section(name="files")
    first.title.click()
    assert not _section(name="files").is_open()
    assert _section(name="other").is_open() and not _section(name="third", opens=False).is_open()
    first.set_open(True)                            # by the program: not remembered
    assert not _section(name="files").is_open()


def test_odd_remembered_values_do_no_harm():
    settings.save_setting("open_sections", ["files"])
    section = _section(name="files")
    section.title.click()
    assert not _section(name="files").is_open()


def test_a_section_without_a_name_cant_be_folded():
    section = _section()
    section.title.click()
    assert section.is_open() and section.title.icon().isNull()


def test_a_part_of_a_tool_can_be_closed():
    section, asked = _section(closes=True), []
    section.closed.connect(lambda: asked.append(1))
    section.findChildren(type(InfoButton("lab")).__mro__[1], "infoButton")[-1].click()
    assert asked == [1]


# -- explanations -----------------------------------------------------------------------


@pytest.mark.parametrize("name", EXPLANATIONS)
def test_an_explanation_leads_to_a_part_of_the_guide(name):
    about = EXPLANATIONS[name]
    assert about.title and 60 < len(about.text) < 700
    parts = headings_of(ROOT / "resources" / "guide" / "en" / f"{about.guide}.md")
    assert about.part in parts


def test_what_an_explanation_names_is_on_the_screen():
    """Every “name” in them is a text of the interface, in the language that is spoken."""
    code = "\n".join(path.read_text(encoding="utf-8") for folder in ("ui", "lab", "export")
                     for path in (ROOT / folder).rglob("*.py") if path.name != "explanations.py")
    texts = set(re.findall(r'"((?:[^"\\\n]|\\.)*)"', code))
    shown = {tr(text).strip(" …:") for text in texts} | {text.strip(" …:") for text in texts}
    for name, about in EXPLANATIONS.items():
        for quoted in re.findall("“([^”]+)”", about.text):
            assert quoted.strip(" …:") in shown, f"{quoted} in {name}"


def test_the_bubble_opens_the_guide_at_the_right_place():
    class Keeper(QWidget):
        def show_guide_part(self, guide, part):
            self.asked = (guide, part)

    keeper = Keeper()
    inner = QWidget(keeper)
    button = InfoButton("spin", inner)
    keeper.show()
    bubble = button.explain()
    _settle()
    assert isinstance(bubble, Bubble) and bubble.isVisible()
    assert EXPLANATIONS["spin"].text in [label.text() for label in bubble.findChildren(QLabel)]
    bubble.more.click()
    assert keeper.asked == ("app", "Look at a volume")
    keeper.close()


def test_the_guide_opens_at_the_same_part_in_every_language():
    from ui.guide_window import GuideWindow

    for code in language.LANGUAGES:
        for guide in ("app", "lab"):
            window = GuideWindow(None, guide, code)
            english = headings_of(ROOT / "resources" / "guide" / "en" / f"{guide}.md")
            for number, title in enumerate(english):
                assert window.show_part(title)
                assert window.contents.currentItem() is list(window._entries())[number]
            window.close()
