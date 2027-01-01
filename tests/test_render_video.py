"""Recording the 3D view, rendering moves, and the strip that makes them."""

import os
from dataclasses import replace

import cv2
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from export.time_shape import TimeShape
from processing.visible_parts import Show
from tests.conftest import finish_loading, run_interface, show_fill, wait
from ui.preview import camera_math as cm
from ui.preview import captions as text
from ui.preview import move_presets, render_video
from ui.preview.captions import Captions, FilmPlace
from ui.preview.frame_scrubber import timecode
from ui.preview.record_panel import LiveRecorder, fit_into
from ui.preview.render_dialog import RenderDialog
from ui.preview.render_video import SpinAndScan, VideoJob, VideoSettings, file_name
from ui.preview.video_recorder import CLEAR_FRAMES, FRAMES, MP4

N, W, H = 20, 64, 48
SMALL = (160, 90)


@pytest.fixture
def volume(preview3d, tmp_path):
    """20 planes: grey with a bright square that travels to the right."""
    folder = tmp_path / "planes"
    folder.mkdir()
    for i in range(N):
        picture = np.full((H, W, 3), 60 + 8 * i, np.uint8)
        picture[10:20, 2 * i:2 * i + 12] = (250, 40 + 8 * i, 30)
        Image.fromarray(picture).save(folder / f"frame_{i:06d}.png")
    preview3d.begin_scene("planes")
    preview3d.scan.set_result({
        "fill_mode": True, "frames_dir": str(folder), "source_start": 100,
        "source_step": 2, "source_video": {"fps": 24.0}})
    show_fill(preview3d, str(folder), {"width": W, "height": H, "depth": N})
    preview3d.set_output_dir(str(tmp_path / "out"))
    preview3d.set_moves(True)
    return preview3d


def render(view, films, folder, **settings):
    settings = VideoSettings(**{"size": SMALL, "fps": 24, "kind": FRAMES, **settings})
    job = VideoJob(view, view.director, films, settings, str(folder))
    job.run()
    assert not job.error
    return job


def pictures(folder):
    return [np.array(Image.open(os.path.join(folder, name)))
            for name in sorted(os.listdir(folder))]


def preset(view, name, length=1.0):
    return move_presets.make(name, view.moves_panel.scene()).stretched(length)


def state_of(view):
    return (view.camera.goal(), view.camera.is_spinning(), view.spacing(), view.opacity(),
            view.scan.on, view.scan.player.position, dict(vars(view.scan.look)),
            view.plotter.render_window.GetSize(), view.plotter.background_color.hex_rgb,
            view.plotter.suppress_rendering)


# --- rendering ---------------------------------------------------------------------

@pytest.mark.parametrize("name", list(move_presets.PRESETS))
def test_every_ready_made_move_renders(volume, tmp_path, name):
    if name == "Dissolve":
        volume.set_visible_parts(Show("bright", least=0.9, soft=1.0))
        finish_loading(volume)
    if name == "Roll up":
        volume.set_time_shape(TimeShape.of("arc"))
    job = render(volume, [preset(volume, name)], tmp_path / "a")
    found = pictures(job.saved[0])
    assert len(found) == 24 and found[0].shape == (90, 160, 3)
    # Some moves stand still at their ends, and swinging passes the middle twice
    changes = [np.abs(a.astype(int) - b).max() for a, b in zip(found, found[1:])]
    assert np.count_nonzero(changes) >= 16


def test_twice_the_same(volume, tmp_path):
    move = preset(volume, "Orbit with scan")
    first, again = (pictures(render(volume, [move], tmp_path / name).saved[0])
                    for name in ("a", "b"))
    assert all(np.array_equal(a, b) for a, b in zip(first, again, strict=True))


def test_4k_has_its_full_size(volume, tmp_path):
    volume._gpu_texture_limit = 16384  # of this Mac's window; the stand-in can't tell
    move = replace(preset(volume, "Turntable"), length=2 / 24)
    job = render(volume, [move], tmp_path / "a", size=(3840, 2160))
    assert [p.shape for p in pictures(job.saved[0])] == [(2160, 3840, 3)] * 2


