# Plan 012: MRI-style scanning through the Fill volume

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/preview/fill_volume.py ui/main_window.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 008, 011
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The inside of a Fill cuboid is hard to see. The user wants one main frame to
travel through the volume, opaque, with the others hidden, faint or fading with
distance, moved automatically or by hand: "kinda like an MRI".

## Current state

After plan 008, `FillVolume` keeps all planes loaded and takes a list of
opacities, so a scan only has to change numbers per tick. Two known traps:

- **Many faint layers still add up to a wall.** Fifty planes at 10% opacity in
  front of the main frame hide 99.5% of it (`1 - 0.9^50`).
- The depth-peeling mode allows 8 layers (`_max_peels = 8`), too few for hundreds.
  Use the existing back-to-front ordering for scans.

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

**In scope**: files in the drift check; new `ui/preview/scan_model.py`,
`ui/preview/scan_panel.py`; tests.
**Out of scope**: recording (plan 013); scanning a Void cuboid, which has no
interior frames (see step 7).

## Git workflow

- Branch: `advisor/012-mri-scan-animation`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Opacity maths
`scan_model.py`, pure Python:

```python
def scan_opacities(n, position, mode, ghost, radius, front_policy) -> np.ndarray
```

`position` is a decimal from 0 to n-1, so movement is smooth between planes.

| Mode | Other frames |
|---|---|
| Whole | all as normal |
| Single | hidden; the two nearest crossfade |
| Spotlight | all equally faint |
| Falloff | fade with distance from the main frame, over `radius` (smooth curve) |
| Build | frames up to the position are visible, the rest hidden |
| Peel | frames before the position are hidden, revealing the inside |
| Trail | the last `radius` frames fade out behind the main one |

`ghost` means the **total** covering strength of a group of k faint layers, so
each gets `1 - (1 - ghost) ** (1 / k)`.
`front_policy`: "faint", "hide" or "cut away" for frames between the viewer and
the main frame. Choose "hide" by default for Spotlight.
**Verify**: total front coverage equals `ghost` within 0.01 for k = 5, 50 and 300;
changes between nearby positions are small (no flicker).

### Step 2: Draw it
Apply with `FillVolume.set_opacities`. Hide planes under 0.002. The main frame is
fully opaque except where it was cut out. "Front" depends on the camera, so
recalculate when the camera crosses to the other side. Optional outline and frame
number on the main frame.
**Verify**: an off-screen render with 60 planes shows the main frame's colour
within 5% in "hide", and visibly mixed in "faint", from front and back.

### Step 3: Panel
Mode, position slider with ball, play, reverse, loop, back-and-forth, speed in
frames per second with "crosses in 6.0 s", ghost, radius, and front policy. Put the
playback buttons in the same place as in Mask Selection. Reuse `TransportBar`.
**Verify**: changing any control during play takes effect on the next tick.

### Step 4: Drag inside the volume
Grab the main frame, or a handle on the volume's edge, and drag along time.
Project the time axis onto the screen and turn mouse movement along it into frames.
When the axis points nearly at the viewer (under 15 pixels on screen), use vertical
movement instead. Cursor and highlight show it can be grabbed; dragging elsewhere
orbits as usual.
**Verify**: a synthetic drag across the projected axis goes from 0 to n-1 within
one frame, for three cameras.

### Step 5: Keys and time
When a scan is active: Space play/pause, Left and Right one frame, Shift for 10, Home
and End. Time comes from a clock, not from counting ticks. Expose
`set_time(seconds)`, which gives the exact state for any moment (needed by plan
013).
**Verify**: `set_time(2.0)` gives the same opacities no matter what came before.

### Step 6: More looks
- **Fan**: spread frames apart near the main one so it can be seen from the side
  (move z only; total length fixed).
- **Lift**: slide the main frame out of the volume sideways, like a file from a
  drawer.
- **Pulse**: a soft wave of opacity through time.
**Verify**: all return exactly to the plain layout when turned off.

### Step 7: Other volumes
Enable scans for orthogonal results, using `FrameCache` for the moving frame. For a
Void cuboid or Cylinder, offer "Show moving frame" when the source video is
available: one decoded frame, cropped to the mask, sliding between the faces, with
the faces faint.
**Verify**: the displayed picture's decoded number matches the position label.

## Test plan
`tests/test_scan_model.py`, `tests/test_scan_render.py`, `tests/test_scan_drag.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] 120 planes at 1080p: a tick takes under 33 ms on the user's Mac; give the
  measured number.
- [ ] Turning the scan off gives the same picture as before it was turned on.

## STOP conditions
- Transparent planes flicker while orbiting: report with a short capture before
  changing render modes, since SSAA and depth peeling exclude each other here.

## Maintenance notes
`scan_opacities` is the single place to add new looks.
