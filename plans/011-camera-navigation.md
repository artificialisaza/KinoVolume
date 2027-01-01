# Plan 011: Smooth navigation, spin controls and working clip plane

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/widgets/preview_toolbar.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 002
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The user finds zoom and movement hard, especially with a trackpad, and wants to
control the speed and direction of spinning. A camera that can be driven by code
is also what recorded camera moves need (plan 013).

## Current state

- Zoom buttons jump by 1.3x and change the **lens angle**, not the distance:

```python
    def _do_zoom_in(self):
        self.plotter.camera.zoom(1.3)
```

  Confirmed by running: one click changes the view angle from 30.0 to 23.1 degrees,
  and **Reset doesn't restore it**. Repeated zooming flattens or distorts
  perspective.
- Auto-rotate is fixed: 1 degree per 30 ms, one direction, around Y, and timed by
  ticks, so it slows down with heavy scenes (888-913).
- "Straighten" always uses up = (0, 1, 0), which is invalid when looking straight
  down or up (819-848).
- The clip plane button does nothing: it calls `add_clip_plane_widget`, which
  doesn't exist in the installed PyVista 0.48.4, and the error is hidden by
  `except Exception` (915-938). Confirmed by running.
- Wheel and trackpad use VTK's default steps.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| All tests | `QT_QPA_PLATFORM=offscreen .venv/bin/python -B -m pytest -q` | exit 0, no failures |
| Syntax | `.venv/bin/python -B -m compileall -q main.py config.py ui models processing export utils` | exit 0, no output |
| Run the app | `.venv/bin/python main.py` | window opens (needs a real screen) |

Creating a real `QtInteractor` with `QT_QPA_PLATFORM=offscreen` **segfaults** on
this Mac. Automated 3D tests must use the `preview3d` fixture from plan 001
(a plain off-screen `pv.Plotter`). Anything about real mouse input, focus or
painting over the 3D view needs the manual check listed in the plan.

## Scope

**In scope**: files in the drift check; new `ui/preview/camera_controller.py`
and `ui/preview/camera_math.py`; tests.
**Out of scope**: recording and keyframes (plan 013).

## Git workflow

- Branch: `advisor/011-camera-navigation`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Camera maths without Qt
`CameraPose(position, focal, up, view_angle, parallel_scale)` and pure functions:
`orbit(pose, yaw, pitch)`, `dolly(pose, factor, toward=None)`,
`pan(pose, dx, dy, viewport)`, `roll`, `fit(bounds, direction, aspect)`,
`interpolate(a, b, t, easing)` (spherical for direction, logarithmic for
distance).
**Verify**: dolly keeps view angle 30; zoom in then out returns within 1e-6;
interpolation hits both ends exactly.

### Step 2: Smooth controller
`CameraController` keeps a target pose and approaches it with time-based
smoothing (`1 - exp(-dt / 0.09)`), driven by one timer that stops when settled.
Any user input cancels a running preset move. Limit distance between 0.05 and 20
times the volume's diagonal.
**Verify**: with a fake clock, 30 and 60 updates per second reach the same pose.

### Step 3: Mouse and trackpad
An event filter on the 3D widget:

| Input | Action |
|---|---|
| Trackpad pinch | zoom towards the pointer |
| Trackpad two-finger scroll | orbit; with Shift, pan |
| Mouse wheel | zoom, about 8% per notch, towards the pointer |
| Left drag | orbit |
| Shift+drag or middle drag | pan |
| Double-click | centre on that point |

Tell trackpad from wheel with `event.pixelDelta()`, `phase()` and the pointing
device type. Settings: zoom speed, invert zoom, and "two-finger scroll zooms" for
people used to that. Stop these events reaching VTK twice.
**Verify**: synthetic wheel and pinch events change distance smoothly and never the
view angle.

### Step 4: Views and keys
Buttons and keys: 1 front, 2 back, 3 left, 4 right, 5 top, 6 bottom, 0 three-quarter,
F fit, P perspective/parallel. Parallel view matters for measuring by eye. Reset
restores position, up, view angle and projection. Use a valid up direction for top
and bottom. Turn off PyVista's own single-key actions where they clash (its
default keys include `q`, `w`, `s` and `r`).
**Verify**: tests on poses for every view, including straight down.

### Step 5: Spin
A small panel: play/pause, speed slider from -180 to +180 degrees per second (negative
reverses), axis (vertical, horizontal, time axis, or tilted), presets Slow 6,
Medium 20, Fast 60, and "swing" (back and forth within an angle). Calculate from
elapsed time. Show "one turn in 18 s", which helps when planning a video. Dragging
pauses the spin and resumes it on release.
**Verify**: a fake clock at 20 degrees per second for 18 seconds returns to the start.

### Step 6: Working clip plane
Clip with `vtkPlane` on each mapper (`mapper.AddClippingPlane`) so no geometry is
copied. Controls: axis (time, width, height, free), position slider, flip, and a
second plane for a "slab" with thickness. Hide the control for scenes it doesn't
suit. Log errors; don't hide them.
**Verify**: a clipped render has empty pixels where the volume was cut; turning it
off restores the original image.

### Step 7: Manual check
Try it with the user's trackpad and a mouse. Ask them to rate the zoom speed;
save the result as the default.

## Test plan
`tests/test_camera_math.py`, `tests/test_camera_controller.py`,
`tests/test_clip_plane.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] `rg -n "camera\.zoom\(|add_clip_plane_widget" ui` → no matches.
- [ ] No timer runs when the view is still (checked in a test).

## STOP conditions
- Native gesture events don't arrive over the 3D widget on macOS: keep wheel and
  scroll, and report.

## Maintenance notes
All camera changes must go through the controller, or recorded paths won't repeat.
