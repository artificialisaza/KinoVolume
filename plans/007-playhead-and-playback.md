# Plan 007: Add a playhead, playback and I/O marking

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/frame_scrubber.py ui/widgets/range_slider.py ui/main_window.py models/video_source.py ui/preview/frame_viewer.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 001, 003
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Looking at another frame today means moving the In or Out mark. The user wants
Premiere-style control: a separate playhead, play in both directions, frame
stepping, and I / O to mark.

## Current state

- `RangeSlider` has two handles. Any click on the track grabs the nearest one
  (`mousePressEvent`), so it can't be used to look around.
- `MainWindow._on_frame_requested` seeks and decodes on the UI thread.
- Measured on a 3000-frame 720p H.264 file: a random seek takes 11-92 ms; the next
  frame in sequence takes 1.9 ms. Forward playback must read in sequence.
- `VideoSource.clone()` already gives another thread its own decoder.
- There are no keyboard shortcuts for this. `rg -n "QShortcut" ui` → none.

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

**In scope**: files in the drift check; new `models/frame_service.py`,
`ui/widgets/transport_bar.py`; tests.
**Out of scope**: audio; the 3D view's scan position (plan 012); the Lab
timeline (plan 016), which will reuse these pieces.

## Git workflow

- Branch: `advisor/007-playhead-and-playback`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Playhead in the slider
`RangeSlider` gets `playhead`, `set_playhead(v)` and `playhead_moved(int)`.
Drawing: a white ball with a thin line, above the marks. Interaction:
- Press on a mark's handle: drag that mark, as today.
- Press anywhere else: move the playhead there and drag it.
- The playhead can go outside In/Out and never moves the marks.
- If the ball covers a mark, the ball wins; the marks have tabs below the track
  so all three can always be grabbed.
**Verify**: mouse tests: a track click leaves `low()` and `high()` unchanged.

### Step 2: Frame service
`FrameService(QObject)` owns one worker thread with its own cloned
`VideoSource`. API: `request(index, generation)`, `play(start, stop, direction,
rate, loop)`, `pause()`, `close()`. Signals: `frame_ready(index, ndarray,
generation)`, `position(int)`, `stopped(reason)`.
- Requests while scrubbing: keep only the newest; drop stale generations.
- Forward: read in sequence. If decoding falls behind, skip showing frames, not
  time.
- Reverse: seek back by a block of 32 frames, decode it forward, show it
  backwards, and prefetch the block before it. Limit memory: at most 64 frames
  or 512 MB, scaled down to the widget's size.
- Closing or changing video joins the thread within 2 seconds.
**Verify**: with `numbered_video`, `decode_index` matches every index for
forward, reverse, scrubbing and stepping, including the first and last frames.

### Step 3: Transport bar
Buttons, left to right: go to In, previous frame, play reverse, play/pause, next
frame, go to Out, loop, Mark In, Mark Out. Add speed (0.25, 0.5, 1, 2x) and a
readout with frame and timecode. Playing covers the whole video by default; with
loop on, it repeats In to Out. Reuse the previous and next cut buttons, which
exist but are hidden, once they run on the worker.
**Verify**: each button has a tooltip with its shortcut and an accessible name.

### Step 4: Shortcuts

| Key | Action |
|---|---|
| Space | Play / pause |
| Left, Right | Previous / next frame |
| Shift+Left, Shift+Right | 10 frames |
| I, O | Mark In / Out at the playhead |
| Shift+I, Shift+O | Go to In / Out |
| J, K, L | Reverse, stop, forward (press again for faster) |
| Home, End | First / last frame |

Active only while the Mask Selection view is showing, and never while a text box,
number box or menu has the focus. Pressing Enter in a number box returns the
focus to the viewer. Note Space must not also press a focused button: give the
transport buttons `Qt.NoFocus`.
If marking In would place it at or after Out, move Out to the last frame. If marking
Out would place it at or before In, move In to frame 0. Show the change briefly.
**Verify**: key tests including typing "10" in the Start box (no action) and
Space right after clicking a button (one toggle only).

### Step 5: Connect
`state.initial_frame` and `last_frame` change only from marks. Drawing and
colour picking pause playback first. Stop playback when leaving the view, when
Generate starts, and when the window closes.
**Verify**: window test: start playback, switch mode, load another video, close →
no thread left running, no error.

### Step 6: Manual check
On the user's kind of material (long 1080p files, 25 fps): forward playback looks
smooth, reverse is steady, scrubbing keeps the window responsive.

## Test plan
`tests/test_playhead.py`, `tests/test_frame_service.py`, `tests/test_transport_keys.py`.

## Done criteria
- [ ] Full suite exits 0, run three times in a row (thread timing).
- [ ] `_on_frame_requested` no longer calls `get_frame` directly.
- [ ] 200 random scrub requests end showing the last one requested.

## STOP conditions
- Frames after a seek don't match their number for some file type (possible with
  variable frame rate or damaged files). Report the format; accuracy matters more
  than speed here.

## Maintenance notes
`FrameService` is the base for plans 009, 012 and 016. Audio would need
`QMediaPlayer` and frame/time syncing; it's left out on purpose.
