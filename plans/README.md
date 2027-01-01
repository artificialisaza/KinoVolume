# KinoVolume masterplan

Written 2026-12-27 against commit `2be6ffa`. One plan per session. Each plan can be
handed to an agent that has never seen this project.

## How to use this

1. Give the agent one plan: "Execute `plans/001-test-baseline.md`".
2. Work in table order. Check "Depends on" before skipping ahead.
3. The agent updates the Status column: TODO, DONE, DONE, BLOCKED (reason) or
   REJECTED (reason).
4. Try the app yourself after each plan. Automated tests can't judge how it feels.

## Order and status

| Plan | Title | Priority | Effort | Risk | Depends on | Status |
|---|---|---|---|---|---|---|
| [001](001-test-baseline.md) | Get a green test baseline and a 3D test fixture | P1 | S | LOW | none | DONE |
| [002](002-result-mode-routing.md) | Stop Cuboid and Cylinder results being mixed up | P1 | M | MED | 001 | DONE, screen check pending |
| [003](003-frame-entry-and-crash-log.md) | Fix typed frame numbers and capture crash evidence | P1 | M | LOW | 001 | DONE, crash not reproduced |
| [004](004-panel-edges.md) | Remove the Mask Selection remnants around 2D and 3D panels | P2 | S | LOW | 001 | DONE, screen check pending |
| [005](005-honest-preview-quality.md) | Make "Full" quality stick and show real limits | P2 | M | MED | 001, 002 | DONE, screen check pending |
| [006](006-fill-export-parity.md) | Make the exported Fill cuboid match the preview | P1 | L | MED | 001, 002 | DONE, check in other 3D programs pending |
| [007](007-playhead-and-playback.md) | Add a playhead, playback and I/O marking | P1 | L | MED | 001, 003 | DONE, screen check pending |
| [008](008-live-fill-sliders.md) | Live sliders for Fill frame count and spacing | P1 | L | MED | 005, 006 | DONE, screen check pending |
| [009](009-orthogonal-live-frames.md) | Choose orthogonal display frames inside the 3D view | P1 | L | MED | 002, 007 | DONE, screen check pending |
| [010](010-background-export-and-efficiency.md) | Move exports off the interface and finish useful efficiency work | P2 | L | MED | 006, 008 | DONE, screen check pending |
| [011](011-camera-navigation.md) | Smooth navigation, spin controls and working clip plane | P1 | L | MED | 002 | DONE, trackpad feel pending |
| [012](012-mri-scan-animation.md) | MRI-style scanning through the Fill volume | P1 | L | MED | 008, 011 | DONE, screen check pending |
| [013](013-recording-and-camera-moves.md) | Record video from the 3D view and design camera moves | P1 | L | MED | 011, 012 | DONE, screen check pending |
| [014](014-lab-data-model.md) | Lab foundation, data model and project file | P1 | L | MED | 009 | DONE |
| [015](015-shots-and-features.md) | Shot list, film statistics and image features over time | P1 | L | MED | 014 | DONE |
| [016](016-lab-workspace.md) | The Lab tab, linked views, tools and timeline | P1 | XL (split into 016a-016d) | HIGH | 012, 014, 015 | DONE, screen check pending |
| [017](017-lab-charts-and-data.md) | Lab charts, data matrix, figures and reload | P1 | L | MED | 015, 016 | DONE, user check of one package and one graph pending |
| [018](018-lab-marks-and-time.md) | Lab: save the whole volume, a list of marks, choose the stretch | P1 | M | LOW | 017 | DONE, screen check pending |
| [019](019-lab-words-anywhere.md) | Lab: words on any stretch, dropped and dragged | P1 | M | MED | 017 | DONE, screen check pending |
| [020](020-lab-sections-page.md) | Lab: Sections with marks, one at a time, saved as a sheet | P1 | L | MED | 018, 019 | DONE, screen check pending |
| [021](021-lab-films-compared.md) | Lab: the same topic in several films, connected and counted | P1 | L | MED | 019 | DONE, screen check pending |
| [022](022-lab-charts-of-words.md) | Lab: charts of words and topics, and how they look | P1 | L | MED | 021 | DONE, screen check pending |
| [023](023-easy-guide.md) | An easy guide to the Lab, in the app and in the docs | P1 | M | LOW | 018-022 | DONE, screen check pending |
| [024](024-results-you-keep.md) | Results wait to be saved; one folder for captures | P1 | M | MED | 010 | DONE, screen check pending |
| [025](025-settings-you-keep.md) | Undo, presets, sessions, recent files | P1 | M | MED | 024 | DONE, screen check pending |
| [026](026-many-films.md) | Many films, one setting: a queue and comparison sheets | P1 | L | MED | 025 | DONE, screen check pending |
| [027](027-only-what-moves.md) | Only what moves stays visible (Fill volumes) | P1 | M | MED | 012, 014 | DONE |
| [028](028-looks.md) | Looks to keep and use again; volumes on comparison sheets | P1 | M | LOW | 012, 026, 027 | DONE |
| [029](029-blender.md) | The volume and its camera move as a Blender scene | P2 | M | LOW | 013, 027 | DONE |
| [030](030-pictures-of-shots.md) | Lab: one picture for each shot (still, average, movement), sorted by any measure | P1 | M | LOW | 020, 026 | DONE |
| [031](031-print.md) | The volume as a solid body for a 3D printer (STL, 3MF) | P2 | M | LOW | 027 | DONE, no real print yet |
| [032](032-first-steps.md) | First steps with an example film, a guide to the whole app, better cuts in old films | P1 | M | LOW | 023, 025 | DONE |
| [033](033-spanish.md) | Spanish interface and guides; no text is cut off, in both languages | P2 | L | MED | 032 | DONE |
| [034](034-shape-of-time.md) | Time along an arc, a twist, a staircase, a snail, a wave or a drawn line | P2 | L | MED | 027, 028 | DONE |
| [035](035-sound.md) | An extra: loudness, pitch and tones in the Lab and beside the volume | P2 | L | LOW | 022, 034 | DONE |
| [036](036-found-automatically.md) | Extras: subtitles as a track, speech and music found by a program, hearing the film while it plays | P2 | M | MED | 023, 035 | DONE |
| [037](037-people-and-things.md) | Extras: faces, shot scale, people, animals and vehicles found by a program | P3 | M | LOW | 036 | DONE |
| [038](038-two-colours-behind.md) | A background that goes from one colour to another | P3 | S | LOW | 028, 029 | DONE |
| [039](039-settings.md) | Settings for the whole app; it starts in English and the language is easy to find | P1 | M | LOW | 033 | DONE |
| [040](040-a-clearer-interface.md) | A clearer interface: what works, what gets in the way, one place for each job | P1 | S | LOW | 039 | DONE |
| 041 (in [040](040-a-clearer-interface.md)) | Building blocks: icons, sections that fold, the bar above a view, info buttons | P1 | M | LOW | 040 | DONE |
| 042 (in 040) | The window: seven kinds at a glance, top bar, Export menu, menu bar as the index | P1 | L | MED | 041 | DONE |
| 043 (in 040) | The 3D and 2D view: a bar with names and one column for how it looks | P1 | L | MED | 041 | DONE |
| 044 (in 040) | The Lab: tools as a menu that says what to do, a panel for each page, first steps | P1 | L | MED | 041 | DONE |
| 045 (in 040) | Guides, first steps, README and all pictures | P1 | L | LOW | 042, 043, 044 | DONE |
| [046](046-second-look.md) | A second look with fresh eyes: what was mended, the old and new places, and what could come next | P1 | M | LOW | 045 | DONE |

