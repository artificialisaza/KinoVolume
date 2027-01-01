# Plan 013: Record video from the 3D view and design camera moves

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/preview/preview_3d.py ui/preview/camera_controller.py ui/main_window.py pyproject.toml macos.spec`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 011, 012
- **Category**: direction
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

The user wants finished videos from the 3D view without screen-recording software.
Screen recording also catches panels and dropped frames; rendering each frame on
purpose doesn't.

## Current state

- Only PNG stills: `Preview3D._capture` (433) uses `plotter.screenshot`.
- No `ffmpeg` on this Mac and no `imageio`. `cv2.VideoWriter` with `avc1` wrote H.264
  successfully here, so MP4 needs **no new package**.
- The floating panels are separate widgets, so images taken from the render window
  don't include them.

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

**In scope**: files in the drift check; new `ui/preview/video_recorder.py`,
`ui/preview/motion_timeline.py`, `ui/preview/record_panel.py`; tests.
**Out of scope**: sound; editing clips; bundling ffmpeg.

## Git workflow

- Branch: `advisor/013-recording-and-camera-moves`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Writer
`VideoRecorder(path, size, fps, kind)` on its own thread, with a queue limited to 8
frames. Kinds: MP4 (H.264 `avc1`), PNG sequence, PNG sequence with transparent
background. Make sizes even. Convert RGB to BGR. Write to a temporary name; rename
after a successful close. Report disk-full and codec errors.
**Verify**: write 60 numbered frames, reopen with OpenCV → 60 frames, right fps,
right size, right order, colours within 12 levels (H.264 is lossy).

### Step 2: Live record button
A red Record button and timer in the 3D panel. It captures what the user does,
interactively. Take a frame for each time slot; if the scene was too slow, repeat
the last picture so length stays correct, and report repeated frames at the end.
Stop with the same button or Escape. Save to `Captures/` and show "Reveal in
Finder". Block scene changes that would change the picture's size.
**Verify**: a 3-second fake-clock recording at 30 fps has 90 frames.

### Step 3: "Render video..."
Slower than real time, never drops frames, works above screen size. For each frame
i: `set_time(i / fps)` on camera and scan, render, capture. Options: 1080p, 4K,
square, vertical 9:16; 24, 25, 30, 60 fps; length; background; smoothing. Show a safe
frame for the chosen shape, a 5-frame test, progress, time left (from measured
frames), and cancel. Use a separate off-screen plotter if resizing the visible one
flickers. Check the size against the GPU limit from plan 005.
**Verify**: rendering twice gives identical PNG frames; 4K output is 3840x2160.

### Step 4: Motion timeline
Pure data, saved as JSON:

```python
@dataclass
class Keyframe: t: float; pose: CameraPose | None; scan: float | None; spacing: float | None; opacity: float | None; easing: str
```

"Add keyframe" stores the current view. A small timeline shows, moves, copies and
deletes them. `evaluate(t)` is pure. Loop option makes the end meet the start.
**Verify**: evaluation is exact at keyframes and continuous between them.

### Step 5: Ready-made moves
Each preset only creates keyframes, so it can be edited afterwards:

| Move | Good for |
|---|---|
| Turntable, 1 turn, perfect loop | installations, social clips |
| Scan through, front to back | showing the inside |
| Slow orbit with scan | the standard "MRI" shot |
| Push in, or fly through time | entering the film |
| Rise from front to top | from picture to time pattern |
| Accordion: spacing 0.1x to 5x | from solid block to separate frames |
| Build up, frame by frame | explaining how a volume is made |
| Peel | uncovering a later moment |
| Dolly zoom | flattening perspective (uses lens angle on purpose) |
| Face to volume | start on the flat slice, turn to reveal depth |
| Swing | a still image with life |

**Verify**: each preset renders 24 frames, all different, first equals last for
loops.

### Step 6: Film-maker's details
Optional overlays rendered into the video: title, frame number, source timecode,
time ruler, credit. Soft fade in and out. Save and load moves by name. "Render all
moves" queue.
**Verify**: the timecode drawn matches the scan's source frame through `time_map`.

### Step 7: Packaged app
Check in the built macOS app that MP4 writing works. If not, offer PNG sequences and
explain. ProRes with transparency can use an `ffmpeg` the user already has; look for
it on PATH and in Homebrew's folders and show the option only if found.
**Verify**: a manual check of the packaged app, reported.

## Test plan
`tests/test_video_recorder.py`, `tests/test_motion_timeline.py`,
`tests/test_render_video.py`.

## Done criteria
- [ ] Full suite exits 0.
- [ ] A 10-second 1080p turntable with a scan is rendered and opens in QuickTime.
- [ ] Cancelling leaves no partial file.

## STOP conditions
- `avc1` fails on the user's machine or in the package. Don't add an ffmpeg package
  without asking: it changes licensing and download size.

## Maintenance notes
Lab figures (plan 017) reuse `set_time` and the overlay drawing.
