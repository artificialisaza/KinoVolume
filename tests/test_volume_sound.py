"""The sound of the film beside the volume in the 3D view."""

import numpy as np
import pytest
from PIL import Image

from export.time_shape import TimeShape
from models.time_map import TimeMap
from tests.conftest import show_fill, wait
from tests.test_sound_picture import beep
from ui.preview import camera_math as cm
from ui.preview import look as looks
from ui.preview.sound_picture import KINDS
from ui.preview.sound_wall import ABOVE, GROUND_LEFT, PLACES, UPRIGHT_LEFT, edges
from ui.preview.volume_sound import clock_of
from utils.find_video import describe_video

N, W, H = 60, 64, 48
FIRST, STEP = 100, 2                    # frame of the film in the first plane, and to the next


def result_of(folder="", video=None):
    return {"fill_mode": True, "frames_dir": str(folder) or "planes", "output_dir": str(folder),
            "frames_processed": N, "source_start": FIRST, "source_step": STEP,
            "source_video": video}


def hear(view, first, last):
    """As if the film had one tone from frame *first* to *last* and nothing else."""
    view.sound.on = True
    view.sound._sound = beep(first, last, frames=300)
    view._draw_sound()


@pytest.fixture
def filled(preview3d, tmp_path):
    folder = tmp_path / "planes"
    folder.mkdir()
    for index in range(N):
        Image.fromarray(np.full((H, W, 3), (0, 0, 200), np.uint8)).save(
            folder / f"frame_{index:06d}.png")
    preview3d.begin_scene("planes")
    result = result_of(folder)
    preview3d.scan.set_result(result)
    preview3d.sound.set_result(result)
    show_fill(preview3d, str(folder), {"width": W, "height": H, "depth": N})
    return preview3d


@pytest.fixture
def hollow(preview3d):
    """A box without planes, of the same film."""
    face = np.full((H, W, 3), 90, np.uint8)
    long, wide = np.full((H, N, 3), 90, np.uint8), np.full((N, W, 3), 90, np.uint8)
    preview3d.begin_scene("hollow")
    result = {"processing_mode": "Cuboid", "face_paths": {"front": ""}, "frames_processed": N,
              "initial_frame": FIRST, "sampling_rate": STEP}
    preview3d.sound.set_result(result)
    preview3d.display_cuboid({"front": face, "back": face, "left": long, "right": long,
                              "top": wide, "bottom": wide},
                             {"width": W, "height": H, "depth": N})
    return preview3d