def test_everything_is_put_back(volume, tmp_path):
    volume.set_scanning(True)
    volume.scan.player.go_to(7.3)
    volume.scan.update_look(mode="Falloff", ghost=0.4)
    before = state_of(volume)
    volume.plotter.render()
    picture = volume.plotter.screenshot(return_img=True).copy()
    films = [preset(volume, name) for name in ("Accordion", "Peel", "Dolly zoom")]
    render(volume, films, tmp_path / "a", background="#ffffff")
    assert state_of(volume) == before
    assert np.array_equal(volume.plotter.screenshot(return_img=True), picture)


def test_one_film_leaves_nothing_to_the_next(volume, tmp_path):
    turn = preset(volume, "Turntable")
    alone = pictures(render(volume, [turn], tmp_path / "a").saved[0])
    films = [preset(volume, "Accordion"), preset(volume, "Build up"), turn]
    after = pictures(render(volume, films, tmp_path / "b").saved[2])
    assert all(np.array_equal(a, b) for a, b in zip(alone, after, strict=True))


def test_cancelling_leaves_no_file(volume, tmp_path):
    before = state_of(volume)
    folder = tmp_path / "a"
    for kind in (MP4, FRAMES):
        job = VideoJob(volume, volume.director, [preset(volume, "Turntable", 5)],
                       VideoSettings(size=SMALL, kind=kind), str(folder))
        job.start()
        wait(lambda: job.done > 3)
        job.cancel()
        assert not job.running and job.cancelled and not job.saved
        assert os.listdir(folder) == []
        assert state_of(volume) == before


def test_a_transparent_background_keeps_the_colours(volume, tmp_path):
    move = replace(preset(volume, "Face to volume"), length=1 / 24)
    clear = pictures(render(volume, [move], tmp_path / "a", kind=CLEAR_FRAMES).saved[0])[0]
    solid = pictures(render(volume, [move], tmp_path / "b", background="#000000").saved[0])[0]
    assert clear[0, 0, 3] == 0 and clear[45, 80, 3] == 255
    inside = clear[..., 3] == 255
    assert np.abs(clear[..., :3][inside].astype(int) - solid[inside]).max() <= 1


def test_the_captions_name_the_frame_that_is_seen(volume, tmp_path, monkeypatch):
    places = []
    monkeypatch.setattr(render_video.text, "draw",
                        lambda picture, _captions, place, *_: places.append(place) or picture)
    render(volume, [preset(volume, "Scan through")], tmp_path / "a")
    seen = [place.frame for place in places]
    assert seen[0] == 100 and seen[-1] == 100 + 2 * (N - 1)
    assert set(seen) == set(range(100, 139, 2))
    assert places[5] == FilmPlace(places[5].frame, 100, 138, 24.0)


def test_spin_and_scan_as_they_are_set(volume):
    volume.set_scanning(True)
    volume.scan.player.repeat = "Loop"
    volume.scan.player.seconds = 4.0
    start = volume.camera.goal()
    volume.camera.set_spin(90, "Vertical")
    film = SpinAndScan(volume, start, 4.0)
    assert SpinAndScan.usual_length(volume, True, True) == 4.0
    assert len(film.times(25)) == 100
    assert film.evaluate(1.0).scan == pytest.approx(0.25)
    assert cm.is_close(film.evaluate(4.0).pose, start)
    assert not cm.is_close(film.evaluate(2.0).pose, start)
    still = SpinAndScan(volume, start, 4.0, spin=False, scan=False)
    assert still.evaluate(2.0).scan is None and still.evaluate(2.0).pose == start


def test_what_the_frame_shows_is_what_gets_rendered(volume, tmp_path):
    """A square picture out of the 800 x 600 view: the middle of what is seen."""
    volume.moves_panel.set_shape(1.0)
    view = cm.fit(volume.dims(), volume.camera.goal(), 1.0)
    volume.camera.jump(view)
    seen = volume.plotter.screenshot(return_img=True)[..., :3]
    film = SpinAndScan(volume, volume.director.pose_in_view(), 0.04, spin=False)
    # The stand-in's widget has another shape than its picture; ask as the program does
    film._pose = view
    job = render(volume, [film], tmp_path / "a", size=(600, 600))
    rendered = pictures(job.saved[0])[0]
    middle = seen[:, 100:700]
    assert np.abs(rendered.astype(int) - middle).mean() < 1.5


