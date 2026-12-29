"""Every number in the Lab is explained."""

import re

import pytest

from lab import charts, methods
from lab.model import GEOMETRY
from lab.pictures import KINDS, STILLS
from lab.sound import MEASURES
from lab.stats import Stats

STATISTICS = {"count": "shots", "total": "duration_s"}


@pytest.mark.parametrize("name", [*MEASURES, *GEOMETRY, *charts.KINDS, "asl", "msl", "sd",
                                  "variation", "trend", "moving_average", "rank_correlation",
                                  *(kind for kind in KINDS if kind not in STILLS), "stills",
                                  "hue", "coverage", "overlap", "matrix", "difference", "shots",
                                  "sound_found", "people_found", "things_found"])
def test_there_is_a_page(name):
    page = methods.page(name)
    assert page is not None
    for part in (page.title, page.meaning, page.formula, page.misleads):
        assert part and "  " not in part
    for part in (page.meaning, page.formula, page.misleads):
        assert part.endswith((".", ".”")), part


def test_every_statistic_of_shots_has_one():
    names = set(Stats.__dataclass_fields__)
    missing = [name for name in names if methods.page(STATISTICS.get(name, name)) is None]
    assert missing == []


def test_nothing_else_has():
    assert methods.page("theme=river") is None


def test_the_citation_is_that_of_the_file():
    with open("CITATION.cff", encoding="utf-8") as file:
        words = file.read()
    version = re.search(r'^version: "(.*)"', words, re.M)[1]
    year = re.search(r"^  year: (\d+)", words, re.M)[1]
    url = re.search(r'^url: "(.*)"', words, re.M)[1]
    name = re.search(r'family-names: "(.*)"', words)[1]
    for part in (f"version {version}", f"({year})", url, name, "i2ADS"):
        assert part in methods.CITATION
    assert methods.CITATION in methods.text()
