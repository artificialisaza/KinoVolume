# Plan 004: Remove the Mask Selection remnants around 2D and 3D panels

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/widgets/preview_toolbar.py ui/preview/slice_preview.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: 001
- **Category**: bug
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Slivers of the Mask Selection view show at the edges of the floating panels,
which looks broken in screenshots and recordings.

## Current state

Likely cause, found by reading (not visually reproduced). Both
`_RoundedPanel` (`ui/preview/preview_3d.py:33-51`) and `PreviewToolbar`
(`ui/widgets/preview_toolbar.py:191, 439-447`) promise Qt that they paint every
pixel, then paint only a rounded rectangle:

```python
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        ...
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1),
                                float(self._radius), float(self._radius))
```

The four corners and the last row and column are never painted, so whatever was
in that memory before, such as the previous page, stays visible. The code comment
says the opaque attribute prevents the 3D view bleeding through, so simply
removing it may bring back an older problem.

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

**In scope**: the three files listed in the drift check, and a test.
**Out of scope**: restyling the panels; the VTK setup.

## Git workflow

- Branch: `advisor/004-panel-edges`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Capture the fault
On a real screen, open Mask, then 3D, then 2D, and take a screenshot of each
panel's corners.

### Step 2: Paint the full rectangle first
In both `paintEvent`s, before the rounded rectangle:
`painter.fillRect(self.rect(), self._backdrop)`, where `_backdrop` is the current
3D/2D background colour. Update it from the background colour control. Move this
into one shared `ui/widgets/opaque_panel.py` base class.
**Verify**: a test grabs each panel over a magenta parent and finds no magenta
and no uninitialised pixels at the four corners and the right and bottom edges.

### Step 3: Fill the 2D canvas
Make the 2D canvas `paintEvent` fill its background when no image is loaded.
**Verify**: the same corner test for the empty 2D view.

### Step 4: Manual check
Repeat step 1 on a Retina screen, with panels collapsed and expanded, after
resizing, and with a light background.

## Test plan
`tests/test_panel_painting.py`: panel and toolbar, two backgrounds, collapsed and
expanded.

## Done criteria
- [ ] Full suite exits 0.
- [ ] Before and after screenshots are described in the report.

## STOP conditions
- Remnants remain after step 2. The cause is then stacking of the native 3D
  surface. Report; the next option is docking the panel beside the 3D view
  instead of floating it, which needs the user's agreement.

## Maintenance notes
New floating panels (scan, record, Lab) must inherit from the shared base.
