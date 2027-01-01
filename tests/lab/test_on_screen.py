"""From what the two networks saw to sections; the rows here are made up."""

import numpy as np
import pytest

from lab import coding, on_screen
from lab.history import History
from lab.model import Shot, SourceRef
from tests.lab.projects import FILM, project_with

FILMS = SourceRef(id="A", **FILM)                       # 1000 frames, 25 a second: 40 s
FRAMES = range(6, 1000, 12)                             # as the finder does: 84 pictures


def rows(*runs):
    """``(first frame, end, {"faces": [...], "people": [...]})``; the rest shows nothing."""
    made = []
    for frame in FRAMES:
        seen = {}
        for first, end, what in runs:
            if first <= frame < end:
                seen.update(what)
        made.append(on_screen.row(frame, seen.get("faces", ()), seen.get("people", ())))
    return np.array(made)


def things(*runs):
    """``(first frame, end, score of a vehicle, that of an animal)``."""
    made = np.zeros((len(FRAMES), 3), np.float32)
    made[:, 0] = FRAMES
    for first, end, *scores in runs:
        made[(made[:, 0] >= first) & (made[:, 0] < end), 1:1 + len(scores)] = scores
    return made


def vehicles(*runs, spans=(), **kwargs):
    return words(on_screen.stretches_of_things(things(*runs), FILMS, spans, **kwargs)["vehicles"])


def words(found):
    return [(start, end, word) for start, end, word, _ in found]


def scale(*runs, spans=((0, 500), (500, 1000)), **kwargs):
    return words(on_screen.stretches(rows(*runs), FILMS, spans, **kwargs)["scale"])


def test_a_row_keeps_the_best_and_the_rest_stays_empty():
    found = on_screen.row(7, [(0.5, 0.1), (0.9, 0.2)], [(0.3 + n / 100, 1) for n in range(9)])
    assert found[:5] == pytest.approx([7, 0.9, 0.2, 0.5, 0.1])
    assert len(found) == on_screen.WIDTH and found[-2:] == pytest.approx([0.34, 1])


def test_a_section_reaches_half_way_to_the_next_picture():
    found = on_screen.stretches_of_things(things((300, 600, 0.6)), FILMS)
    (start, end, word, sure), = found["vehicles"]
    assert (start, end, word) == (300, 600, "vehicles") and sure == pytest.approx(0.6)
    assert not found["animals"]


def test_a_section_ends_at_the_cut_and_not_beside_it():
    seen = rows((305, 700, {"people": [(0.6, 0.2)]}))
    found = on_screen.stretches(seen, FILMS, [(0, 301), (301, 697), (697, 1000)])
    assert words(found["people"]) == [(301, 697, "people")]


def test_from_the_first_to_the_last_frame():
    found = on_screen.stretches_of_things(things((0, 1000, 0, 0.9)), FILMS)
    assert words(found["animals"]) == [(0, 1000, "animals")]


def test_who_looks_away_for_a_moment_stays_but_not_over_a_cut():
    seen = rows((100, 300, {"people": [(0.6, 0.2)]}), (324, 500, {"people": [(0.6, 0.2)]}))
    assert len(on_screen.stretches(seen, FILMS)["people"]) == 1
    assert len(on_screen.stretches(seen, FILMS, [(0, 310), (310, 1000)])["people"]) == 2


def test_one_picture_alone_counts_only_if_the_shot_has_no_other():
    assert not vehicles((390, 391, 0.6))
    assert vehicles((390, 391, 0.6), spans=[(0, 380), (380, 395), (395, 1000)]) == [
        (380, 395, "vehicles")]


def test_what_is_there_stays_until_it_is_clearly_weaker():
    assert vehicles((100, 200, 0.6), (200, 400, 0.4), (600, 800, 0.4)) == [(96, 396, "vehicles")]


def test_how_many_faces():
    def faces(*scores):
        return {"faces": [(score, 0.2) for score in scores]}
    seen = rows((0, 240, faces(0.9)), (240, 480, faces(0.9, 0.8)), (480, 490, faces(0.9)),
                (490, 720, faces(0.9, 0.8)), (720, 1000, faces(0.9, 0.9, 0.9, 0.8, 0.8)))
    # the row where the second one looked away doesn't make a section of its own
    assert words(on_screen.stretches(seen, FILMS)["faces"]) == [
        (0, 240, "one"), (240, 720, "two"), (720, 1000, "more")]


