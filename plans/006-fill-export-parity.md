# Plan 006: Make the exported Fill cuboid match the preview

> **Executor instructions**: Read `CLINE_MEMORY.md` first, then this whole file.
> Do the steps in order and run each **Verify** before moving on. If a STOP
> condition occurs, stop and report; do not improvise. When finished, update
> this plan's row in `plans/README.md`.
> If the kluster review tools exist in your session, run them after every file
> change as the workspace rules require, and run its dependency check before
> installing a package. If they don't exist, say so in your report.
>
> **Drift check (run first)**:
> `git diff --stat 2be6ffa..HEAD -- export/mesh_exporter.py ui/preview/preview_3d.py ui/main_window.py ui/sidebar/cuboid_controls.py ui/sidebar/export_controls.py`
> Earlier plans are expected to have changed some of these files. Line numbers
> below are from `2be6ffa`: find code by symbol name, and compare the excerpt's
> logic with the live code. If the logic differs for a reason no completed plan
> explains, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: MED
- **Depends on**: 001, 002
- **Category**: bug
- **Planned at**: commit `2be6ffa`, 2026-12-27

## Why this matters

This is the user's main reported bug: the 3D preview is good, the exported file
is not. There are several causes, and all come from preview and export each
having their own idea of the scene.

## Current state

Checked by running the exporter and by reading a real export the user made on
2026-12-27 (77 cut-out frames with transparency, GLB):

```
meshes 8, images 8 (PNG with alpha)
material: {'pbrMetallicRoughness': {...}, 'doubleSided': False}   # no alphaMode
last plane at z = 0.368 of an intended 0.400
```

| # | Fault | Evidence |
|---|---|---|
| 1 | Cut-outs become solid rectangles. No `alphaMode` is written, so glTF treats the image as opaque and ignores alpha. | real file; [glTF 2.0, Alpha Coverage](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) |
| 2 | Planes vanish from behind. `doubleSided` is false, so viewers cull the back. | real file; [glTF 2.0, Double Sided](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) |
| 3 | Only 8 of 77 frames were exported, and the last frame is dropped, because selection is `range(0, n, step)`. | real file |
| 4 | Density and spacing changed in the 3D panel never reach the file. Export runs once, right after generation, with the sidebar's values. | `main_window.py:577-579, 687-719` |
| 5 | The preview shows the first frame nearest and the picture mirrored; "Invert time" mirrors the picture back without changing the order. **The user wants this (2026-12-27); it is not a fault.** The export ignores both. | off-screen render, user |
| 6 | OBJ materials have no opacity map (`map_d`), and textures point into the `frames` folder, so moving the OBJ breaks it. | `mesh_exporter.py:765-769` |
| 7 | "Pad gaps" is broken: OBJ never uses it (`plane_gap = ... if not pad_gaps else 0.0`), and GLB writes 8 vertices with 4 texture coordinates and 4-corner faces. | exporter run |
| 8 | Export errors are only printed to the console. | `main_window.py:577-644` |

Preview camera: it sits at -Z looking towards +Z with Y up, so **+X points to the
viewer's left**. Most external viewers look from +Z, with +X to the right.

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

Optional external check: the Khronos glTF Validator. If using a web version, upload
only synthetic test files, not the user's material.

## Scope

**In scope**: new `export/fill_scene.py`; Fill methods of
`export/mesh_exporter.py`; `Preview3D.display_cuboid_fill`; Fill export wiring in
`ui/main_window.py`; an export button; Void OBJ texture extension fix (line 42).
**Out of scope**: sliders and texture caching (plan 008); background thread
(plan 010); solid printable volumes (see Maintenance notes).

## Git workflow

- Branch: `advisor/006-fill-export-parity`, from the branch holding the plans it depends on.
- Commit once per step or logical unit, with a short imperative message.
- Do not push or open a pull request unless the user asks.

## Steps

### Step 1: Failing tests first
With the asymmetric fixtures, assert for GLB: `alphaMode` is `BLEND` or `MASK`
for RGBA input and `OPAQUE` for RGB; `doubleSided` true; first and last frames
present. Add tests that pin today's preview: first frame nearest the default camera,
picture mirrored, and un-mirrored after "Invert time". These pass before and after.
**Verify**: they fail.

### Step 2: One scene description
`export/fill_scene.py`, no Qt or VTK imports:

