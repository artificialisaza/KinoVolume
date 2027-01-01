# Plan 002: Stop Cuboid and Cylinder results being mixed up

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- ui/main_window.py ui/preview/preview_3d.py ui/preview/frame_viewer.py ui/sidebar`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: 001
- **Category**: bug
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

This is the "weird bugs in the cylinder 3D preview when I modify the cuboid
void". The app decides how to draw a finished result from the mode selected in
the sidebar **now**, not the mode that **made** it. A cylinder result opened
while Cuboid is selected is sent to the cuboid drawing code, and the reverse.

## Current state

Found by reading the code paths; not reproduced on screen. Step 1 reproduces it.

`ui/main_window.py`, `_on_preview_toggle` (902-951):

```python
            elif result and "face_paths" in result:
                if self.state.current_mode == "Cylinder":
                    self._show_cylinder_3d_preview(result)
                else:
                    self._show_3d_preview(result)
```

- The 2D branch and `_on_export_pdf` (1342-1400) use `current_mode` the same way.
- `_on_mode_changed` (435-460) leaves `_last_result` and the 3D button active.
- `_load_preview_from_metadata` (1028) reads the saved `mode`, uses it for the
  first draw, then forgets it. Toggling Mask then 3D hits the same bug.
- `_on_preview_loaded` (964-1026), the fallback without metadata, builds results
  with no mode at all.
- The generic `Preview3D` keeps `_time_inverted`, `_wireframe_on` and
  `_clip_plane_on` across unrelated scenes. Confirmed by running: after
  turning wireframe on and redrawing, the flag stays `True` but the new actors
  are drawn as `Surface`.
- Second cross-talk, `main_window.py:291-293`: one drag signal feeds two modes.

```python
        self.frame_viewer.cuboid_border_dragged.connect(self.cuboid_controls.set_borders_from_drag)
        # Slitscan uses same border-drag signal but routed to slitscan controls
        self.frame_viewer.cuboid_border_dragged.connect(self._on_slitscan_border_drag)
```

  So dragging the Slit-scan mask overwrites the Cuboid borders, and vice versa.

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

**In scope**: `ui/main_window.py`, `ui/preview/preview_3d.py`,
`ui/preview/frame_viewer.py` (signals only), new `models/result.py`,
`tests/test_result_routing.py`.

**Out of scope**: splitting `ProjectState` or `MainWindow` into per-mode classes;
the metadata file format (plan 009 changes it).

## Git workflow

- Branch: `advisor/002-result-mode-routing`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Write failing tests
Build a `MainWindow` with `ui.preview.preview_3d.QtInteractor` faked. Replace the
`_show_*` methods with recorders. Set `_last_result` to a cylinder result, switch
to Cuboid, call `_on_preview_toggle(2)`. Expect the cylinder method. Add the
reverse, the 2D toggle, and PDF export.
**Verify**: the new tests fail for the reason above.

### Step 2: Tag results
In `models/result.py`:

```python
RESULT_MODE_KEY = "result_mode"
def tag_result(result: dict, mode: str) -> dict: ...   # returns a new dict
def result_mode(result: dict) -> str | None:           # tag, else infer
```

Inference for untagged results: `fill_mode` → Cuboid; `face_paths` containing
`surface` → Cylinder; `face_paths` containing `front` → Cuboid; `orthogonal` →
Slice; `rasterized_lines` → Slit-tear; `sampling_mode` → Slit-scan; else `None`.
Capture the mode when Generate is pressed (not when it finishes) and tag at every
assignment of `_last_result`: `rg -n "_last_result =" ui/main_window.py`.
**Verify**: unit tests for every inference case pass.

### Step 3: Route on the tag
Create one method, `_present_result(result, view)`, that maps
`(result_mode, view)` to a `_show_*` call. Use it in `_on_preview_toggle`,
`_on_generation_finished`, `_on_export_pdf` and both load paths. Only controls
for **new** work may read `state.current_mode`.
**Verify**: step 1 tests pass;
`rg -n "current_mode" ui/main_window.py` shows no use that picks how to draw or
export an existing result.

### Step 4: Make the relationship visible
When a result exists and the sidebar mode differs, keep it viewable and show its
origin on the 3D/2D buttons' tooltip, e.g. "Showing: Cylinder result". Enable the
buttons from what the **result** supports, not from the sidebar mode.
**Verify**: a test asserts a cylinder result stays viewable under Cuboid.

### Step 5: Split the drag signal
Add `slitscan_border_dragged` to `FrameViewer`; emit it from the Slit-scan drag
branch (near line 680) and connect it only to `_on_slitscan_border_drag`.
**Verify**: a test drags in each mode and asserts the other mode's four border
values don't change.

### Step 6: Reset scene state between results
Add `Preview3D.begin_scene(scene_id)`, called first in every `display_*`. If the
id differs from the last scene, reset time inversion, clip plane, plane widgets,
rotation and fill-only rows. If it's the same scene (quality change), keep them
and reapply wireframe to the new actors.
**Verify**: tests for "same scene keeps wireframe on the actors" and "new scene
clears inversion and wireframe".

### Step 7: Manual check
On a real screen: generate a Cylinder; switch to Cuboid; edit borders; open 3D →
still the cylinder. Generate Cuboid Void; switch to Cylinder; open 3D → the box.
Reload each saved folder and repeat.

## Test plan
`tests/test_result_routing.py`: routing matrix (6 modes x 2D/3D/PDF where
supported), inference, signal isolation, scene reset.

## Done criteria
- [ ] Full suite exits 0, including the routing matrix.
- [ ] `rg -n "cuboid_border_dragged" ui` shows no Slit-scan emit or connection.
- [ ] Step 7 recorded as done, or reported as not done.

## STOP conditions
- After routing is fixed the cylinder still looks wrong when no other mode was
  touched: that's a separate defect. Capture a screenshot and report.

## Maintenance notes
Every new result type must be added to the routing table and its test matrix.