def test_the_wide_frame_fits_into_a_narrow_view(volume, monkeypatch):
    monkeypatch.setattr(volume, "aspect", lambda: 1.0)
    director = volume.director
    director.aspect = 2.0
    pose = volume.camera.goal()
    inside = director.pose_in_view()
    assert inside.parallel_scale == pytest.approx(pose.parallel_scale / 2)
    move = replace(preset(volume, "Turntable"), keyframes=(
        move_presets.Keyframe(0, inside),))
    director.begin(move)
    director.show(0)
    assert cm.is_close(volume.camera.goal(), pose)
    assert not director.camera_was_moved()


def test_a_test_gives_five_small_pictures(volume, tmp_path):
    job = VideoJob(volume, volume.director, [preset(volume, "Rise", 3)],
                   VideoSettings(size=(960, 540)), str(tmp_path / "a"), test=True)
    job.run()
    assert [p.shape for p in job.pictures] == [(270, 480, 3)] * 5
    assert not (tmp_path / "a").exists() and job.seconds_each() > 0


def test_names_of_files():
    name = file_name("Fly: in/out ü?")
    assert name.startswith("Fly_inout_ü_") and "/" not in name
    assert file_name("???").startswith("video_")


# --- captions ------------------------------------------------------------------------

def test_captions_have_the_words_of_the_source():
    place = FilmPlace(150, 100, 200, 25.0)
    title, here, credit = Captions("T", "C", number=True, timecode=True).lines(place)
    assert (title, credit) == ("T", "C")
    assert here == f"Frame 150   {timecode(150, 25.0)}"
    assert Captions(number=True).lines(None)[1] == ""


def test_captions_are_drawn_in_their_corners():
    picture = np.full((540, 960, 3), 90, np.uint8)
    captions = Captions("A title", "Somebody", timecode=True, ruler=True)
    result = text.draw(picture.copy(), captions, FilmPlace(150, 100, 200, 25.0))
    changed = (result != 90).any(axis=2)
    assert changed[20:80, 20:300].any() and changed[-90:, :400].any() and changed[-90:, 600:].any()
    assert not changed[120:400].any()
    # The mark stands in the middle of the ruler
    mark = np.abs(result.astype(int) - (224, 112, 80)).max(axis=2) < 12
    assert np.argwhere(mark)[:, 1].mean() == pytest.approx(480, abs=3)


def test_fading():
    captions = Captions(fade_in=1.0, fade_out=2.0)
    assert captions.brightness(0, 10) == 0 and captions.brightness(5, 10) == 1
    assert captions.brightness(0.5, 10) == captions.brightness(9, 10) == 0.5
    clear = np.full((4, 4, 4), 200, np.uint8)
    faded = text.draw(clear, captions, None, 0.5, 10)
    assert (faded[..., :3] == 200).all() and (faded[..., 3] == 100).all()


# --- recording live ----------------------------------------------------------------------

class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def live(volume, tmp_path):
    clock = Clock()
    recorder = LiveRecorder(volume, clock)
    recorder.start(str(tmp_path / "live.mp4"))
    assert recorder.running, recorder.error
    return recorder, clock


def film_of(path):
    film = cv2.VideoCapture(path)
    size = int(film.get(cv2.CAP_PROP_FRAME_WIDTH)), int(film.get(cv2.CAP_PROP_FRAME_HEIGHT))
    count = 0
    while film.read()[0]:
        count += 1
    film.release()
    return count, size


def test_three_seconds_are_90_pictures(volume, tmp_path):
    recorder, clock = live(volume, tmp_path)
    for i in range(1, 90):
        clock.now = i / 30
        volume.camera.jump(cm.orbit(volume.camera.goal(), 1, 0))
        wait(lambda: not recorder._recorder.is_full())
        recorder.tick()
    clock.now = 3.0
    recorder.finish()
    assert film_of(recorder.path) == (90, (800, 600))
    assert recorder.repeated == 0 and recorder.seconds() == 3.0


def test_a_slow_scene_repeats_pictures(volume, tmp_path):
    recorder, clock = live(volume, tmp_path)
    for i in range(1, 31):
        clock.now = i / 10
        recorder.tick()
    recorder.finish()
    assert film_of(recorder.path)[0] == 90
    assert recorder.repeated > 50