```python
@dataclass(frozen=True)
class FillLayout:
    frame_indices: tuple[int, ...]  # into the sorted frame files
    z: tuple[float, ...]            # 0..depth in preview units, same order
    width: float
    height: float
    depth: float
    picture_flipped: bool = False    # the "Invert time" button in Fill

def select_frames(n_total, count) -> tuple[int, ...]
def build_layout(width, height, n_total, count, depth_factor, picture_flipped=False)
```

Rules: `select_frames` spreads frames evenly, always including first and last, no
duplicates. `depth = 0.4 * max(width, height) * depth_factor` (today's look).
Frame order never changes: the first frame is always at z = 0. Provide
`count_from_step(n_total, step)` so existing "every N" settings still work.
**Verify**: unit tests for n = 1, 2, 77, 300; count 1, 2, n, and more than n.

### Step 3: Build the preview from the same description
Build planes from `FillLayout`. Keep today's look exactly: `u = 0` at `x = 0`, and the
picture flipped when `picture_flipped`.
**Verify**: the pinned tests from step 1 still pass.

### Step 4: Write a correct GLB
Export the preview scene rotated 180 degrees about Y so that the default +Z view
in other programs matches the app's front view: `x_out = W - x`, `z_out = depth - z`.
This is a turn, not a mirror: the object is identical. The first frame is nearest the
viewer, and the picture is mirrored or not exactly as on screen.
For each material set `doubleSided=True`, plus alpha:
- "Smooth edges" (default for cut-outs): `alphaMode="BLEND"`.
- "Hard edges": `alphaMode="MASK"`, `alphaCutoff=0.5`. Offer it because the
  glTF specification says BLEND support varies between viewers, while MASK needs
  no sorting.
- RGB frames: `OPAQUE`.
Name nodes `frame_000123` with the **source video** frame in `extras`.
**Verify**: reload with `pygltflib`; step 1 tests pass; each primitive has equal
vertex and texture coordinate counts.

### Step 5: Write a self-contained OBJ
Copy the selected textures to `<name>_textures/`, use relative names without
spaces, add `map_d` for RGBA (write a separate greyscale alpha PNG, since support
for reading alpha from an RGBA `map_d` varies), and set `illum 1`. OBJ has no
standard double-sided flag: write a second reversed face for each plane.
Fix the hardcoded `.png` for Void when TIFF was chosen.
**Verify**: move the folder elsewhere in a test and reload with trimesh; every
file named in the MTL exists.

### Step 6: Export what is on screen
Add "Export this view..." to the 3D panel. It exports the current layout
(count, spacing, inversion), edge type and format. Keep the automatic export
after generation, using the same function. Dialog: number of planes (current or
all), texture size (Original, 2048, 1024), estimated file size. Record the
settings in metadata.
**Verify**: test: change count to 25 and spacing to 3x, export, reload → 25
planes and matching depth.

### Step 7: Remove pad gaps
It's hidden and broken. Delete its parameters, checkbox and state field.
**Verify**: `rg -n "pad_gaps" --glob '*.py'` → no matches.

### Step 8: Report failures
Replace the `print` warnings with a visible message giving the reason and folder.
Write to a temporary name and rename on success so no half file is left.
**Verify**: a test makes the exporter raise and asserts the message.

### Step 9: Compare images and check in real programs
Automated: render the exported GLB with `pyvista.read`/`import_gltf` from the
equivalent camera and compare with the preview. Require matching silhouettes
(overlap above 0.98) and the same left/right colour order, flipped and not.
Manual: open a cut-out GLB in Blender and in one web viewer, and an OBJ in
Blender. macOS Quick Look and Preview don't reliably represent every glTF
feature, so don't judge by them alone.

## Test plan
`tests/test_fill_scene.py`, `tests/test_fill_export.py`: all of the above, plus
RGB, RGBA, TIFF, a folder name with spaces and accents, and one frame.

## Done criteria
- [ ] Full suite exits 0.
- [ ] A cut-out GLB has `alphaMode` and `doubleSided: true` on every material.
- [ ] Preview and export both use `build_layout`:
  `rg -n "build_layout" ui export` shows both.
- [ ] Manual results name the programs and versions used.

## STOP conditions
- trimesh drops `alphaMode` or `doubleSided` when saving: write those fields with
  `pygltflib` afterwards. If that also fails, report.

## Maintenance notes
- BLEND can still sort differently in different viewers. That is a format limit,
  not an export bug; Hard edges is the portable choice.
- Stacked planes have no thickness, so they aren't printable. A solid export of a
  cut-out subject (marching cubes on the alpha volume, to STL or 3MF) is in the
  README backlog.
