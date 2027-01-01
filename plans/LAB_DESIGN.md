# The KinoVolume Lab: design

Reference for plans 014 to 017. Decisions here are proposals to try with the user,
apart from the units rules, which must hold.

## Purpose

Let a media researcher treat a film as an object with depth: look inside it, measure
it over time, label it, compare parts, and leave with data and figures.

What each source of inspiration contributes:

| Tool | What to borrow | What KinoVolume adds |
|---|---|---|
| [Cinemetrics](https://cinemetrics.uchicago.edu/article/32a49136-82f9-4c57-bf6f-93bdfdd8f99f) | storing every shot's length; averages, spread, trend lines; user-defined tags | the picture behind each number |
| [ImageJ](https://imagej.net/ij/docs/guide/146-30.html) | choose measurements, region list, results table, measuring one region through a whole stack | the stack is a film, with time in seconds |
| [3D Slicer](https://slicer.readthedocs.io/en/latest/user_guide/modules/markups.html) | lines, angles, planes and boxes that are visible in slice and 3D views; click a point to jump to it everywhere | time as the third axis |
| [ELAN](https://www.mpi.nl/tools/elan/ELAN_Manual.pdf) | unlimited named tiers, fixed word lists, tab-separated export | measuring, not only transcribing |
| [VIAN](https://onlinelibrary.wiley.com/doi/full/10.1111/cgf.13676) | film segments, colour analysis and vocabulary in one place | spacetime volumes and slices |

## Who it's for: three questions

1. **Rhythm.** "Does the second half cut faster, and is that also visible in movement?"
2. **Space.** "How long is the left side of the frame empty, and when?"
3. **Movement.** "How fast does this train cross, compared with that one?" On a time
   slice a moving edge is a slanted line, and its slope is its speed. This is what
   volumes offer that shot counting doesn't.

## Layout

```
+--------------------------------------------------------------------------+
| Project: name *   Save  Undo Redo | V T P L A R S B | Snap  Units  Export |
+-----------+----------------------------------------------+---------------+
| VOLUMES   |  FRAME (x, y)         |  3D VOLUME           | INSPECTOR     |
|  Film A   |     crosshair         |    brackets, pins,   |  Label        |
|  Film B   |     regions           |    boxes, scan frame |  Category     |
| TRACKS    |-----------------------+----------------------|  Start  End   |
|  Shots    |  SIDE SLICE (time, y) |  TOP SLICE (x, time) |  Duration     |
|  Scale    |     slope, spans      |     slope, spans     |  +/- error    |
|  Theme    |                       |                      |  Note, tags   |
| CODEBOOK  +----------------------------------------------+  Statistics   |
|  1 Close  | transport | playhead | 00:12:04:11           |               |
|  2 Medium | overview  |======[visible part]=======       |  GROUPS       |
|  3 Long   | Shots     ||  ||||  |   |  ||               |  A 24 shots   |
|           | Theme     |  city   |   river   |            |  B 31 shots   |
|           | Brightness ~~~~\__/~~~~                      |  difference   |
+-----------+----------------------------------------------+---------------+
| [Observations] [Shots] [Matrix] [Charts]     filter...     48 of 212      |
+--------------------------------------------------------------------------+
```

Look: neutral dark grey, one accent colour, numbers in aligned digits, thin lines.
Colour is kept for the researcher's categories. All panels can be hidden or resized.
Under 1200 pixels wide, the inspector becomes a drawer and one view shows at a time.

## Themes across films

A **theme** is a named, coloured group whose members are sections of any film in the
project: "Trains arriving", "Empty rooms", "Hands". It answers "where does this happen,
in all my films, and does it look alike?"

- **Making one:** select sections (or mark In and Out), press the theme's key or pick its
  colour. The same colour then appears wherever those sections are drawn: the timeline of
  each film, the edges of the section in its volume, table rows and charts.
- **Strips view:** every film is one horizontal strip, stacked under each other, with
  theme sections in colour. Length is in seconds or % of film (needed when films differ
  in length). Click a section to open it.
- **Theme view:** choose one theme and see its sections side by side, from all films, as
  small volumes with the same scale, camera and playback. "Same scale" means the same
  seconds per unit of depth, so a longer section really is longer.
- **Highlight:** "Only this theme" fades everything else in the volume and timelines. Two
  or more themes can be on at once.
- **Overlap:** a section can belong to several themes. Draw stacked coloured lines, never
  a mixed colour.
- **Colour isn't the only sign:** each theme also has a short letter code, for greyscale
  print and colour-blind readers. The default palette is colour-blind safe.
- **Numbers:** per theme and per film: count, total time, share of the film, ASL, and mean
  brightness, colour and movement. State the number of films as well as sections, because
  ten sections from one film aren't ten independent cases.
- **Films with different sizes or frame rates:** compare seconds, % of width and %
  of film. Never compare raw pixels or frames across films.

## Units rules (must hold)

1. **Source frame numbers are the truth.** Seconds = frame / fps, calculated when shown.
2. **Volume position is not time.** With skip 10, neighbouring layers are 10 frames
   apart. Always convert with `models/time_map.py`.
3. **Drawn depth means nothing.** Spacing is an artistic setting; no measurement may use
   3D scene coordinates.
4. **Time and picture distance don't mix.** Never give one "length" for a line that
   crosses both. Report duration, distance in the picture, and speed separately.
5. **Show the uncertainty.** A boundary read from a volume with skip k is known to
   within k frames. "Refine" looks at the source frames and reduces this to 1.
6. **Blank is not zero.**
7. **Times are half-open.** A span covers `start` up to but not including `end`, so
   neighbouring shots don't overlap and durations add up. Convert at the edge of the
   Lab: the app's In/Out marks include the last frame.
8. **Pixels are source pixels**, not cropped or shrunken ones. Non-square pixels: use
   the display aspect ratio for angles and say so.

## Measurements

| Kind | Result | Formula |
|---|---|---|
| Time span | duration (frames, s, % of film) | `end - start` |
| Point | frame, x, y, colour | average of 3x3 pixels |
| Line in the picture | length (px, % of width), angle | ordinary geometry |
| Motion slope | speed in px/s and % of width/s, direction | `dx / dt`; only the part along the slice |
| Region | area, brightness, colour, contrast | over the pixels inside |
| Region through time | the same, for each frame | one row per frame |
| Box | region plus span | averages and activity (mean frame difference) |
| Count | events per minute | number / duration |
| Track coverage | screen time per category | sum without double counting |
| Shot group | count, ASL, MSL, spread, cuts per minute | see plan 015 |

Speed is speed **in the picture**. It isn't real-world speed unless the camera is still
and the distance is known. The help text must say so.

## Data model (`.kvlab`, version 1)

```json
{
  "format": "kinovolume-lab", "version": 1,
  "id": "uuid", "title": "", "researcher": "", "created": "", "modified": "",
  "sources": [{"id": "", "name": "", "fingerprint": "", "fps": [25, 1],
               "frame_count": 0, "width": 0, "height": 0,
               "title": "", "director": "", "year": null, "archive": "", "notes": ""}],
  "volumes": [{"id": "", "source": "", "mode": "Cuboid", "start": 0, "end": 0,
               "skip": 1, "reversed": false, "crop": [0, 0, 0, 0], "result_folder": ""}],
  "tracks": [{"id": "", "name": "", "kind": "category|text|shots", "categories": []}],
  "categories": [{"id": "", "name": "", "color": "", "key": "", "description": ""}],
  "annotations": [{"id": "", "source": "", "track": "", "category": "",
                   "start": 0, "end": 0, "label": "", "note": "", "tags": []}],
  "measurements": [{"id": "", "source": "", "kind": "motion_slope",
                    "geometry": {}, "value": 0, "unit": "", "uncertainty": 0,
                    "method": "motion_slope/1", "label": "", "note": "", "tags": []}],
  "shots": [{"id": "", "source": "", "start": 0, "end": 0,
             "transition": "cut|fade", "origin": "auto|manual", "confidence": 0}],
  "groups": [{"id": "", "name": "", "code": "A", "color": "", "key": "", "note": "",
              "members": [{"type": "span|shot|annotation|measurement", "source": "",
                           "ref": "", "start": 0, "end": 0}]}],
  "charts": [], "analysis_settings": {}, "view_state": {}
}
```

Local file locations are kept in the app's own settings, not in this file, so a project
can be shared. The result folder is stored relative to the project.

### Tables

- `observations`: one row per annotation or measurement (long form).
- `shots`: one row per shot, with length and mean features.
- `timeseries`: one row per frame or time step, one column per feature or region.
- `matrix`: one row per unit of analysis, one column per measure or category. Default
  unit: the shot. Cell for a category: the share of the unit's time it covers (0 to 1),
  or yes/no. Cell for a feature: the average weighted by time.

```
shot_id, start_s, duration_s, brightness, motion, scale=close, scale=long, theme=river
001,     0.00,    12.40,      0.31,       0.08,   0.00,        1.00,       1.00
002,     12.40,   3.20,       0.55,       0.42,   1.00,        0.00,
```

(The last cell is blank: nobody has coded it yet.)

## Worked example (acceptance test for plan 016)

1. Open a Cuboid result in the Lab. The film's data fills in by itself.
2. Run shot detection; correct three cuts on the timeline.
3. Load the codebook "Shot scale"; label 20 shots with keys 1 to 3.
4. In the top slice, draw a motion slope along a moving figure; read its speed.
5. Draw a region over the sky; see its brightness through time.
6. Put the first and second halves in groups A and B; read the difference.
7. Add a second film with another frame rate. Put one section of each film in a theme
   and see both in its colour, side by side, on a scale of seconds.
8. Make the shot length chart; click its tallest bar; the shot opens.
9. Save, close, reopen: everything is back.
10. Export the research package; open the matrix in a spreadsheet.

## Decisions from the user (2026-12-27)

1. **Several films must be possible.** One film at a time is the main way of working, but
   a project can hold many, and sections from different films that show similar things
   must be easy to highlight together with colour. See "Themes across films".
2. **No existing codebook.** Offer the starter (shot scale, camera movement); every word
   in it can be changed.
3. **One researcher.** No merging or agreement scores in version 1.
4. **CSV is enough.** No Excel files.
