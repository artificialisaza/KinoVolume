# Plan 016: The Lab tab, linked views, tools and timeline

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/main_window.py ui/preview lab`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: XL (split into 016a-016d)
- **Risk**: HIGH
- **Depends on**: 012, 014, 015
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

This is where a researcher measures, labels and compares. Read
`plans/LAB_DESIGN.md` first; it has the layout, tools, words and a worked example.
This is large: deliver it in four parts, each usable, each shown to the user before
the next.

## Current state

- `MainWindow` has three view buttons (Mask, 2D, 3D) and one `preview_stack`.
- Available after earlier plans: `FrameService`, `FrameCache`, `time_map`,
  `CameraController`, `scan_model`, `TransportBar`, and the `lab/` package.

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

**In scope**: new package `ui/lab/`; one button and one page in
`ui/main_window.py`; tests in `tests/lab_ui/`.
**Out of scope**: charts and figure export (017); collaboration; cloud.
Keep all calculations in `lab/`: widgets only show and collect.

## Git workflow

- Branch: `advisor/016-lab-workspace`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Part 016a: Look and navigate

1. **Page and session.** `LabWorkspace` opens from the current result or a `.kvlab`
   file. New, Open, Save, Save as, unsaved mark, recovery of an autosave.
   **Verify**: closing with changes asks; reopening restores panels and selection.
2. **Shared cursor.** `LabCursor(QObject)` holds one point: source frame, x, y.
   All views read and set it; guard against loops.
   **Verify**: setting it from any view updates the others once.
3. **Linked views.** Frame (x, y), side slice (y over time), top slice (x over time)
   and 3D, with crosshairs. This is the arrangement of medical viewers. The two slices
   are calculated for the crosshair position in the background and cached; show a
   low-resolution version while dragging. Any view can fill the space.
   **Verify**: with `numbered_video`, a click at time t shows the right frame in all.
4. **Timeline.** Zoom and pan over the film: overview, shots, tracks, features, cursor.
   Draw only what is visible.
   **Verify**: 5000 shots draw in under 16 ms.

### Part 016b: Measure

5. **Tools**: Select, Time span, Point, Line, Angle, Region, Motion slope, Box
   (region and time). One key each (V, T, P, L, A, R, S, B). Escape cancels; Shift
   constrains. A live value follows the pointer with unit and uncertainty.
   **Verify**: synthetic drags give the values `lab.measure` gives.
6. **Edit.** Handles, arrow keys for one frame or pixel, exact numbers in the
   inspector, undo and redo everywhere.
   **Verify**: measure in one view, change in another, undo → original.
7. **Snap** to cuts, marks and the cursor, with a visible hint; Alt turns it off.
   **Verify**: within 6 pixels it snaps to the exact frame.

### Part 016c: Label and organise

8. **Tracks and categories.** Researcher-defined tracks (for example Shot scale,
   Movement, Sound, Theme), each with free text or a fixed list with colours and short
   keys. ELAN uses the same idea of
   [unlimited user-defined tiers](https://www.mpi.nl/tools/elan/ELAN_Manual.pdf).
   Codebooks can be saved and reused between films.
   **Verify**: renaming a category updates all its items; deleting a used one asks.
9. **Observations table.** Sort, filter, multi-select, edit labels in place, choose
   columns. Selecting a row moves the cursor; selecting in a view marks the row. Model
   the workflow on ImageJ: [a list of regions](https://imagej.net/ij/docs/guide/146-30.html)
   and a results table fed by chosen measurements.
   **Verify**: 10,000 rows scroll smoothly (use a `QAbstractTableModel`).
10. **Labels in 3D.** Spans become brackets along the time edge, regions become tubes
    or boxes, points become pins. Labels face the viewer, avoid overlapping and can be
    hidden by track.
    **Verify**: 200 annotations keep orbiting under 33 ms per frame.

### Part 016d: Compare

11. **Groups.** Put any items into A, B, C... and see statistics side by side:
    difference and ratio. Offer aligned views: same start, same length (percent), or
    real time.
    **Verify**: values equal `lab.stats`.
12. **Two volumes.** Open a second film or section beside the first with linked
    cameras; choose equal scale (one second is the same length in both) or equal size.
    Label which is active.
    **Verify**: equal scale renders 10 s twice as long as 5 s.

13. **Themes across films.** Build the Strips view, Theme view and highlighting exactly
    as in LAB_DESIGN.md "Themes across films". Use low-resolution textures and at most
    12 small volumes on screen; the rest load when scrolled to.
    **Verify**: two synthetic films with different sizes and frame rates share a theme;
    both sections get its colour in strips, volumes, table and charts; at equal scale a
    4 s section is twice as deep as a 2 s one, whatever their frame rates.

### After each part
Run the worked example in LAB_DESIGN.md with the user on one of their films. Write
down what confused them and correct it before going on.

## Test plan
Cursor sync, each tool, edit and undo, save and reopen, large project speed.

## Done criteria
- [ ] Full suite exits 0 after every part.
- [ ] The worked example can be done from start to finish without the old tabs.
- [ ] Everything can be reached by keyboard and has an accessible name.
- [ ] `rg -n "np\.(mean|std|median)" ui/lab` → no matches (maths stays in `lab/`).

## STOP conditions
- A displayed number differs from `lab/`: stop and fix before adding anything.
- `MainWindow` needs more than about 60 new lines: move the code to `ui/lab/`.

## Maintenance notes
Keep the old three views unchanged so artists who don't need the Lab aren't affected.
