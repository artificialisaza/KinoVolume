"""The README and the pages in docs/ point to what is there, and name what is on screen."""

import html
import os
import re
from urllib.parse import unquote

import pytest

from tests.lab_ui.test_guide import ROOT, code, names_in
from ui.guide_window import slug

PAGES = ("README.md", "docs/reference.md", "docs/images/README.md")
_MOST = 15_000_000                              # bytes of all pictures that the scripts make


def read(page):
    with open(os.path.join(ROOT, page), encoding="utf-8") as file:
        return file.read()


def without_code(text):
    return re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)


def links(text):
    text = without_code(text)
    return re.findall(r"\]\(([^)\s]+)\)", text) + [
        html.unescape(place) for place in re.findall(r'(?:src|href)="([^"]+)"', text)]


def anchors(text):
    return {slug(title) for title in re.findall(r"^#+ (.+)$", without_code(text), re.M)}


@pytest.mark.parametrize("page", PAGES)
def test_every_link_leads_somewhere(page):
    here = os.path.dirname(os.path.join(ROOT, page))
    wrong = []
    for link in links(read(page)):
        if re.match(r"https?://", link):
            continue
        path, _, part = unquote(link).partition("#")
        there = os.path.normpath(os.path.join(here, path)) if path else os.path.join(ROOT, page)
        if not os.path.exists(there) or part and part not in anchors(read(there)):
            wrong.append(link)
    assert not wrong


@pytest.mark.parametrize("page", PAGES)
def test_every_picture_says_what_is_seen(page):
    text = read(page)
    said = re.findall(r"!\[([^\]]*)\]", text) + [
        (re.findall(r'alt="([^"]*)"', picture) or [""])[0]
        for picture in re.findall(r"<img [^>]+>", text)]
    assert all(said)


@pytest.mark.parametrize("page", ("README.md", "docs/reference.md"))
def test_every_name_is_in_the_app(page):
    source = code()
    missing = {name for name in names_in(without_code(read(page)))
               if f'"{name.casefold()}' not in source}
    assert missing <= {"not known"}             # a meaning, not a name


def test_the_pictures_are_used_and_small():
    folder = os.path.join(ROOT, "docs", "images", "readme")
    names, text = os.listdir(folder), read("README.md")
    assert not [name for name in names if name not in text]
    assert sum(os.path.getsize(os.path.join(folder, name)) for name in names) < _MOST
