import json

import pytest

from lab import LabError, codebooks, coding
from lab.history import History
from lab.model import Member
from tests.lab.projects import two_films


@pytest.fixture
def history():
    return History(two_films())


def spans(project, track="scale", source="A"):
    return [(item.start, item.end, item.category) for item in project.in_source(
        "annotations", source) if item.track == track]


class TestSections:
    def test_new_section_takes_its_time_from_the_others(self, history):
        coding.code_spans(history, "scale", [("A", 100, 320)], "close")
        assert spans(history.project) == [
            (0, 100, "long"), (100, 320, "close"), (320, 350, "close")]
        assert history.undo() == "Label “Close”"
        assert spans(history.project) == [(0, 310, "long"), (310, 350, "close")]

    def test_inside_another_one(self, history):
        coding.code_spans(history, "scale", [("A", 100, 200)], "close")
        assert spans(history.project)[:3] == [
            (0, 100, "long"), (100, 200, "close"), (200, 310, "long")]

    def test_same_span_keeps_its_note(self, history):
        item, = coding.code_spans(history, "scale", [("A", 0, 310)], "close")
        assert (item.id, item.category, item.note) == ("a1", "close", "Größe, “x”")

    def test_free_text(self, history):
        item, = coding.code_spans(history, "notes", [("A", 5, 9)], label="rain")
        assert (item.label, item.category) == ("rain", "")

    def test_edge_stops_at_the_neighbour(self, history):
        item = history.project.annotations["a2"]
        assert coding.room_for(history.project, item, 290, 400) == (310, 400)
        assert coding.room_for(history.project, item, 10, 20) == (310, 350)


class TestWords:
    def test_new_word(self, history):
        word = coding.add_category(history, "scale", "Medium")
        assert word.key == "3" and word.color not in ("", "#e06040")
        assert coding.category_for_key(history.project, "scale", "3") is word
        assert coding.category_for_key(history.project, "scale", "9") is None
        history.undo()
        assert word.id not in history.project.categories

    def test_twice_the_same(self, history):
        with pytest.raises(LabError, match="already"):
            coding.add_category(history, "scale", "Long")

    def test_uses(self, history):
        assert coding.uses(history.project, "long") == 1

    def test_track_names_differ(self, history):
        assert coding.add_track(history, "scale").name == "scale 2"


class TestThemes:
    def test_codes(self, history):
        codes = [coding.add_theme(history).code for _ in range(28)]
        assert codes[0] == "A" and codes[-1] == "AC" and "R" not in codes
        assert len(set(codes)) == 28

    def test_in_and_out(self, history):
        project = history.project
        member = coding.member_for(project.annotations["a1"])
        assert coding.toggle(history, "river", [member])
        assert coding.put_in(history, "river", [member, coding.span_member("B", 240, 480)]) == 0
        assert [group.id for group in coding.themes_of(project, project.annotations["a1"])] == [
            "river"]
        assert [entry[1:] for entry in coding.theme_spans(project, "A")] == [(0, 310), (0, 310)]
        assert not coding.toggle(history, "river", [member])
        assert len(project.groups["river"].members) == 2

    def test_measurement_as_a_member(self, history):
        assert coding.member_for(history.project.measurements["m1"]) == Member(
            "measurement", "A", "m1", 10, 111)


class TestCodebooks:
    def test_starter(self, history):
        tracks = codebooks.add(history, codebooks.starter())
        assert [track.name for track in tracks] == ["Shot scale", "Camera movement"]
        assert coding.category_for_key(history.project, tracks[0].id, "2").name == "Medium"
        history.undo()
        assert tracks[0].id not in history.project.tracks

    def test_round_trip_into_another_project(self, history, tmp_path):
        path = str(tmp_path / "words.kvcodebook")
        codebooks.save(history.project, path)
        text = json.loads((tmp_path / "words.kvcodebook").read_text())
        assert "annotations" not in text
        other = History(type(history.project)())
        codebooks.add(other, codebooks.load(path))
        assert codebooks.to_document(other.project) == text

    def test_known_track_gets_only_new_words(self, history):
        document = codebooks.to_document(history.project, ["scale"])
        document["tracks"][0]["categories"] += [{"name": "Medium", "key": "1"}]
        codebooks.add(history, document)
        track = history.project.tracks["scale"]
        words = [history.project.categories[entry] for entry in track.categories]
        assert [(word.name, word.key) for word in words] == [
            ("Close", "1"), ("Long", "2"), ("Medium", "")]

    @pytest.mark.parametrize("text", ("", "[]", '{"format": "x"}'))
    def test_other_files(self, tmp_path, text):
        (tmp_path / "a").write_text(text)
        with pytest.raises(LabError, match="isn't a KinoVolume codebook"):
            codebooks.load(str(tmp_path / "a"))

    def test_incomplete_one_changes_nothing(self, history):
        before = len(history.project.tracks)
        with pytest.raises(LabError, match="incomplete"):
            codebooks.add(history, {"tracks": [{"name": "x"}, {}]})
        assert len(history.project.tracks) == before