def test_who_has_a_face_is_a_person():
    seen = rows((0, 480, {"faces": [(0.9, 0.2)]}))
    assert words(on_screen.stretches(seen, FILMS)["people"]) == [(0, 480, "people")]


@pytest.mark.parametrize("height, word", [(0.5, "close"), (0.31, "close"), (0.2, "medium"),
                                          (0.05, "long")])
def test_the_largest_face_says_how_near_a_shot_is(height, word):
    assert scale((0, 500, {"faces": [(0.75, height), (0.9, 0.01)]})) == [(0, 500, word)]


def test_without_a_face_the_person_says_it():
    def person(width):
        return {"people": [(0.6, width)]}
    assert scale((0, 500, person(0.7)), (500, 1000, person(0.2))) == [
        (0, 500, "medium"), (500, 1000, "long")]


def test_a_shot_that_shows_nobody_has_no_scale():
    assert scale() == []
    # and one where somebody passes at the end neither
    assert scale((400, 500, {"people": [(0.6, 0.7)]})) == []


def test_without_shots_there_is_no_scale():
    assert scale((0, 500, {"faces": [(0.9, 0.5)]}), spans=()) == []


def test_the_three_sensitivities():
    runs = (0, 200, 0.7), (300, 500, 0.55), (600, 800, 0.4)
    assert [len(vehicles(*runs, sensitivity=name)) for name in ("few", "normal", "many")] == [
        1, 2, 3]


def test_a_film_without_a_single_picture():
    nothing = np.zeros((0, on_screen.WIDTH), np.float32)
    assert not any(on_screen.stretches(nothing, FILMS).values())
    assert not any(on_screen.stretches_of_things(nothing, FILMS).values())


# -- in the project ---------------------------------------------------------------------


@pytest.fixture
def history():
    return History(project_with(FILMS, *(
        Shot(id=f"s{start}", source="A", start=start, end=start + 500) for start in (0, 500))))


SEEN = ((0, 500, {"faces": [(0.9, 0.5)], "people": [(0.6, 0.9)]}),
        (500, 1000, {"people": [(0.6, 0.2)]}))


def test_tracks_with_their_words(history):
    made = on_screen.put(history, "A", rows(*SEEN))
    assert made == {"faces": 1, "scale": 2, "people": 1}
    project = history.project
    assert [track.name for track in project.tracks.values()] == [
        "Faces", "Shot scale", "People"]
    said = {(item.start, item.end, project.categories[item.category].name)
            for item in project.annotations.values()}
    assert {(0, 500, "Close-up"), (500, 1000, "Long"), (0, 500, "One face"),
            (0, 1000, "People")} == said
    assert {item.origin for item in project.annotations.values()} == {"auto"}
    project.check_all()
    assert history.undo() == "Find faces, people and things" and not project.tracks


def test_things_have_their_own_tracks(history):
    on_screen.put(history, "A", rows(*SEEN), ["people"])
    assert on_screen.put_things(history, "A", things((500, 1000, 0.7, 0.3))) == {
        "animals": 0, "vehicles": 1}
    assert [track.name for track in history.project.tracks.values()] == ["People", "Vehicles"]
    assert "YOLOX" in list(history.project.tracks.values())[1].note


def test_renamed_words_are_found_again(history):
    on_screen.put(history, "A", rows(*SEEN), ["scale"])
    (track,) = history.project.tracks.values()
    word = next(entry for entry in history.project.categories.values()
                if entry.name == "Close-up")
    history.change(word.id, name="Big")
    history.change(track.id, name="How near", categories=tuple(reversed(track.categories)))
    coding.confirm(history, [item.id for item in history.project.annotations.values()
                             if item.category != word.id])
    assert on_screen.put(history, "A", rows(*SEEN), ["scale"]) == {"scale": 1}
    assert len(history.project.categories) == 3 and len(history.project.tracks) == 1
    assert len(history.project.annotations) == 2
    assert history.project.categories[word.id].name == "Big"


def test_nothing_found_leaves_no_empty_track(history):
    assert set(on_screen.put(history, "A", rows()).values()) == {0}
    assert not history.project.tracks and not history.has_changes()


def test_the_scale_needs_shots(history):
    assert on_screen.has_shots(history.project, "A")
    assert not on_screen.has_shots(project_with(FILMS), "A")