Effort: S under half a session, M about one, L one to two, XL several.

## Milestones

| Milestone | Plans | What you'll notice |
|---|---|---|
| 1. Trust it | 001-006 | exports match the preview, no mixed-up volumes, honest quality |
| 2. Comfortable | 007-010 | playback with I and O, live sliders, live orthogonal frames, no freezing |
| 3. Make videos | 011-013 | smooth camera, MRI scan, recording and camera moves |
| 4. The Lab | 014-017 | measuring, labelling, comparing, charts, data |
| 5. An easier Lab | 018-023 | marks and words anywhere, topics across films, charts of words, a guide |
| 6. A workshop | 024 on | results you keep, presets, undo, batches, looks, bent time, sound, objects to print, Blender, a tour, Spanish, settings |

- 004 and 011 can be done early if they matter more to you.
- 002 must come before 005, 006 and 011: they rely on correct scene handling.
- 006 before 008: the sliders use the scene description that 006 creates.
- 007 before 009: live frames use its background decoder.
- The Lab waits for 009, because a wrong time mapping would spoil every measurement.

## Your requests, and where they are

| Request | Plan |
|---|---|
| Fill export is wrong | 006 |
| Playhead, play, reverse, step, I/O, Space, arrows | 007 |
| Typing a frame number crashes | 003 |
| Judge EFFICIENCY_PLAN.md | 010 |
| Orthogonal frames chosen in 3D without saving them all | 009 |
| Live sliders for spacing and amount | 008 |
| Frames appearing one at a time, MRI view | 012 |
| Record button | 013 |
| Spin speed and direction | 011 |
| Other movements for video | 013, step 5 |
| Easier zoom and movement | 011 |
| The Lab | LAB_DESIGN.md, 014-017 |
| Colour-highlight similar sections of several films | LAB_DESIGN.md "Themes across films", 014, 016 |
| Full quality looks limited | 005 |
| Mask Selection visible at panel edges | 004 |
| Cylinder preview affected by cuboid changes | 002 |