def test_another_volume_ends_the_recording(volume, tmp_path):
    volume.set_recording(True)
    assert volume.recorder.running and volume.bar.buttons["record"].isChecked()
    assert not volume.moves_panel.render_button.isEnabled()
    run_interface(0.2)
    volume.begin_scene("another")
    assert not volume.recorder.running
    wait(lambda: volume.recorder.path is not None)
    assert os.path.exists(volume.recorder.path)
    assert "Captures" in volume.recorder.path
    assert not volume._record_panel.isHidden()
    assert volume._record_panel.reveal_button.isVisibleTo(volume._record_panel)
    assert volume.moves_panel.render_button.isEnabled()


def test_the_handle_of_the_scan_is_not_recorded(volume, tmp_path):
    volume.set_scanning(True)
    recorder, _ = live(volume, tmp_path)
    assert volume.scan.show_handle(False) is False
    recorder.finish()
    assert volume.scan.show_handle(True) is True


def test_pictures_of_another_size_get_bars():
    wide = np.full((50, 200, 3), 255, np.uint8)
    result = fit_into(wide, (100, 100))
    assert result.shape == (100, 100, 3)
    assert (result[38:62] == 255).all() and not result[:37].any() and not result[63:].any()


# --- the strip ------------------------------------------------------------------------------

def orbit(volume, degrees):
    volume.camera.jump(cm.orbit(volume.camera.goal(), degrees, 0))


def test_views_become_keyframes_one_after_the_other(volume):
    panel = volume.moves_panel
    seen = []
    for _ in range(3):
        seen.append(volume.camera.goal())
        panel.add_keyframe()
        orbit(volume, 40)
    move = panel.move_now
    assert [k.t for k in move.keyframes] == [0, 2.5, 5]
    for i, pose in enumerate(seen):
        panel.choose(i)
        assert cm.is_close(volume.camera.goal(), pose)
    panel.seek(1.25)
    assert not cm.is_close(volume.camera.goal(), seen[0])


def test_a_view_placed_by_hand_waits_for_its_keyframe(volume):
    panel = volume.moves_panel
    panel.add_keyframe()
    orbit(volume, 60)
    placed = volume.camera.goal()
    panel.seek(7.0)
    assert volume.camera.goal() == placed
    panel.add_keyframe()
    assert [k.t for k in panel.move_now.keyframes] == [0, 7]


def test_keyframes_hold_what_the_volume_looks_like(volume):
    panel = volume.moves_panel
    volume.set_scanning(True)
    volume.scan.player.go_to(5)
    volume.set_spacing(2.0)
    volume._opacity_slider.setValue(60)
    panel.add_keyframe()
    keyframe = panel.move_now.keyframes[0]
    assert (keyframe.scan, keyframe.spacing, keyframe.opacity) == (
        pytest.approx(5 / (N - 1)), 2.0, 0.6)


def test_undo_goes_back_one_change_at_a_time(volume):
    panel = volume.moves_panel
    panel.use_preset("Swing")
    made = panel.move_now
    panel.choose(1)
    panel.delete_keyframe()
    panel.length.setValue(20)
    assert len(panel.move_now.keyframes) == 3 and panel.move_now.length == 20
    panel.undo()
    panel.undo()
    assert panel.move_now == made
    panel.undo()
    assert not panel.move_now.keyframes and not panel.undo_button.isEnabled()


def test_closing_the_strip_puts_the_view_back(volume):
    before = state_of(volume)
    volume.moves_panel.use_preset("Peel")
    volume.moves_panel.seek(4.0)
    assert volume.scan.on
    volume.set_moves(False)
    assert state_of(volume) == before
    assert volume.moves_panel.isHidden() and not volume.bar.buttons["moves"].isChecked()


def test_playing_follows_the_clock(volume):
    panel = volume.moves_panel
    panel._clock = clock = Clock()
    panel.use_preset("Scan through")
    panel.play()
    clock.now = 4.0
    panel._tick()
    assert volume.scan.part() == pytest.approx(0.5)
    clock.now = 9.0
    panel._tick()
    assert not panel.is_playing() and volume.scan.part() == 1.0