def solid_along_time(view, count=120):
    """Which parts of the surface can be seen, from the first moment to the last."""
    actor, = view.sound.wall.actors()
    image = actor.GetTexture().GetInput()
    wide, high, _ = image.GetDimensions()
    pixels = np.frombuffer(image.GetPointData().GetScalars(), np.uint8).reshape(high, wide, 4)
    columns = (pixels[..., 3] > 127).any(axis=0)
    return columns[(np.arange(count) + 0.5).astype(int) * wide // count]


# --- where it lies -----------------------------------------------------------------------


@pytest.mark.parametrize("place", PLACES)
def test_the_surface_touches_nothing(place):
    for x, y in edges(place, W, H, 1.0):
        assert not (0 < x < W and 0 < y < H)


def test_left_is_the_viewers_left(filled):
    """The first picture is seen mirrored: +x is at the left."""
    hear(filled, 0, 300)
    filled.set_sound_look(place=GROUND_LEFT)
    xs = filled.sound.wall.corners()[:, 0]
    assert xs.min() >= W
    pose = cm.view("front", filled.dims(), cm.home(filled.dims()), 1.0)
    pixels, _ = cm.project(pose, [[xs.mean(), 0, 0], [W / 2, 0, 0]], (800, 600))
    assert pixels[0, 0] < pixels[1, 0]


@pytest.mark.parametrize("kind", KINDS)
def test_a_sound_is_beside_its_frames(filled, kind):
    """The tone is under the planes 20 to 39: frames 140 to 180 of the film."""
    filled.set_sound_look(kind=kind)
    hear(filled, FIRST + 20 * STEP, FIRST + 40 * STEP)
    corners = filled.sound.wall.corners()
    assert corners[:, 2].min() == pytest.approx(0, abs=1)
    assert corners[:, 2].max() == pytest.approx(filled.dims()[2], abs=1)
    solid = solid_along_time(filled)
    assert solid[43:77].all() and not solid[:37].any() and not solid[83:].any()


def test_a_sound_is_beside_its_moment_in_a_hollow_volume(hollow):
    hear(hollow, FIRST, FIRST + 20 * STEP)
    solid = solid_along_time(hollow)
    assert solid[2:37].all() and not solid[43:].any()


def test_it_turns_with_time(hollow):
    hollow.set_inverted(True)
    hear(hollow, FIRST, FIRST + 20 * STEP)
    solid = solid_along_time(hollow)
    assert solid[83:118].all() and not solid[:77].any()


def test_it_follows_a_bent_line_of_time(filled):
    hear(filled, 0, 300)
    straight = filled.sound.wall.corners()
    filled.set_time_shape(TimeShape.of("arc"))
    bent = filled.sound.wall.corners()
    assert np.ptp(bent[:, 0]) > 1.5 * np.ptp(straight[:, 0])


@pytest.mark.parametrize("result, clock", [
    (result_of(), TimeMap(FIRST, STEP, N)),
    ({**result_of(), "source_start": None}, None),
    ({"output_path": "", "sampling": {"start": 5, "end": 44, "skip": 1, "reversed": True}}, None),
    (None, None),
])
def test_the_result_says_which_moments_it_shows(result, clock):
    assert clock_of(result) == clock


# --- together with everything else --------------------------------------------------------


def test_it_is_off_until_asked_for(filled):
    assert not filled.sound.on and filled.sound.wall.actors() == []
    assert filled._sound_panel.isHidden()


def test_fit_shows_it_too(filled):
    hear(filled, 0, 300)
    pose = cm.fit(filled.dims(), filled.camera.goal(), 1.0, filled.sound.wall.corners())
    seen, _ = cm.project(pose, filled.sound.wall.corners(), (600, 600))
    assert seen.min() >= 0 and seen.max() <= 600
    filled.show_view("fit")
    assert filled.camera.goal().focal[0] > W / 2


def test_quiet_frames_fade(filled):
    before = filled.shown_opacities()
    filled.set_sound_look(fade=1.0)
    hear(filled, FIRST + 20 * STEP, FIRST + 40 * STEP)
    after = np.array(filled.shown_opacities())
    assert np.allclose(after[20:40], np.array(before)[20:40])
    assert after[:20].max() < 0.05 and after[40:].max() < 0.05
    filled.set_sounding(False)
    assert filled.shown_opacities() == before


def test_the_moving_frame_is_marked_on_it(filled):
    hear(filled, 0, 300)
    filled.set_scanning(True)
    filled.scan.player.go_to(10)
    line = filled.scan.marks._actors["beside"]
    early = line.GetCenter()
    filled.scan.player.go_to(50)
    late = line.GetCenter()
    corners = filled.sound.wall.corners()
    assert late[2] - early[2] == pytest.approx(40 / (N - 1) * filled.dims()[2])
    assert corners[:, 0].min() < late[0] < corners[:, 0].max()
    filled.set_sounding(False)
    assert "beside" not in filled.scan.marks._actors


def test_only_a_cut_between_moments_cuts_it(filled):
    hear(filled, 0, 300)
    planes = filled.sound.wall.actors()[0].GetMapper().GetClippingPlanes
    for axis, cut in (("Width", False), ("Time", True), ("Height", False)):
        filled.set_clipping(True)
        filled.clipping.axis = axis
        filled._apply_clipping()
        assert (planes() is not None and planes().GetNumberOfItems() > 0) == cut, axis


def test_it_is_drawn_before_the_planes_when_it_is_behind(filled):
    hear(filled, 0, 300)
    props = filled.plotter.renderer.GetViewProps()

    def place():
        filled._update_fill_plane_order(render=False)
        return props.IndexOfFirstOccurence(filled.sound.wall.actors()[0])
    filled.set_sound_look(place=ABOVE)
    filled.camera.jump(cm.orbit(cm.home(filled.dims()), 0, 20))
    from_above = place()
    filled.camera.jump(cm.orbit(cm.home(filled.dims()), 0, -80))
    assert place() < from_above


def test_a_new_volume_starts_without_it(filled):
    hear(filled, 0, 300)
    filled._toolbar.show_sound(True)
    filled.begin_scene("another")
    assert not filled.sound.on
    assert not filled._toolbar._sound_btn.isChecked()


def test_a_look_remembers_it(filled):
    filled.sound.set_look(kind="Loudness", place=UPRIGHT_LEFT, size=1.5, fade=0.5)
    filled.sound.on = True
    kept = looks.take(filled)[looks.SOUND]
    assert kept == {"on": True, "kind": "Loudness", "place": UPRIGHT_LEFT, "size": 1.5,
                    "fade": 0.5}
    filled.sound.on = False
    filled.sound.set_look(kind="Tones", place=ABOVE)
    looks.put(filled, {looks.SOUND: {**kept, "on": False}})
    assert vars(filled.sound.look) == {name: kept[name] for name in kept if name != "on"}
    assert filled._sound_panel.kind.currentText() == "Loudness"


# --- the film -------------------------------------------------------------------------------


def test_a_film_that_is_gone_can_be_shown(filled, tmp_path):
    asked = []
    filled.film_wanted.connect(lambda: asked.append(True))
    result = result_of(tmp_path, {"name": "gone.mp4", "path": str(tmp_path / "gone.mp4")})
    filled.sound.set_result(result)
    filled.set_sounding(True)
    assert filled.sound.offers_film and filled.sound.note
    assert not filled._sound_panel.locate_button.isHidden()
    filled._sound_panel.locate_button.click()
    assert asked


def test_a_silent_film_says_so(filled, numbered_video, tmp_path):
    from models.video_source import VideoSource
    with VideoSource(numbered_video) as video:
        described = describe_video(video)
    filled.sound.set_result(result_of(tmp_path, described))
    filled.set_sounding(True)
    filled.sound.use_film(numbered_video)
    assert not filled.sound.is_ready()
    wait(filled.sound.is_ready, 10)
    assert filled.sound.note and not filled.sound.offers_film
    assert filled.sound.wall.actors() == []
