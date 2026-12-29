"""The guide says what is true, and it can be reached and used."""

import os
import re

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage

from lab import charts, methods
from tests.lab_ui.test_workspace import make                       # noqa: F401 (a fixture)
from ui import guide_window
from ui.guide_window import GuideWindow, folder, slug
from ui.lab.keys import HELP

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


GUIDES = ("lab", "app")


def guide_text(name="lab"):
    with open(os.path.join(folder("en"), f"{name}.md"), encoding="utf-8") as file:
        return file.read()


def code():
    found = []
    for place in ("ui", "lab", "processing", "utils"):
        for here, _, names in os.walk(os.path.join(ROOT, place)):
            for name in names:
                if name.endswith(".py") and name != "guide_window.py":
                    with open(os.path.join(here, name), encoding="utf-8") as file:
                        found.append(file.read())
    # a text can be broken over lines: "Give it to " "all kept charts"
    return re.sub(r'"\s*\n?\s*f?"', "", "\n".join(found)).casefold()


@pytest.mark.parametrize("guide", GUIDES)
def test_every_name_in_the_guide_is_in_the_app(guide):
    text = " ".join(guide_text(guide).split())      # a name may go on in the next line
    names = {name.rstrip(".,") for name in re.findall(r"“([^”]+)”", text)}
    assert len(names) > 40
    source = code()
    missing = {name for name in names if f'"{name.casefold()}' not in source}
    assert not missing


def test_every_key_in_the_guide_is_a_key_of_the_lab():
    keys = {key for key in re.findall(r"`([^`]+)`", guide_text()) if len(key) == 1}
    assert {"I", "O", "X", "W", "G"} <= keys
    known = set(re.sub(r"\s", "", " ".join(line.split("   ")[0] for line in HELP.split("\n"))))
    known |= set("123456789") | set("IOXWGCF") | {"+", "−"}
    assert keys <= known


def test_every_key_in_the_other_guide_is_a_key():
    source = code()
    keys = set(re.findall(r"`([^`]+)`", guide_text("app")))
    assert {"I", "O", "1", "F"} <= keys
    assert not {key for key in keys if f'"{key.casefold()}"' not in source}


@pytest.mark.parametrize("guide", GUIDES)
def test_the_links_and_pictures_of_the_guide_are_there(qapp, guide):
    text = guide_text(guide)
    titles = {slug(title) for title in re.findall(r"^#+ (.+)$", text, re.M)}
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if link.startswith("#show-"):
            assert link[6:] in {"lab": ("one-film", "films", "sections", "charts", "pictures"),
                                "app": ("first-steps", "lab")}[guide]
        elif link.startswith("#"):
            assert link[1:] in titles
        elif link.endswith(".md"):
            assert link[:-3] in GUIDES
        else:
            picture = QImage(os.path.join(folder("en"), link))
            assert not picture.isNull(), link


def test_the_contents_lead_to_the_text(qapp):
    window = GuideWindow()
    window.resize(900, 500)
    window.show()
    titles = [title for _, title, _ in window.headings()]
    assert "Put a word on a whole sequence" in titles and len(titles) > 15
    assert window.show_heading("If something doesn't work")
    low = window.text.verticalScrollBar().value()
    assert window.show_heading("In five minutes")
    assert 0 <= window.text.verticalScrollBar().value() < low
    assert not window.show_heading("Not there")
    window._on_link(QUrl("#" + slug("Make it yours")))
    assert window.contents.currentItem().text(0) == "Make it yours"
    window.close()


def test_finding_a_word_hides_the_other_parts(qapp):
    window = GuideWindow()
    window.show()
    window.search.setText("transparent slide")
    shown = [entry.text(0) for entry in window._entries() if not entry.isHidden()]
    assert "Make it yours" in shown and "In five minutes" not in shown
    window.search.setText("clipboard")
    assert window.text.textCursor().selectedText().casefold() == "clipboard"
    window.search.clear()
    assert not any(entry.isHidden() for entry in window._entries())
    window.close()


def test_pictures_get_as_wide_as_the_text(qapp):
    from PySide6.QtGui import QTextDocument
    window = GuideWindow()
    window.show()
    for width in (700, 1300):
        window.resize(width, 600)
        picture = window.text.loadResource(QTextDocument.ImageResource,
                                           QUrl("../pictures/one-film.png"))
        wide = picture.width() / picture.devicePixelRatio()
        assert wide <= window.text.viewport().width()
    window.close()


def test_the_ways_to_the_guide(make):                              # noqa: F811
    lab = make()
    assert "Help" in lab.page.picture.empty
    lab.show_guide("Charts")
    assert lab._guide.isVisible() and lab._guide.contents.currentItem().text(0) == "Charts"
    lab._guide._on_link(QUrl("#show-sections"))
    assert lab.pages.currentIndex() == 2
    lab._guide._on_link(QUrl("#show-nonsense"))
    assert lab.pages.currentIndex() == 2
    lab.explain("amounts")
    assert lab._methods.words.toPlainText().startswith(methods.page("amounts").title)
    lab._guide.close()


def test_a_language_without_a_guide_gets_english():
    assert folder("xx") == folder("en")


@pytest.mark.parametrize("kind", ("amounts", "connected"))
def test_the_guide_names_charts_as_they_are(kind):
    assert f"“{charts.KINDS[kind].title}”" in guide_text()


def test_the_built_app_has_the_guide():
    with open(os.path.join(ROOT, "macos.spec"), encoding="utf-8") as file:
        assert "resources/guide" in file.read()
    assert guide_window.LANGUAGE == "en"
