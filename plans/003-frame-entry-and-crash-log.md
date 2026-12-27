# Plan 003: Fix typed frame numbers and capture crash evidence

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/frame_scrubber.py ui/widgets/range_slider.py ui/main_window.py main.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW
- **Depends on**: 001
- **Category**: bug
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Typing a frame number leaves the boxes and slider disagreeing, and the user
reports crashes when doing it. The mismatch is reproduced and has a clear cause.
**The crash was not reproduced**: 40 random typed edits in the real main window
on a 3000-frame 720p H.264 file survived, and no matching macOS crash report was
found. So this plan fixes the known fault, removes the most plausible crash and
freeze causes, and records evidence in case it happens again.

## Current state

Reproduced with a 3000-frame video:

| Action | Boxes afterwards | Slider afterwards |
|---|---|---|
| End is 500, type Start 1200 | 1200 / 1201 | 500 / 1201 |
| Type Start 2999 (last frame) | 2999 / 2999 | equal, which Generate rejects |
| Type 99999 | becomes 999 | extra digits silently dropped |

Cause, `ui/preview/frame_scrubber.py` `_on_spin_finished`:

```python
        self.slider.set_low(initial)
        self.slider.set_high(last)
```

and `ui/widgets/range_slider.py`:

```python
    def set_low(self, value):
        value = max(self._minimum, min(value, self._high))
```

`set_low` is clamped to the **old** high value before the new high is set.

Also: `MainWindow._on_frame_requested` (346) decodes on the UI thread. A seek
measured 11-92 ms at 720p; long-GOP 1080p or 4K files will be slower, and the
interface freezes for each one.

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

**In scope**: `ui/preview/frame_scrubber.py`, `ui/widgets/range_slider.py`,
`main.py`, new `utils/crash_log.py`, tests.

**Out of scope**: playback and moving decoding off the UI thread (plan 007).

## Git workflow

- Branch: `advisor/003-frame-entry-and-crash-log`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Atomic range setter
Add `RangeSlider.set_values(low, high)`: sort, clamp to min/max, set both, one
`update()`. Use it in `configure` and `_on_spin_finished`.
**Verify**: a test for the first table row gives slider 1200/1201.

### Step 2: Valid range rule
Keep `start < end` whenever the video has at least 2 frames. Typing Start = last
frame gives `last-1 / last`. Typing End = 0 gives `0 / 1`. Single-frame videos
give `0 / 0` and disable Generate with an explanation.
**Verify**: tests for both ends and 1-frame and 2-frame videos.

### Step 3: Explain out-of-range entries
Let the box accept more digits than the maximum, then clamp on commit with a
short inline message ("Last frame is 2999"). Override `QSpinBox.validate`/`fixup`
in a small subclass; also accept timecodes `HH:MM:SS` and `HH:MM:SS:FF`.
**Verify**: typing `99999` commits 2999; `00:00:10` at 30 fps commits 300.

### Step 4: Avoid duplicate events
`editingFinished` fires on Enter and again on focus loss. Remember the last
committed pair and emit `range_changed` only when it changed.
**Verify**: Enter then focus loss emits once.

### Step 5: Crash log
`utils/crash_log.py`: `install()` opens
`~/Library/Logs/KinoVolume/crash.log` (platform-appropriate elsewhere), enables
`faulthandler` on it, and wraps `sys.excepthook` and `threading.excepthook` to log
a traceback with app version, OS and package versions. Log no video paths or
names. Call it first in `main.py`. Rotate at 1 MB. Add "Help > Open log folder".
**Verify**: a subprocess test runs `install()` then `faulthandler._sigsegv()` and
finds a traceback in a temporary log path.

### Step 6: Try the user's case again
Ask the user for the video format, resolution and exact action if the crash
persists after step 5; attach the log.

## Test plan
`tests/test_frame_scrubber.py`: all table rows, 200 random edits asserting
`boxes == slider == state`, single emission, timecodes.

## Done criteria
- [ ] Full suite exits 0.
- [ ] 200 random edits never leave boxes, slider and project state different.
- [ ] Final report says "crash not reproduced" unless it truly was.

## STOP conditions
- A test run segfaults: keep the log, stop, report the traceback.

## Maintenance notes
Plan 007 adds a playhead to the same slider; keep `set_values` the only way to
change both marks.
