# Plan 017: Lab charts, data matrix, figures and reload

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- lab ui/lab pyproject.toml`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 015, 016
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The purpose of measuring is to interpret and publish: tables for analysis, graphs
for articles, infographics for exhibitions, and data that can be loaded again.

## Current state

`lab/tables.py` (plan 014) makes the tables. matplotlib 3.11 is already in the
environment because PyVista brings it; the app doesn't declare it.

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

**In scope**: new `lab/figures.py`, `ui/lab/charts_panel.py`,
`ui/lab/export_dialog.py`; declare `matplotlib` in `pyproject.toml`; tests.
**Out of scope**: online publishing; statistical tests of significance.

## Git workflow

- Branch: `advisor/017-lab-charts-and-data`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Chart functions
`figure(spec, tables) -> matplotlib.figure.Figure`, no interface code. A `spec` is plain
JSON, so charts are saved in the project and can be redrawn. Charts:

| Chart | Question it answers |
|---|---|
| Shot lengths over time, with moving average and trend | does the film speed up? |
| Shot length distribution (histogram, box) | is the editing regular or varied? |
| Group comparison (dots and medians) | how do two sections differ? |
| Feature over time with shot bands | where do brightness, colour or motion change? |
| Colour ribbon | the palette through time |
| Category timeline and totals | how much screen time does each label have? |
| Category by category matrix | which labels occur together? |
| Scatter of any two measures | is shot length related to motion? |
| Normalised rhythm curves | how do films of different length compare? |

Every chart has units, number of items, and source range. Colours readable for
colour-blind people; also a greyscale theme.
**Verify**: each chart renders from the golden project; one with no data shows an
explanation and doesn't fail.

### Step 2: Linked charts
Clicking a bar or dot moves the Lab cursor; selecting in the table highlights the
chart.
**Verify**: clicking shot 5's bar selects shot 5.

### Step 3: Data matrix
A view of the `matrix` from LAB_DESIGN.md: one row per shot (or per annotation, or per
fixed time step), one column per measure or category. Choose rows, columns, how to
combine values, and scaling (none, 0-1, z-score). Show it as numbers or a heat map.
Empty is not zero: leave blanks for missing values.
**Verify**: hand-checked 4x5 example, including a missing value and an overlap split by
time.

### Step 4: Export
- Tables: CSV, TSV, JSON. Excel only if the user wants it, since it needs a new package.
- Charts: SVG and PDF (text stays text), PNG at 300 or 600 dpi. Sizes for one column,
  two columns, slide and poster.
- "Research package": a folder with the `.kvlab`, all tables, chart files and specs,
  a `README.txt` explaining columns and units, a `codebook.csv`, and versions and
  settings. No video and no personal paths.
**Verify**: SVG contains `<text>`; the package has no absolute paths
(`rg -n "/Users/|C:\\\\" <package>` → no matches).

### Step 5: Volume figures
"Figure from 3D": the current view at up to 4x size, with chosen annotations, scale bar
in seconds, legend and transparent background. Send the scan or camera move to the
recorder with annotations.
**Verify**: the scale bar's length matches the time map within 1 pixel.

### Step 6: Load back
Opening a `.kvlab` restores data, charts, panels and views. Importing a table adds to
an existing project after a preview, matches by UUID, and asks about conflicts.
**Verify**: export, delete, import → same data. Reloaded chart files are identical
with a fixed hash salt and date setting.

### Step 7: Method notes
A short in-app page for each measure: what it means, its formula, when it misleads.
Add a citation line using `CITATION.cff`.
**Verify**: every measure in the menu has a page (checked in a test).

## Test plan
`tests/lab/test_figures.py`, `test_matrix.py`, `test_export_package.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] The package opens in a spreadsheet with accents intact (manual check).
- [ ] The user has made one graph they would publish.

## STOP conditions
- A chart needs data the project doesn't store: extend `lab/` first with a version
  change, don't calculate it in the chart.

## Maintenance notes
Chart specs are part of the file format; follow plan 014's version rules.
