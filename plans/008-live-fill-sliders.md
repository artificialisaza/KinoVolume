# Plan 008: Live sliders for Fill frame count and spacing

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/main_window.py ui/sidebar/cuboid_controls.py models/project_state.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 005, 006
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The user wants to drag "how many frames" and "how far apart" and see it change
immediately, with no Apply button.

## Current state

`_on_fill_apply` calls `display_cuboid_fill`, which clears the scene, reads every
image from disk again and rebuilds everything. Measured on this Mac with
1920x1080 random-noise PNGs (a worst case for decoding):

| Planes | Full rebuild (today) | Move and show/hide existing planes | Orbit, per frame |
|---|---|---|---|
| 30 | 2.6 s | 4 ms | 4 ms |
| 120 | 9.5 s | 6 ms | 12 ms |
| 300 | 35.8 s | 32 ms | 30 ms |

So live sliders are realistic if planes are kept and only moved or hidden.
Memory is the limit: 300 planes at 1920x1080 is about 2.5 GB of textures.

Two hazards in `_apply_opacity` and `_update_fill_plane_order`: both use
`self._blend_row.isVisible()` to ask "is this a fill?", which is false until the
page is on screen.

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

**In scope**: files in the drift check; new `ui/preview/fill_volume.py`; tests.
**Out of scope**: exporters; scan animation (plan 012), though this plan builds
its base.

## Git workflow

- Branch: `advisor/008-live-fill-sliders`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: `FillVolume`
Owns the planes for one frames folder: one actor per loaded frame with geometry
at z = 0, positioned with `SetPosition`. Methods: `load(folder, dims)`,
`set_layout(FillLayout)`, `set_opacities(sequence)`, `clear()`. Replace the
`isVisible()` checks with an explicit `scene_kind == "fill"`.
**Verify**: `set_layout` twice creates no new actors or textures.

### Step 2: Load in the background
Decode and shrink images in a `QThreadPool`; create textures on the UI thread in
small batches. Load order: a spread of about 24 planes first, then fill the gaps.
Show "Loading 40/120" with cancel. Changing the scene cancels leftovers.
**Verify**: a test with a slow fake loader shows the first batch before the last
finishes, and no planes appear after `clear()`.

### Step 3: Memory budget
Default 1.5 GB of textures, set in `config.py`. Texture size = the smaller of the
chosen quality and what fits `width * height * 4 * planes`. If the budget forces a
reduction, say so using plan 005's message. When the user stops dragging, reload
visible planes sharper if there's room. Release the least recently shown planes
first.
**Verify**: a unit test checks the computed total never exceeds the budget.

### Step 4: Sliders
- **Frames shown**: 2 to all, with a number box. Label: "24 of 77, every 3.3
  frames".
- **Spacing**: 0.1x to 20x, logarithmic, with a number box; double-click resets
  to 1x.
- **Keep total length** (on by default, today's behaviour): with it on, changing
  the count keeps the length. With it off, the gap stays the same and the volume
  grows or shrinks.
Update at most once per 16 ms while dragging; render once per update. Remove the
Apply button and the density and spacing menus. In the sidebar keep only initial
values, using the same controls and the same state fields.
**Verify**: dragging across the range calls render no more than once per tick and
never reads from disk for loaded frames.

### Step 5: Keep things in place
Moving a slider keeps the camera angle and zoom. Keep the volume centred by
moving the camera's focal point with the volume's centre.
**Verify**: the view angle and direction don't change across slider moves.

### Step 6: Settings
Store `fill_count`, `fill_spacing` (number) and `fill_lock_length`. Read old
values ("Every N frames", "2×"). Save them in metadata and restore on reload.
**Verify**: round trip, and a pre-change `metadata.json` still opens.

## Test plan
`tests/test_fill_volume.py`: reuse of actors, order front to back, budget, lock
on and off, cancel, old settings. Add a timing test marked `slow`: 120 planes,
layout update under 50 ms.

## Done criteria
- [ ] Full suite exits 0.
- [ ] `rg -n "_on_fill_apply|_apply_row" ui` → no matches.
- [ ] The report gives measured times for 30, 120 and 300 planes.

## STOP conditions
- Moving actors by `SetPosition` breaks back-to-front sorting: sort by layout z,
  not by mesh bounds. If transparency is still wrong, report with an image.

## Maintenance notes
Plan 012 drives `set_opacities`. Don't let any other code touch the actors.
