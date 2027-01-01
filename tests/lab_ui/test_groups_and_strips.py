import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from lab import coding, compare, stats
from tests.conftest import wait
from tests.lab_ui.conftest import with_shots
from ui.lab import actions
from ui.lab.choices import CHOSEN, FILMS, Section, open_section, sections_of
from ui.lab.groups_panel import GroupsPanel
from ui.lab.sections_view import SectionsView
from ui.lab.strips import StripsView

COLOR = "#0072b2"


@pytest.fixture
def theme(session, film_files):
    """A 2 s section of the first film (25 fps) and a 4 s one of the second (10 fps)."""
    first = session.source_id
    second = session.add_film(film_files[1])
    session.show_film(first)
    group = coding.add_theme(session.history, "Hands", [
        coding.span_member(first, 10, 60), coding.span_member(second, 5, 45)])
    return session.history.change(group.id, color=COLOR)


@pytest.fixture
def show(session):
    shown = []

    def make(kind, size=(700, 480)):
        widget = kind(session)
        widget.resize(*size)
        widget.show()
        shown.append(widget)
        return widget
    yield make
    for widget in shown:
        widget.close()
        if hasattr(widget, "close_reader"):
            assert widget.close_reader()


def texts(table):
    return [[table.item(row, column).text() for column in range(table.columnCount())]
            for row in range(table.rowCount())]


def has_color(widget, place, color=COLOR):
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return any(image.pixelColor(int((place.x() + dx) * ratio), int((place.y() + dy) * ratio))
               .name() == color for dx in (-3, 0, 3, 6) for dy in (-2, -1, 0, 1, 2))


class TestGroups:
    def test_the_numbers_are_those_of_lab(self, session, show):
        shots = with_shots(session, 20)
        actions.halves(session)
        panel = show(GroupsPanel).compare
        first, second = (stats.describe(stats.lengths(session.project, part))
                         for part in (shots[:3], shots[3:]))
        found = {row[0]: row[1:] for row in texts(panel.numbers)}
        assert found["ASL (mean length), s"][:2] == [f"{first.asl:.4f}", f"{second.asl:.4f}"]
        assert found["Sections"] == ["3", "3", "0", "× 1.00"]
        session.history.change(shots[5].id, start=110)
        found = {row[0]: row[1:] for row in texts(panel.numbers)}
        assert found["Total time, s"][2] == "−0.4000"

    def test_each_film_has_its_row(self, session, theme, show):
        panel = show(GroupsPanel).compare
        rows = texts(panel.films)
        assert [row[0] for row in rows] == ["first.mp4", "second.mp4"]
        assert [row[3] for row in rows] == ["2.000 s", "4.000 s"]
        assert "2 films" in panel.warning.text()

    def test_a_tick_shows_one_theme_alone(self, session, theme, show):
        groups = show(GroupsPanel).groups
        entry = groups.tree.topLevelItem(0)
        entry.setCheckState(0, Qt.Checked)
        assert session.highlight == {theme.id}
        session.set_highlight(())
        assert entry.checkState(0) == Qt.Unchecked

    def test_codes_and_keys_stay_different(self, session, show):
        first = coding.add_theme(session.history, "One")
        second = coding.add_theme(session.history, "Two")
        tree = show(GroupsPanel).groups.tree
        tree.topLevelItem(1).setText(1, first.code)
        assert session.project.groups[second.id].code == second.code
        assert tree.topLevelItem(1).text(1) == second.code
        tree.topLevelItem(1).setText(2, "h")
        assert session.project.groups[second.id].key == "H"
        assert actions.key_of_theme(session, "h") is True

    def test_new_and_delete(self, session, show):
        shots = with_shots(session)
        groups = show(GroupsPanel).groups
        session.select(shots[1].id, shots[2].id)
        groups.new()
        assert len(groups.chosen_ids()) == 1
        session.select()
        groups.choose_sections()
        assert session.selection == (shots[1].id, shots[2].id)
        groups.delete()
        assert not session.project.groups and len(session.project.shots) == 4

    def test_bars_on_one_scale(self, session, theme, show):
        panel = show(GroupsPanel, (380, 900)).compare
        panel.bars.grab()
        (first, _), (second, section) = panel.bars._places
        pairs = panel.bars._groups[0][0]
        assert pairs[1][1].end == pytest.approx(2 * pairs[0][1].end)
        QTest.mouseClick(panel.bars, Qt.LeftButton, Qt.NoModifier, second.center().toPoint())
        assert session.source_id == section.source and session.cursor.frame == 5


