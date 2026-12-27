# Plan 009: Choose orthogonal display frames inside the 3D view

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/main_window.py processing/slice_processor.py ui/sidebar/slice_controls.py utils/export_metadata.py export/mesh_exporter.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 002, 007
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The user has to guess which frames to show before generating. They want to change
them in 3D, without writing every frame to disk.

## Decide first (found during plan 006)

The vertical plane stands at `x = slit_pos`, but frames and the horizontal strip are
mirrored, so the column it was cut from is at `x = W - slit_pos`. They only meet when
the slit is centred. Fix: `vx = W - slit_pos` in `Preview3D.display_orthogonal` and in
both orthogonal exporters. The picture itself stays as it is. The planar horizontal cut
has the same problem when left and right borders differ. **Ask the user first**: it
changes what is on screen. The preview-against-export tests must still pass.

## Options considered

| Option | Disk | Speed | Needs the video? | Decision |
|---|---|---|---|---|
| A. Read frames from the video when asked, keep recent ones in memory | none | 11-92 ms per new frame measured at 720p | yes | **Chosen** |
| B. Save all frames at full size | very large (about 6 MB raw per 1080p frame) | fast | no | Rejected, as the user asked |
| C. Save small copies of all frames | moderate | fast | no | Not now; add if long-GOP files feel slow |
| D. Keep only frames saved during generation | small | fast | no | Kept as the fallback when the video is missing |

## Current state

- `slice_processor.py:192-274` picks frames from four modes ("Central frame",
  "Every N frames", "N frames total", "Specific frames") and writes them to
  `display_frames/` during generation.
- `Preview3D.display_orthogonal(..., display_frames=None, initial_frame=0, ...)`
  (1399) rebuilds the whole scene; `_add_orthogonal_display_frames` (1490) adds
  the planes and mirrors each picture.
- `utils/export_metadata.py` saves only the video's **file name**, so a reopened
  folder can't find the video.
- `ortho_width` affects the horizontal slit but has no control in the sidebar.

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

**In scope**: files in the drift check; new `models/frame_cache.py`,
`ui/preview/frame_strip.py`; tests.
**Out of scope**: writing small copies (option C).

## Git workflow

- Branch: `advisor/009-orthogonal-live-frames`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Frame cache
`FrameCache(service, max_bytes=512 MB)`: `get(index) -> ndarray | None`,
`request(indices)`, signal `ready(index)`. Least recently used frames go first.
Uses `FrameService` from plan 007 at low priority; sorts requests ascending and
reads forward instead of seeking when the gap is under about 60 frames.
**Verify**: memory limit holds; duplicate requests decode once.

### Step 2: One mapping
`volume_index = (source_frame - start) / skip` and its inverse, including reversed
time, in one tested module `models/time_map.py`. The preview, exporter and Lab
must all use it. A frame between samples gets a fractional position.
**Verify**: round trips for skip 1, 7 and 10, both directions, both ends.

### Step 3: Update planes without rebuilding
Give `Preview3D` `set_display_frames(list_of_source_frames)`: add missing planes,
hide removed ones, leave slits and camera alone. While decoding, show an outline
with the frame number.
**Verify**: changing the list creates no new slit actors.

### Step 4: Frame strip
Along the bottom of the 3D view in orthogonal mode, a timeline over the generated
range:
- click to add a frame, drag a marker to move it, Delete to remove;
- "Distribute" slider: 0 to 60 evenly spaced frames;
- "Every N" and "At cuts" (when plan 015's shot list exists);
- a "Follow" marker: one frame that moves as you drag, for quick looking;
- opacity for frame planes, separate from the slits.
Dragging decodes only the newest position.
**Verify**: interaction tests on the emitted frame list.

### Step 5: Find the video again
Metadata `schema_version` 2 adds `source_video.path`, size in bytes, and saves
the chosen frames. On reopening: try the path, then the same name in the output
folder and its parent, then ask "Locate video". Compare frame count, fps, size
and dimensions; warn on a mismatch. Without the video, saved frames still work and
the strip says why others don't. Version 1 files still open.
The path can reveal a user name: add "Include video location in metadata"
(on by default), described in the README.
**Verify**: v1 and v2 load; a moved video is found or asked for.

### Step 6: Save on purpose
Generation saves only the central frame by default. Export writes the frames
currently shown to `display_frames/`. Then remove the four-mode menu from the
sidebar, keeping old settings readable.
**Verify**: export after a change in 3D contains exactly the shown frames, at the
right positions and not mirrored.

### Step 7: Expose the second slit's width
Add the missing `ortho_width` control.
**Verify**: test that the horizontal image height is `frames * ortho_width`.

## Test plan
`tests/test_time_map.py`, `tests/test_frame_cache.py`,
`tests/test_orthogonal_frames.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] Changing frames in 3D writes no file until the user exports.
- [ ] Report the time to show a new frame on a long 1080p file.

## STOP conditions
- New frames take over 500 ms on the user's real files: stop and propose option C
  with measured disk sizes.

## Maintenance notes
The Lab depends on `time_map` and `FrameCache`. An error in the mapping would make
every measurement wrong, so review its tests most carefully.
