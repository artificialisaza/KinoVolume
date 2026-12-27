# Plan 010: Move exports off the interface and finish useful efficiency work

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/main_window.py export processing/base_processor.py processing/slitscan_processor.py processing/slice_processor.py ui/sidebar/generate_panel.py EFFICIENCY_PLAN.md`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: L
- **Risk**: MED
- **Depends on**: 006, 008
- **Category**: perf
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

After generation the window freezes while meshes and PDFs are written. Several
other ideas in `EFFICIENCY_PLAN.md` are already done or wouldn't help; this plan
keeps the useful ones.

## Current state: verdict on EFFICIENCY_PLAN.md

| Item | Verdict | Why |
|---|---|---|
| A2.1 separate decoder per thread, lock | Done | `VideoSource.clone()` and the lock exist |
| A3.1 slit-scan reads in sequence | Done | both loops use `get_frame_range` |
| A3.2 slit-tear on disk | Done | uses `np.memmap` |
| B1 OpenGL settings, software-render warning | Done | the off-screen test used the Apple M1 GPU |
| A3.3 fill textures | Do, in plan 008 | large measured gain |
| A3.4 load faces once | **Do here** | faces are read for the mesh, then again for the preview |
| A3.5 export on a worker | **Do here** | removes the freeze |
| A2.2 clean-up | **Do here** | finished processors stay attached to the window |
| Oblique mode re-reads frames | **Measure here** | still calls `get_frame` per frame (`slitscan_processor.py:541`) |
| A1.2 `onnxruntime-silicon` | Reject | the installed `onnxruntime` 1.27 already lists CoreML |
| A1.3 OpenCL (`cv2.UMat`) | Reject unless measured | copying to and from the GPU can cost more than it saves |
| A4 full split by mode | Defer | too risky at once; new modules in plans 002, 006, 008 split it gradually |
| Rust core | Reject | no measurement shows Python as the limit; video decoding is already native code |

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

**In scope**: files in the drift check; new `processing/export_job.py`; tests.
**Out of scope**: rewriting algorithms or changing any output pixel.

## Git workflow

- Branch: `advisor/010-background-export-and-efficiency`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Measure first
Add `scripts/benchmark.py`: for each mode, on a generated 1080p H.264 clip of 600
frames, record time, peak memory and output hash as JSON.
**Verify**: save the "before" results; two runs give the same hashes.

### Step 2: Export jobs
`ExportJob(QThread)` takes plain data (paths, layout, options), never widgets.
Signals: progress, finished(path), failed(message), cancelled. Exporters accept
`progress` and `should_cancel`. One queue, one job at a time. The status bar shows
"Exporting GLB 40%" with cancel. Closing the window asks to wait or cancel.
**Verify**: while a slow fake export runs, a 20 ms UI timer never misses by more
than 200 ms.

### Step 3: Read each image once
Share a `LoadedFaces` object between preview and export; free it when the scene
changes.
**Verify**: count `Image.open` calls: one per face.

### Step 4: Clean up
After finished, error or cancelled: close the decoder in `finally`, call
`deleteLater`, drop references. Remove temporary `.dat` files and an empty output
folder when a run is cancelled or fails (never a folder with files in it).
**Verify**: 20 runs leave no extra processors or temporary files.

### Step 5: Oblique mode
Measure it. If decoding dominates, process needed frames in ascending order with
`get_frame_range`, or add each frame's contribution in one forward pass.
**Verify**: the output hash is unchanged and time is lower. If it's under 1.3
times faster, revert it.

### Step 6: Warn about disk space
`GeneratePanel.warn_memory` skips Fill. Estimate Fill disk use from 10 sampled
frames; warn if it exceeds 80% of free space.
**Verify**: test with a fake `disk_usage`.

### Step 7: Faster Fill saving
Encoding PNGs dominates Fill. Compare `compress_level` 1, 3 and 6 in the
benchmark, and 2-4 encoder threads with a bounded queue.
**Verify**: decoded pixels are identical; choose the best trade and record sizes.

### Step 8: Close the old plan
Add a note at the top of `EFFICIENCY_PLAN.md`: "Superseded by
plans/010-...; see the verdict table". Don't delete the user's file.

## Test plan
`tests/test_export_job.py`, `tests/test_processor_cleanup.py`, benchmark hashes.

## Done criteria
- [ ] Full suite exits 0.
- [ ] Every output hash matches step 1.
- [ ] Before and after table in the report.

## STOP conditions
- Any output hash changes. The user asked for no change in function.

## Maintenance notes
Run the benchmark before accepting future "faster" changes.
