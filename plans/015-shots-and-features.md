# Plan 015: Shot list, film statistics and image features over time

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- processing/scene_detector.py lab`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 014
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Shots are the basic unit for comparing parts of a film. Cinemetrics built a field
on this: [each shot's length is stored](https://cinemetrics.uchicago.edu/article/32a49136-82f9-4c57-bf6f-93bdfdd8f99f),
so averages, spread and rhythm can be studied. KinoVolume can add what that
approach doesn't have: the picture and the volume beside the numbers.

## Current state

`processing/scene_detector.py` finds one cut at a time by average pixel difference
with a fixed threshold of 25. It has no list, no fades, and the buttons that use it
are hidden. Flashes, fast movement and old, flickering prints will fool a fixed
threshold; the user's collection includes silent-era films.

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

**In scope**: new `lab/shots.py`, `lab/stats.py`, `lab/features.py`,
`processing/analysis_job.py`; reuse in `scene_detector.py`; tests.
**Out of scope**: interface (016), charts (017), AI shot-scale or face recognition.

## Git workflow

- Branch: `advisor/015-shots-and-features`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: One pass over the video
`AnalysisJob` reads frames in sequence at reduced size (width 320), computing for
each frame: difference in hue, saturation and brightness from the previous one,
mean brightness, contrast, mean colour in Lab colour space, colourfulness, edge
density, and motion (mean optical flow, optional because it's slower). Save to a
compressed `.npz` beside the project, keyed by video fingerprint and settings.
Progress, cancel, resume.
**Verify**: cached runs don't decode; results don't depend on batch size.

### Step 2: Cut detection
Compare each frame's change with a rolling average of its neighbours, which copes
better with fast movement; this is the approach of PySceneDetect's
[AdaptiveDetector](https://www.scenedetect.com/docs/head/api/detectors.html). Write
this small method here with NumPy. Fades: brightness falling below and rising above a
black level. Ignore one-frame flashes. Mark every result with a confidence and
`source = "auto"`. Changing sensitivity re-uses step 1 and is instant.
If quality is poor, PySceneDetect itself is an option:
[BSD 3-Clause](https://github.com/Breakthrough/PySceneDetect). Check first that it
doesn't pull in a second OpenCV package next to `opencv-python-headless`.
**Verify**: synthetic film with 20 cuts, 2 fades, a flash and a fast pan: at least
19 cuts found, at most 1 false.

### Step 3: Correction is part of the method
Functions: add, delete, move boundary, merge, split, confirm. Corrected items get
`source = "manual"` and survive a new detection. Report agreement: how many automatic
cuts were kept, moved, added or removed. Papers need that number.
**Verify**: re-detecting never changes manual boundaries.

### Step 4: Statistics
For any selection of shots: count, average shot length (ASL), median (MSL), standard
deviation, minimum, maximum, range, quartiles, coefficient of variation, and cuts per
minute. Rhythm: moving average and a polynomial trend, as
[Cinemetrics graphs do](https://cinemetrics.uchicago.edu/article/32a49136-82f9-4c57-bf6f-93bdfdd8f99f).
Use the population standard deviation, because a complete film is
[the whole population, not a sample](https://cinemetrics.uchicago.edu/article/616e7ecc-7915-4768-b84d-7dec79aa77c2?returnTo/article/e8c730d6-7312-4af6-9454-f9c847789752).
Say so in the interface. Shots cut off by the In/Out range are marked and excluded by
default.
**Verify**: values checked by hand for a 6-shot example.

### Step 5: Compare films of different length
Divide each film or section into N equal parts and calculate the ASL in each,
counting fractions of shots, as in the
[method described for Griffith's films](https://cinemetrics.uchicago.edu/article/9fd07292-d374-4606-b93c-4d31a0643541).
**Verify**: two versions of the same pattern at different lengths give the same curve.

### Step 6: Import shot lists
Read CSV with a column chooser (start/end in frames, seconds or timecode, or only shot
lengths) and EDL cut lists. Preview before importing.
**Verify**: export then import gives the same boundaries.

### Step 7: Use it elsewhere
Show cuts on the Mask Selection slider and enable Previous/Next cut from the cached
list. Double-clicking a shot sets In and Out (this slider feature already exists).
**Verify**: next cut answers under 50 ms with the cache.

## Test plan
`tests/lab/test_shots.py`, `test_stats.py`, `test_features.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] Report precision and recall on the synthetic film, and on one real 5-minute
  section corrected by hand with the user.

## STOP conditions
- Recall under 80% on the real section after adjusting sensitivity: stop and show the
  missed cuts before adding a dependency or a neural model.

## Maintenance notes
Detection settings and version are saved with results; never change defaults silently.