## What was found

"Run" means it was reproduced; "read" means found in the code only.

| Finding | Evidence | Plan |
|---|---|---|
| Exported cut-outs lose transparency and are one-sided | run, and a real export | 006 |
| Fill export ignores the orientation on screen (first frame nearest, mirroring set by "Invert time"; both intended) | run | 006 |
| Void box export: front, bottom and sides mirrored or swapped, faces inside out; Orthogonal and planar horizontal pictures mirrored | run, fixed | 006 |
| Orthogonal vertical plane stands on the opposite side from the column it was cut from | run, **needs the user's decision** | 009 |
| Results are drawn according to the selected mode, not their own | read | 002 |
| Dragging the Slit-scan mask changes Cuboid borders | read | 002 |
| Typed Start beyond End leaves slider and boxes different | run | 003 |
| Crash when typing a frame number | **not reproduced** | 003 |
| Panel corners aren't painted | read, likely cause | 004 |
| Full quality resets to High | read | 005 |
| Detail lost above 16384 pixels | run | 005 |
| Each Fill "Apply" rebuilds everything (9.5 s for 120 test planes) | run | 008 |
| Clip plane button does nothing | run | 011 |
| Zoom changes the lens, and Reset doesn't restore it | run | 011 |
| 2 of 16 tests fail because of the tests | run | 001 |

## Considered and rejected

- **`onnxruntime-silicon`**: the installed package already offers CoreML.
- **Rust rewrite**: no measurement supports it.
- **Splitting all modes into classes at once**: high risk; done gradually instead.
- **Saving every orthogonal frame**: the user ruled it out; not needed.
- **Volume rendering instead of planes for Fill**: would blur cut-out edges and change the
  look. Worth a separate experiment, see below.
- **Bundling ffmpeg**: not needed for MP4 here; affects licence and size.

## Later ideas (no plan yet)

For artists:
- Two films woven into one volume, or one film's motion shaping another.
- Soft shadows and depth of field in the app itself; for now, a Blender scene (029) is the place
  to try them.

## Not checked

- `processing/rings_processor.py`, `processing/object_detector.py`,
  `ui/widgets/drawing_canvas.py` and the "Development Manual" weren't read closely.
- Exported GLB and OBJ files in Blender, Preview or web viewers; only read back and rendered in
  tests. (Blender scenes, 029, were compared in Blender.)
- The packaged app, installers, Windows and Linux.
- Real mouse and trackpad use, and the look of panels on screen.
- Licences and security of dependencies.