def test_dragging_copying_and_deleting_on_the_timeline(volume):
    volume.resize(900, 700)
    volume.show()
    panel, line = volume.moves_panel, volume.moves_panel.timeline
    panel.use_preset("Swing")

    def at(t):
        return line.rect().center().__class__(round(line.x_of(t)), 18)
    QTest.mousePress(line, Qt.LeftButton, Qt.NoModifier, at(2))
    QTest.mouseMove(line, at(2.6))
    QTest.mouseMove(line, at(3))
    QTest.mouseRelease(line, Qt.LeftButton, Qt.NoModifier, at(3))
    times = [k.t for k in panel.move_now.keyframes]
    assert times == [0, pytest.approx(3, abs=0.02), 4, 6]
    panel.undo()
    assert [k.t for k in panel.move_now.keyframes] == [0, 2, 4, 6]
    QTest.mousePress(line, Qt.LeftButton, Qt.AltModifier, at(2))
    QTest.mouseMove(line, at(5))
    QTest.mouseRelease(line, Qt.LeftButton, Qt.AltModifier, at(5))
    keyframes = panel.move_now.keyframes
    assert len(keyframes) == 5 and keyframes[3].pose == keyframes[1].pose
    QTest.keyClick(line, Qt.Key_Delete)
    assert [k.t for k in panel.move_now.keyframes] == [0, 2, 4, 6]


def test_moves_are_saved_by_name_and_fit_another_volume(volume, isolated_user_files, make_frames):
    panel = volume.moves_panel
    panel.use_preset("Turntable")
    panel.save("My turn")
    assert (isolated_user_files / ".kinovolume_moves.json").exists()
    folder, dims = make_frames(count=60, folder="longer")
    volume.begin_scene("longer")
    volume.scan.set_result({"fill_mode": True, "frames_dir": folder})
    show_fill(volume, folder, dims)
    panel.load("My turn")
    assert panel.move_now.dims == volume.dims()
    middle = np.divide(volume.dims(), 2)
    assert np.allclose(volume.camera.goal().focal, middle, atol=0.5)


def test_moves_that_make_no_sense_are_disabled(preview3d):
    size = 32
    faces = {name: np.zeros((size, size, 3), np.uint8)
             for name in ("front", "back", "left", "right", "top", "bottom")}
    preview3d.display_cuboid(faces, {"width": size, "height": size, "depth": size})
    preview3d.set_moves(True)
    menu = preview3d.moves_panel.presets_button.menu()
    preview3d.moves_panel._fill_presets(menu)
    actions = {action.text(): action for action in menu.actions()}
    assert actions["Turntable"].isEnabled()
    assert not actions["Accordion"].isEnabled() and "Fill" in actions["Accordion"].toolTip()


# --- the dialog -------------------------------------------------------------------------------

def test_the_dialog_renders_what_was_chosen(volume):
    volume.show()
    panel = volume.moves_panel
    panel.use_preset("Turntable")
    panel.length.setValue(0.5)
    panel.open_dialog()
    dialog = panel.dialog
    assert isinstance(dialog, RenderDialog) and dialog.films() == [panel.move_now]
    dialog.size_box.setItemData(dialog.size_box.currentIndex(), SMALL)
    dialog.title.setText("Hello")
    before = state_of(volume)
    dialog.start(test=True)
    wait(lambda: not dialog.job.running)
    assert not dialog.strip.pixmap().isNull() and "about" in dialog.status.text()
    dialog.start()
    wait(lambda: not dialog.job.running)
    assert film_of(dialog.job.saved[0])[0] == 12, dialog.status.text()
    assert not dialog.reveal_button.isHidden()
    assert state_of(volume) == before
    assert panel.settings.captions.title == "Hello"
    dialog.reject()
    assert panel.dialog is None


def test_a_new_volume_stops_the_dialog(volume, tmp_path):
    panel = volume.moves_panel
    panel.use_preset("Turntable")
    panel.open_dialog()
    dialog = panel.dialog
    dialog.start()
    job = dialog.job
    wait(lambda: job.done > 1, 20)
    volume.begin_scene("another")
    assert job.cancelled and panel.dialog is None
    assert os.listdir(tmp_path / "out" / "Captures") == []


def test_another_size_changes_the_frame_and_the_ready_made_move(volume):
    volume.show()
    panel = volume.moves_panel
    panel.use_preset("Turntable")
    wide = panel.move_now
    panel.open_dialog()
    panel.dialog.size_box.setCurrentIndex(3)
    assert panel.frame.currentText() == "Vertical 9:16"
    assert volume.director.aspect == pytest.approx(9 / 16)
    assert panel.move_now.keyframes[0].pose.distance > wide.keyframes[0].pose.distance
    panel.dialog.reject()