class TestStrips:
    def test_both_films_show_the_theme_in_its_colour(self, session, theme, show):
        canvas = show(StripsView).canvas
        sections = sections_of(session, theme.id)
        for section in sections:
            assert has_color(canvas, canvas.place_of(section))
        areas = {section.source: area.width() for area, _, section in canvas._areas()}
        first, second = (areas[section.source] for section in sections)
        assert second == pytest.approx(2 * first)       # 4 s and 2 s

    def test_in_percent_both_films_are_as_long(self, session, theme, show):
        view = show(StripsView)
        view.scale.setCurrentIndex(1)
        widths = [source.frame_count * view.canvas._scale(source)
                  for source in session.project.sources.values()]
        assert widths[0] == pytest.approx(widths[1])

    def test_a_double_click_and_return_open_a_section(self, session, theme, show):
        view = show(StripsView)
        opened = []
        view.opened.connect(opened.append)
        section = sections_of(session, theme.id)[1]
        place = view.canvas.place_of(section).toPoint()
        QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier, place)
        assert not opened and view.canvas.focus == theme.id
        QTest.mouseDClick(view.canvas, Qt.LeftButton, Qt.NoModifier, place)
        QTest.keyClick(view.canvas, Qt.Key_Left)
        QTest.keyClick(view.canvas, Qt.Key_Return)
        assert opened == [section, sections_of(session, theme.id)[0]]
        open_section(session, section)
        assert session.source_id == section.source and session.cursor.frame == 5
        assert session.marks == (5, 45)

    def test_sections_in_two_themes_have_two_lines(self, session, theme, show):
        other = coding.add_theme(session.history, "Light", theme.members[:1])
        canvas = show(StripsView).canvas
        areas = [(group.id, area.y()) for area, group, section in canvas._areas()
                 if section.source == theme.members[0].source]
        assert {entry[0] for entry in areas} == {theme.id, other.id}
        assert areas[0][1] != areas[1][1]
        session.set_highlight({other.id})
        assert [group.id for _, group, _ in canvas._areas()] == [other.id]


class TestSections:
    def test_4_seconds_are_twice_as_deep_as_2(self, session, theme, show):
        view = show(SectionsView)
        view.show_key(theme.id)
        canvas = view.canvas
        lengths = []
        for index, section in enumerate(canvas.sections):
            block = canvas.block(index)
            first, last = block.place(section.start, 0, 0), block.place(section.end, 0, 0)
            lengths.append((last - first).manhattanLength())
        assert lengths[1] == pytest.approx(2 * lengths[0])
        view.equal.setCurrentIndex(1)
        view.equal.activated.emit(1)
        assert canvas._sizes[0][2] == canvas._sizes[1][2]

    def test_they_are_read_and_have_the_colour(self, session, theme, show):
        view = show(SectionsView)
        view.show_key(theme.id)
        view.canvas.grab()
        wait(lambda: not view.loader.is_reading())
        canvas = view.canvas
        for index, section in enumerate(canvas.sections):
            volume = view.loader.volume(canvas._place(section))
            assert volume.done.all()
            block = canvas.block(index)
            corner = block.place(section.end, *block.picture)
            assert has_color(canvas, corner)

    def test_playing_together_in_seconds(self, session, theme, show):
        view = show(SectionsView)
        view.show_key(theme.id)
        view._go_to(1.0)
        assert [view.canvas.front(section) for section in view.canvas.sections] == [35, 15]
        view._go_to(3.0)
        assert [view.canvas.front(section) for section in view.canvas.sections] == [59, 35]
        view.play.setChecked(True)
        wait(lambda: not view.play.isChecked())
        assert view.canvas.played == pytest.approx(4.0)

    def test_only_12_are_loaded(self, session, show):
        session.history.add(*[coding.Shot(source=session.source_id, start=start, end=start + 4)
                              for start in range(0, 120, 4)])
        view = show(SectionsView, (1500, 1200))
        view.show_key(session.source_id)
        view.canvas.grab()
        assert len(view.canvas.sections) == 30 and len(view.loader._wanted) == 12

    def test_choosing_one_of_the_chosen_keeps_the_others(self, session, show):
        shots = with_shots(session)
        view = show(SectionsView)
        session.select(shots[0].id, shots[2].id)
        view.show_key(CHOSEN)
        QTest.mouseClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                         view.canvas.cell(1).center().toPoint())
        assert session.selection == (shots[2].id,) and len(view.canvas.sections) == 2
        session.select(shots[3].id)
        assert [section.item for section in view.canvas.sections] == [shots[3].id]

    def test_whole_films(self, session, theme, show):
        view = show(SectionsView)
        view.show_key(FILMS)
        assert [section.end for section in view.canvas.sections] == [120, 60]
        opened = []
        view.opened.connect(opened.append)
        QTest.mouseDClick(view.canvas, Qt.LeftButton, Qt.NoModifier,
                          view.canvas.cell(1).center().toPoint())
        assert opened == [Section(theme.members[1].source, 0, 60)]

    def test_equal_size_is_that_of_lab(self, session, theme):
        spans = [section.span for section in sections_of(session, theme.id)]
        sizes = compare.box_sizes(session.project, spans)
        assert sizes[1][2] == 2 * sizes[0][2]
