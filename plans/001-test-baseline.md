# Plan 001: Get a green test baseline and a 3D test fixture

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- tests pyproject.toml audit_script.py audit_exporter.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: tests
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

Every later plan relies on tests to prove it broke nothing. Today two tests
fail because the tests are wrong, pytest isn't installed in `.venv`, and nothing
covers the 3D view, export or the main window.

## Current state

Confirmed by running the suite: 14 pass, 2 fail.

- `tests/test_processors.py:183` asserts `left.shape[:2] == (nframes, mask_h)`,
  but the void processor deliberately saves side faces as
  `(mask_h, nframes)`. `Preview3D.display_cuboid` documents this: "left/right
  are (mask_h, num_frames, 3) cols=time, rows=height". Fix the test, not the code.
- `tests/test_video_source.py:76-78` compares a `np.uint8` with
  `pytest.approx(25, abs=5)`; the subtraction overflows. Cast to `int`.
- `audit_script.py` calls exporter methods that no longer exist
  (`export_cuboid`, `export_cylinder`) and expects old Fill geometry.
- `pyproject.toml` already lists `pytest>=7.0` under the `dev` extra.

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

Install once: `.venv/bin/python -m pip install -e ".[dev]"`.

## Scope

**In scope**: `tests/`, `audit_script.py`, and `audit_exporter.py` (delete the
two audit scripts only after step 4 replaces what they check).

**Out of scope**: all application code. No source file may change in this plan.

## Git workflow

- Branch: `advisor/001-test-baseline`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Fix the two wrong assertions
Change the `left` assertion to `(mask_h, nframes)` and add the same for `right`.
Wrap the pixel values in `int(...)`.
**Verify**: `.venv/bin/python -B -m pytest -q` → `16 passed`.

### Step 2: Add `tests/conftest.py`
Provide these fixtures:
- `qapp`: one session-wide `QApplication`, with `QT_QPA_PLATFORM` set to
  `offscreen` before PySide6 is imported.
- `numbered_video(tmp_path)`: 120 frames, 320x180, each frame encoding its own
  index as 12 black/white blocks so a test can decode which frame it received.
  Provide a `decode_index(frame)` helper. Use `mp4v`, falling back to `MJPG`.
- `asymmetric_frames(tmp_path)`: `frame_000000.png`... where the left half is
  red, the right half green, with a blue block in the top-left corner whose
  brightness encodes the index. Variants: RGB, and RGBA with a transparent hole.
- `preview3d`: a `Preview3D` whose `QtInteractor` is replaced:

```python
class FakeInteractor(pv.Plotter):
    def __init__(self, parent=None):
        super().__init__(off_screen=True, window_size=(800, 600))
        self.interactor = QWidget(parent)
monkeypatch.setattr("ui.preview.preview_3d.QtInteractor", FakeInteractor)
```

This was tried on this machine and renders with the real GPU (Apple M1).
**Verify**: a smoke test calling `preview3d.display_cuboid_fill(...)` with 10
frames passes and `len(preview3d._mesh_actors) == 1` or more.

### Step 3: Isolate user files
`utils/settings.py` writes `~/.kinovolume_settings.json` and generation defaults
to `~/Desktop/KinoVolume`. Add an autouse fixture that points `HOME` at
`tmp_path` and patches `utils.settings.SETTINGS_FILE`.
**Verify**: run the suite, then
`find ~/Desktop/KinoVolume -newer tests/conftest.py -maxdepth 1` → no output.

### Step 4: Replace the audit scripts
Add `tests/test_mesh_export.py` covering: void OBJ and GLB load with trimesh and
have 6 faces' worth of geometry; cylinder OBJ and GLB load; Fill OBJ and GLB have
one plane per selected frame. Do not test Fill appearance yet (plan 006).
Delete the two audit scripts.
**Verify**: full suite exits 0; `rg -n "audit_(script|exporter)" --glob '!plans/**'`
→ only historical mentions in docs, if any.

## Test plan
The plan is itself tests: 16 existing plus at least 6 new.

## Done criteria
- [ ] Full suite exits 0 with at least 22 tests.
- [ ] `git diff --name-only 2be6ffa -- ui models processing export utils main.py config.py` prints nothing.
- [ ] Running the suite creates nothing in the user's home or Desktop.

## STOP conditions
- Either failing test turns out to reveal a real application defect.
- The `FakeInteractor` segfaults.

## Maintenance notes
Later plans extend `conftest.py`; keep fixtures small so the suite stays under a
minute.
