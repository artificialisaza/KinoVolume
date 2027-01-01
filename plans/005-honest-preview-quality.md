# Plan 005: Make "Full" quality stick and show real limits

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/main_window.py config.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED
- **Depends on**: 001, 002
- **Category**: bug
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The user suspected that large volumes are restricted even at Full. That's right,
for two separate reasons, and the app reports neither.

## Current state

1. **Full is forgotten.** `MainWindow` calls `set_quality_from_label("high")`
   each time a cuboid or fill opens (`main_window.py:833, 866, 1479`), so
   returning to the 3D view goes back to High (2048). Found by reading.
2. **The graphics card limit.** `_downscale` skips scaling for Full, but this
   Mac's GPU reports a maximum texture size of **16384** pixels. Confirmed by
   running: a one-pixel stripe pattern stays sharp at 8192 and 16384, but at
   30000 pixels it has lost its detail with no message. Faces with more than
   16384 frames, or long slit-scans, lose detail this way.

Saved images and exported files are separate; this is about the preview, and
about captures made from it.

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

**In scope**: `ui/preview/preview_3d.py`, `ui/main_window.py`, new
`ui/preview/texture_tiles.py`, tests.
**Out of scope**: `SLITSCAN_MAX_OUTPUT` and generated image sizes; Fill texture
memory (plan 008).

## Git workflow

- Branch: `advisor/005-honest-preview-quality`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Remember the choice
Keep one preview quality in `ProjectState` (`preview_quality`, default High).
Pass it to the preview; stop forcing "high". The cylinder's own quality setting
should set the same value, not a second one.
**Verify**: test: choose Full, open another view, return → still Full.

### Step 2: Read the real limit
After first render, query
`vtk.vtkTextureObject.GetMaximumTextureSize(plotter.render_window)` (works with
the test fixture and returned 16384). Fall back to 8192 if it returns 0 or less.
**Verify**: a test asserts a positive value.

### Step 3: Tile oversized faces
`split_for_texture(img, limit) -> list[Tile(array, u0, u1, v0, v1)]`, each tile at
most `limit` on both sides, with one pixel of overlap and half-texel texture
coordinates to hide seams. Use it for flat faces (cuboid, orthogonal, planar) and
for the cylinder surface along time. All tiles of a face share one opacity.
**Verify**: a 30000-pixel stripe image rendered in tiles keeps its stripes at the
start, middle and end; no visible seam at a tile boundary (mean colour
difference under 2 levels across the seam).

### Step 4: Say what is shown
Under the quality menu: "Showing 1920 x 24000 (full)" or "Reduced from 24000 to
16384". Never fail silently.
**Verify**: test both texts.

### Step 5: Memory guard
Estimate `width * height * 4` bytes over all textures. Above 2 GB ask before
switching to Full and offer Ultra.
**Verify**: test the estimate; mock the dialog.

## Test plan
`tests/test_preview_quality.py`: persistence, tiling round trip (tiles rejoin to
the original exactly, ignoring overlap), seam, messages.

## Done criteria
- [ ] Full suite exits 0.
- [ ] `rg -n 'set_quality_from_label\("high"\)' ui` → no matches.

## STOP conditions
- Tiling makes transparent faces visibly double at seams: keep tiling for opaque
  scenes only and report.

## Maintenance notes
Recording (plan 013) and Lab captures inherit this limit; reuse the tiles.
