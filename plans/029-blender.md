# 029: The volume and its camera move in Blender

## Why

The GLB and OBJ files carry the volume, but not the camera, the scan, the opacity or the move. An
artist who wants to go on in Blender (lamps, other objects, text, a longer film) had to build all
of that again. The user called this idea interesting.

## Decisions

- **"Blender scene" is one more kind of file in "Render video…"**, and "Save for Blender…" in the
  File menu leads there. So it works with every move, preset, spin and scan that a video can have,
  at any speed and size.
- **What moves in the app moves in Blender**: camera and lens, spacing, opacity of each plane, the
  scan with its cut and lift, "Show" with its amount, and the travelling frame of a volume that
  has none of its own. Each has one key for each picture, and none where nothing changes.
- **Blender builds the file itself** when it is on the computer: the app starts it without a
  window and runs `resources/blender/open_in_blender.py`. The `.blend` holds all pictures except
  those of the travelling frame. Without Blender the user gets a folder with the pictures, the
  same script and a note with four steps. Nothing has to be installed for KinoVolume.
- **The view is asked, not calculated again.** The job sets each moment in the view without
  drawing and writes down what is there, so scene and video can't drift apart.
- Pictures shine by themselves, as in the app. One number in the node group turns lamps on.
- The longest side is 1 m and the middle is the origin, because Blender's tools and lamps expect
  things of that size.

## What isn't the same

- Where see-through pictures lie over one another, Blender mixes light and the app mixes the
  colours of the screen. Those places are a little brighter in Blender.
- Blender sorts see-through objects by their middle. That is right for a stack seen from outside;
  with the camera between the planes, and for other volumes, the scene uses scattered pixels
  instead, which are right from everywhere but have some grain.
- Blends other than Standard, lines, the outline of the scan, frame numbers, titles and fades
  aren't in the scene. The read-me beside each file says what applies to it.

## Steps

1. `export/blender_scene.py` and the script. **Verify:** places and turns against the view's own
   camera; keys only where something changes; Blender missing, failing or stopped.
2. `ui/preview/blender_job.py`, with the signals of a video job. **Verify:** two moves at once;
   cancelling leaves nothing; the view is as before.
3. The dialog and the menu. **Verify:** by looking.
4. The same moment from the app and from Blender, side by side.

## What came out

Compared picture by picture on scenes from *Man with a Movie Camera*, in Blender 4.4.3 and again
in 5.3.1 for the filled volumes: solid, faint and cut-open volumes, six ready-made moves, "Show",
frames that were cut out before, a camera between the planes; and in 4.4.3 the hollow cuboid,
cylinder, orthogonal planes, planar slit-scan and slit-tear, still and with a scan. The mean
difference was between about 0.2 and 6 of 255, the most where many faint planes overlap.

Saving 60 planes and 48 pictures of a move (320 × 240 pixels) took one to three seconds, and 13
the first time Blender 5.3 was started on that computer.

Not checked: Windows, Linux, the packaged app, and Blender's own renderer Cycles.
