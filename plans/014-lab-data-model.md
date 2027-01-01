# Plan 014: Lab foundation, data model and project file

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- models utils/export_metadata.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 009
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Research data must be exact, repeatable and still open years later. The data
format comes before any screen. Read `plans/LAB_DESIGN.md` first: it defines the
Lab's purpose, words, units and measurements.

## Current state

- There is no research data in the app. `utils/export_metadata.py` describes how a
  result was generated, not observations about it.
- After plan 009, `models/time_map.py` converts between source frames and volume
  positions, and metadata records where the video is.
- `scipy` and `pandas` aren't installed and aren't needed here.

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

**In scope**: new package `lab/` (`model.py`, `units.py`, `store.py`,
`measure.py`, `tables.py`), add `lab*` to `[tool.setuptools.packages.find]` in
`pyproject.toml`, tests.
**Out of scope**: any interface; shot detection (015); charts (017).
`lab/` must not import PySide6, pyvista or `ui`.

## Git workflow

- Branch: `advisor/014-lab-data-model`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Model
Dataclasses exactly as in LAB_DESIGN.md: `LabProject`, `SourceRef`, `VolumeRef`,
`Track`, `Annotation`, `Measurement`, `Shot`, `Category`, `Group` (a theme: colour,
short code, and members from **any** source in the project). A project holds many
sources from the start; no function may assume there is only one. Every item has a stable
UUID, creation and change times, label, note and tags. **Source frame numbers are
the truth**; seconds are always calculated.
**Verify**: invalid values (end before start, region outside the picture) raise
clear errors.

### Step 2: Units
`units.py`: frames to seconds, timecode, and percent of the film; pixels to percent
of width or height. Fractional rates (23.976, 29.97) use `Fraction`. Drop-frame
timecode only at 29.97 and 59.94. Uncertainty: with skip k, a boundary read from
the volume is known to within plus or minus k source frames.
**Verify**: known values, including one hour at 29.97.

### Step 3: Save and load
`*.kvlab` is UTF-8 JSON with `"format": "kinovolume-lab"` and `"version": 1`. Write
to a temporary file in the same folder, flush, then `os.replace`. Keep the last 3
backups. Autosave to a separate file every 60 seconds when changed. Refuse newer
versions politely; migrate older ones through a chain of small functions. Keep
unknown fields when saving. Never store the video or its pictures.
**Verify**: round trip equals; a crash simulated mid-write leaves the old file
intact; unknown fields survive.

### Step 4: Find the video
Reuse plan 009's check, plus a fingerprint: SHA-256 of the size and three 1 MB
samples (start, middle, end). If a different file is chosen, show the differences
and require a clear "use anyway", recorded in the project.
**Verify**: a renamed copy matches; a re-encoded one doesn't.

### Step 5: Measurements
`measure.py`: pure functions with the formulas in LAB_DESIGN.md for time span,
in-frame distance and angle, motion slope, region statistics over time, and
overlap. Each returns value, unit, uncertainty and method version.
**Verify**: synthetic video with a square moving 3 px per frame gives slope 3.0
within 0.05; region mean of a known colour is exact.

### Step 6: Tables
`tables.py` creates plain rows for `observations`, `shots`, `timeseries` and the
`matrix` described in LAB_DESIGN.md. CSV: UTF-8 with BOM (for Excel), full
precision, ISO dates, unit in the column name (`duration_s`). Text starting with
`=`, `+`, `-` or `@` gets a leading apostrophe **only** in label and note columns,
so spreadsheets don't run it as a formula. Every table has `source_id` and
`film_title` columns, and `themes` lists one row per theme member across films.
**Verify**: a project with two films (25 and 23.976 fps) sharing one theme gives
correct seconds for both; reading the CSV back gives the same numbers; column order is fixed.

### Step 7: Undo
`History` with command objects: add, change, delete, and grouped edits.
**Verify**: 100 random edits, undo all → equal to the original.

## Test plan
`tests/lab/`: one file per module, plus `golden_v1.kvlab` that must always open.

## Done criteria
- [ ] Full suite exits 0.
- [ ] `rg -n "PySide6|pyvista|from ui" lab` → no matches.
- [ ] `golden_v1.kvlab` is committed and tested.

## STOP conditions
- Variable frame rate video: `frame / fps` isn't true time. Detect it if possible
  (compare `CAP_PROP_POS_MSEC` with `index / fps` over samples), mark times as
  approximate, and report.

## Maintenance notes
Changing the format means a new version number, a migration and a new golden file.
