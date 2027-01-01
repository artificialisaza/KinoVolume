# KinoVolume in detail

This is for looking things up: every setting, every file, and the limits of what the program does. To
learn how to use it, read the [guide to the app](../resources/guide/en/app.md) and the
[guide to the Lab](../resources/guide/en/lab.md). The [README](../README.md) says what KinoVolume is.

- [The seven kinds](#the-seven-kinds)
- [Files and formats](#files-and-formats)
- [The 3D view](#the-3d-view)
- [The Lab: how far to trust it](#the-lab-how-far-to-trust-it)
- [Many films at once](#many-films-at-once)
- [Settings](#settings)
- [Undo, presets and sessions](#undo-presets-and-sessions)
- [Where results are](#where-results-are)
- [Speed, memory and disk](#speed-memory-and-disk)
- [For people who work on the code](#for-people-who-work-on-the-code)

## The seven kinds

### Cuboid

Cuboid treats a selected rectangle inside the frame as a box moving through time. “Cuboid Void” takes only the surface of the box, “Cuboid Fill” keeps every pixel inside.

What both kinds have:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Left / Right / Top / Bottom | Insets from the frame edges | Defines the cuboid mask area |
| Open in 3D when it is finished | Whether the volume opens by itself | Turn it off for very large volumes |

#### Cuboid Void

Cuboid Void is the lighter workflow. It samples only the outer border of the chosen rectangle across time, producing six face textures.

Best for:

- fast iteration
- surface-based reconstructions
- mesh export and printable unfold workflows

Outputs:

- `front.png`, `back.png`, `top.png`, `bottom.png`, `left.png`, `right.png`
- `cuboid.glb` or `cuboid.obj`
- `cuboid_unfold.pdf`
- The six sides in 2D View, the box in 3D View

#### Cuboid Fill

Cuboid Fill preserves the entire masked area for every sampled frame. Instead of saving only the outside faces, it saves a frame stack to disk for volumetric preview. It is very resource intensive, for efficiency make small samples and preview with fewer frames.

Best for:

- dense temporal volumes
- figure trails and interior accumulation
- chroma or extraction-based isolation of subjects

Outputs:

- `frames/frame_000000.png` and subsequent numbered frames
- `cuboid_fill.glb` or `cuboid_fill.obj`
- The filled volume in 3D View

Good to know:

- “Frames” and “Spacing”, in the part “Time” beside the volume, change how many frames are shown and how far apart they stand. “Keep total length” decides whether more frames make the volume denser or longer.
- “3D File of This View…” saves the frames as they are shown, as GLB or OBJ.
- Cuboid Fill has no paper model.
- When transparency is needed, frame slices are saved as PNG so the alpha channel is preserved.

Ways to cut something out, in “Cut Something Out”:

| Method | What can be set | Use when |
| --- | --- | --- |
| None | Nothing | You want the full masked image area as-is |
| Chroma Key | Color, tolerance, fade | You have a keyed background or controlled color field |
| Edge Detect | Strong outlines, faint outlines (the two limits of the Canny method), close gaps, smallest area, invert mask, select object | You want a fast, dependency-light way to isolate contours or track subject movement |
| AI Segment | Model, confidence, invert mask, select object, download model | You want higher-quality foreground extraction |

Practical guidance:

- Use “Preview Mask” before a full run when working with Edge Detect or AI Segment.
- Use “Select Object” when the automatic mask finds too much foreground.
- Start with `u2netp` for AI segmentation unless you truly need the larger `u2net` model.

### Cylinder

Cylinder samples a circular perimeter in each frame and unwraps it into a textured cylindrical surface. The first and last sampled frames become the front and back caps.

Best for:

- simplest 3D figure to print

What can be set:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Center X / Center Y | Center of the circular sample | Can be entered numerically or dragged on the film |
| Radius | Size of the sampled circle | Larger radii produce denser textures and larger caps |
| 3D quality | High, Medium, Low, Ultra, Full or No preview | Lower is faster to turn |

Outputs:

- `surface.png` or `surface.tiff`
- `cap_front.png`, `cap_back.png`
- `cylinder.glb` or `cylinder.obj`
- `cylinder_unfold.pdf`

### Rings

Rings turns the video into a dendrochronology-like image where each frame becomes a ring. The result can read as a compressed chronology, a growth pattern, or a circular archive.

Best for:

- cyclical or seasonal structures
- long-duration 2D summaries
- visualizing chronology as radial growth

What can be set:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Center X / Center Y | Center of the ring system | Can be adjusted numerically or dragged |
| Sampling | `Fit to frame size`, `All frames (scaled)`, `Equal-area` | Each mode balances chronology, density, and radial spacing differently |
| Largest size | Maximum diameter in pixels | Strongly affects output size and memory use |
| Reverse time | Reverses chronology | Makes the last frame sit at the center instead of the first |

Outputs:

- `rings.png` or `rings.tiff`

Notes:

- `Fit to frame size` is conservative and avoids exceeding the available radius.
- `All frames (scaled)` keeps one ring per frame.
- `Equal-area` gives wider inner rings and thinner outer rings.

### Slice

Slice extracts a narrow strip from each frame and concatenates those strips across time. It is useful for studying movement, edits, camera drift, or the temporal behavior of a specific line through the image.

Best for:

- efficient space-time analysis
- temporal compression into a 2D image (or 3D)
- comparing motion density across long durations
- with “Orthogonal”, whole frames beside the slices help to understand what the patterns are

What can be set:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Orientation | Vertical or horizontal line | Vertical grows left-to-right over time; Horizontal grows top-to-bottom |
| Width | Width of the sampled strip in pixels | Larger values capture more context per frame and enlarge the output |
| Position | Where the strip sits in the frame | Can be set numerically or dragged on the film |
| Orthogonal (two crossing slices) | A second line, across the first | Makes two pictures that cross each other in 3D View |
| Second width and position | The same for the second line | Independent of the first |

Outputs:

- Standard Slice: `slice.png` or `slice.tiff`
- Orthogonal Slice: `slice_vertical.png`, `slice_horizontal.png`
- Orthogonal Slice mesh: `orthogonal.glb` or `orthogonal.obj`
- Files that you make with “3D File of This View…”: `orthogonal_view_01.glb` or `.obj`, with the frames shown at that moment

#### Whole frames in crossing slices

After generating, a strip below the 3D view chooses which whole frames of the film stand inside the volume. Each one stands exactly where the slices show its moment.

| Action | Result |
| --- | --- |
| Click the strip | Adds a frame there |
| Drag a marker | Moves the frame, live |
| Left / Right (with Shift: 10) | Moves the selected frame by one |
| Delete | Removes the selected frame |
| Frame box | Types an exact frame number |
| Distribute, every n-th frame | Spreads frames evenly over the volume |
| Follow | Shows one frame that follows the pointer; double-click keeps it |

At most 120 frames are shown at once. Nothing is saved until you choose “3D File of This View…”. The frames are read from the film, so `metadata.json` remembers where the film is; if it has moved, the app looks beside the results and then lets you locate it. Turn off “Include video location in metadata” in the settings before generating if you'd rather not store the path, for example when you share the folder.

Notes:

- Standard single-slit Slice is a 2D workflow.
- Orthogonal Slice adds a 3D representation of two crossing planes through the video volume.

### Slit-scan

Slit-scan samples a spatial-temporal cut plane through the video volume. It supports planar cuts (diagonal sweeping through the cube), all-frames sweeps, and oblique mode with four user-defined control points. In the latter two the slit moves progressively through the frame.

Best for:

- planar sweeps through the video cube
- comparing spatial and temporal structure in one image
- good for extracting change in a single-shot
- oblique cuts across (x, y, t) space

What can be set:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Orientation | Vertical, Horizontal, or Oblique | Defines the axis and geometry of the scan |
| Sampling | Planar cut (3D), All frames, or Fit to frame size | Planar produces a true 3D-diagonal plane through the cube |
| Direction | Direction of the sweep | L→R, R→L, T→B, B→T |
| Width | Width of the sampled strip in pixels | Used in All frames and Fit to frame size modes |
| Area | Left/Right/Top/Bottom insets | Defines the active scan region |

Outputs:

- `slitscan_vertical.png` / `slitscan_horizontal.png` / `slitscan_oblique.png`
- `slitscan_planar.glb` or `slitscan_planar.obj` (planar mode only)

### Slit-tear

Slit-tear lets you draw one or more freeform lines on the frame and sample those paths through time. The result is a composite image whose vertical axis is built from the pixels under your drawn lines.

Best for:

- following irregular contours or bodies
- comparing multiple trajectories in one output
- drawing a custom temporal sampling path instead of using a straight slit

What can be set:

| Setting | What it changes | Notes |
| --- | --- | --- |
| Lines | The actual paths being sampled | Draw on the film by clicking and dragging |
| Line Width | Width of the sampled band around each line | Wider values capture a thicker region around the path |
| Undo / Clear All | Line editing controls | ⌘Z (Ctrl+Z on Windows) also takes back the last line |

Outputs:

- `slittear.png` or `slittear.tiff`
- `slittear.glb` or `slittear.obj`
- In 3D View, each line as a curtain through time

Good to know:

- Multiple lines are separated by gray separator rows in the 2D image.

## Files and formats

### Image formats

| Format | Good default use | Notes |
| --- | --- | --- |
| PNG | Most workflows | Compact, lossless, widely supported |
| TIFF | Print and archival contexts | Larger files, LZW compression in the app |

### 3D files

| Format | Strengths | Tradeoffs |
| --- | --- | --- |
| glTF / GLB | Single file, embedded textures, strong Blender interoperability | Usually the best default |
| OBJ (Wavefront) | Very widely supported | Separate material and texture references |

Which kinds have a 3D file:

| Kind | 3D file |
| --- | --- |
| Cuboid Void, Cuboid Fill, Cylinder, Orthogonal Slice, Slit-scan (planar cut), Slit-tear | Written beside the pictures when the result is made |
| Cuboid Fill and Orthogonal Slice, as you see them now | “3D File of This View…” in the menu “Export”, with the frames that are shown and what “Show” leaves visible |
| Rings, Slice | None |

Mesh and PDF exports run in the background, one after another. The status bar shows how far they are and has a Cancel button; you can keep working meanwhile. Files appear in the folder only when they are complete.

### Paper models

“Paper Model (PDF)…” in the menu “Export” makes a sheet to cut out and fold:

- Cuboid Void to `cuboid_unfold.pdf`
- Cylinder to `cylinder_unfold.pdf`

What can be set:

| Setting | Options | Notes |
| --- | --- | --- |
| Paper size | A4, A3, Letter, Legal, Tabloid | Useful for different print workflows |
| Scale | Fit, Stretch | `Fit` keeps proportions; `Stretch` lets the temporal axis fill more of the page |

## The 3D view

### Moving around in the 3D view

| Input | What it does |
| --- | --- |
| Two-finger scroll, or left drag | Turn the volume |
| Pinch, mouse wheel, or right drag | Zoom; pinch and wheel go towards the pointer |
| Shift with scroll or drag, or middle drag | Move sideways |
| ⌘ (Ctrl on Windows and Linux) + drag | Tilt |
| ⌘ or Ctrl + two-finger scroll | Zoom |
| Double-click | Centre on that point |
| `1` `2` `3` `4` `5` `6` | Front, back, left, right, top, bottom |
| `0`, `F` | Three-quarter view, fit to the window |
| `P` | Parallel view on or off: sizes don't shrink with distance, useful when measuring by eye |
| `+`, `-` | Zoom in and out |

Three buttons above the volume open small panels:

- **Views**: the views above, zoom speed, zoom direction, and “Two-finger scroll zooms” if you prefer that. These choices are remembered.
- **Spin**: speed and direction (−180 to 180 degrees per second), axis, and Swing for turning back and forth. It shows how long one turn takes, which helps when planning a video. Holding the volume with the mouse pauses the spin.
- **Cut**: hides part of the volume along time, width, height, or the direction you look in. Slab keeps only a slice. It changes the view only: **exported files stay whole**.

### Looks

A look is how a volume is shown: camera, background, opacity, blend, what stays visible, planes, cut and scan. “Choose or Save…”, in the part “Look” beside the volume, opens the list.

- **Every result comes back as you left it**, also after opening a session.
- **Ready-made looks**: on white paper, flat from the side, opened in the middle, one frame with the others faint, glass, only what moves, frames far apart. “As at the start” takes everything back.
- **Save This Look…** keeps yours under a name. You choose what belongs to it: if only the background and the opacity are ticked, using it later leaves the camera where it is.
- **As in Another Result** takes over the look of a volume you opened before.
- **Same Look for Every Volume** shows the next ones like the one before them, which helps when you compare.

A look fits films of any size and length: places and distances are parts of the volume. It changes only the view, never the result or its files.

**The background** has its own list in the same part: the colour of the window, black, white, any other colour, transparent, a dark or a light gradient, or “Two Colours…” from top to bottom, which you see behind the volume while you choose. It belongs to the look, and pictures, videos, comparison sheets and Blender scenes have it too.

### Only what moves stays visible

In a Cuboid Fill, “Show”, in the part “Look” beside the volume, chooses which parts of the frames you see. The rest is see-through, so people become ribbons and walls disappear. Nothing is generated again; you can try it on any Fill volume you already have.

| Show | What stays |
| --- | --- |
| What moves | Parts that are somewhere else, or look different, a few frames before and after |
| What stands still | The opposite: the room without the people |
| What stands out | Parts that differ from the background, which is what most of the frames around show. Also finds people who stand still for a moment |
| Bright parts, Dark parts, Strong colours | Lights and skies, shadows and silhouettes, or anything far from grey |

- **From** sets how strong it must be, from everything (0 %) to nothing (100 %). It answers at once.
- “More…” has softness, the distance between the compared frames (more finds slower movement), and “Ignore the camera's movement”.
- With a scan, the moving frame shows everything while the others show only their parts. “Whole frame” in the panel of the scan turns this off.
- The camera move **Dissolve** goes from whole frames down to the parts and back. Each keyframe holds its own “From”.
- “3D File of This View…” writes the same see-through parts into the GLB or OBJ.

This compares pictures; it doesn't know what a person is. Smoke, flicker, scratches and the edge of an unsteady old print count as movement too, and a very plain wall may hide a slow camera. For clean figures, make the volume with “AI Segment”.

### Bending time

In a Cuboid Fill, “Shape”, in the part “Time” beside the volume, chooses the line along which the frames stand. “Straight” is the volume as always.

| Shape | The line | Bend |
| --- | --- | --- |
| Arc | Turns to one side, like the pages of an open book | up to 360°, a closed wheel |
| Twist | Straight, but the frames turn around it like a corkscrew | up to 4 turns |
| Spiral staircase | Goes round and climbs | up to 6 rounds |
| Snail | Goes round and gets farther from the middle, where the film begins | up to 6 rounds |
| Wave | Swings from side to side, 1 to 12 times | up to 90° |
| Drawn line | Any line that you draw with the mouse | 0 to 100 % |

- “More…” has “Turn upwards”, “The other way round”, the number of waves and the sheet to draw on.
- **Bends are never so tight that neighbouring frames cut through each other**; the line gets longer instead. “Spacing” makes it longer still, so there is more air between the frames. A drawn line that crosses itself does have frames that cut through each other.
- The scan follows the line, and “Cut” along time cuts along it too.
- The camera move **Roll up** bends a straight volume into its shape. Each keyframe holds its own “Bend”.
- GLB, OBJ, Blender and 3D printing take the shape with them. A print that climbs or twists gets no floor; the program of the printer can add supports.
- The shape is part of a look, and changes only the view.

### Scanning through a volume

“Scan”, above the volume, sends one frame through the volume, a little like an MRI. Play it, or move it by hand: drag the frame, or the round handle beside the volume.

| Look | What you see |
| --- | --- |
| Whole | Every frame, with an outline around the moving one |
| Single | Only the moving frame |
| Spotlight | The moving frame, with all others equally faint |
| Falloff | Frames fade with distance |
| Build, Peel | The volume grows, or its outside comes off |
| Trail | The last few frames fade behind the moving one |

- **In front** decides what happens to frames between you and the moving one: faint, hidden, or cut in half.
- **Fan** makes room around the moving frame, **Lift** pulls it out sideways, **Pulse** sends a wave of opacity along.
- `Space` plays, `←` and `→` go one frame, with `Shift` ten, `Home` and `End` go to the ends.
- A Void cuboid, a cylinder and orthogonal planes have no frames inside, so the moving frame is read from the original video. The app asks for it if it has moved.

Scans change the view only. Exported files stay whole.

### The sound beside the volume

An extra, off until you click “Sound” above the volume. It puts the sound of the film beside the volume, along the same line of time, so the sound of a moment lies beside its frame.

- **Tones** shows everything that sounds, one row for each semitone: low tones near the volume or at the bottom. **Loudness** shows a wave: wide where it is loud, red where the sound is low, blue where it is high.
- **Where** puts it on the ground, upright at a side, above or below. `F` brings it into sight together with the volume.
- **Fade quiet** makes the frames of a Cuboid Fill disappear where the film is quiet.
- While scanning, a line shows the moment of the travelling frame.
- It works for every kind of volume, follows a bent line of time, and is in the captures and videos you make in the app, as a picture. Videos have no sound track. GLB, OBJ, Blender and prints don't have the surface; faded frames are faded in GLB and Blender too.

### Making videos

There are two ways, both above the volume. Videos are saved in the `Captures` folder of your output directory.

**Record** saves what you do in the view, at 30 pictures per second, until you press Stop or `Esc`. It's quick and follows your hand. If drawing is too slow, some pictures repeat, and the panel tells you how many. The video always lasts as long as the recording.

**Camera Moves** plans a film and renders it picture by picture, so nothing is missed however heavy the volume is:

1. Choose a ready-made move, or place the volume as you like and press “Add Keyframe”. Place it differently, add the next one, and so on.
2. Drag the diamonds to change the timing. Each keyframe can hold the view, the position of the scan, and for Fill also the spacing, the opacity and how much stays visible.
3. “Render Video…” sets size (up to 4K), speed, title, credit, timecode, a time ruler and fades. “Test 5 Pictures” shows them before you wait for the whole film.

| Ready-made move | What it shows |
| --- | --- |
| Turntable | One turn that repeats without a seam |
| Scan through, Orbit with scan | The inside, from a still or a turning view |
| Fly through time | A trip into the film, first frame to last |
| Rise | From the picture in front to the pattern of time on top |
| Accordion, Build up, Peel | The frames apart, added one by one, or taken off (Fill only) |
| Dissolve | Whole frames melt down to what moves, or whatever “Show” says (Fill only) |
| Dolly zoom | Flatter perspective at the same size |

The thin frame in the view is what the video will show. Files can be MP4 (H.264, opens in QuickTime), numbered PNGs, or PNGs with a transparent background. If `ffmpeg` is already on your computer, ProRes 4444 with transparency is offered too; the app doesn't include it.

### Going on in Blender

“For Blender…” in the menu “Export” (or “Blender scene” as the kind of file in “Render Video…”) saves the volume on screen together with its move: the camera, the scan, the opacity, the spacing and what “Show” leaves visible, with one key for each picture. [Blender](https://www.blender.org/) is a free 3D program. If it's on your computer, KinoVolume lets it build the `.blend` file, and a double click opens it. If not, you get a folder with the pictures and a note on how to open it later.

- The scene looks like the view, compared picture by picture in Blender 4.4 and 5.3. Where many see-through frames overlap it's a little brighter.
- The pictures shine by themselves. To light them with lamps, set *Lamps* to 1 in the node group *KinoVolume*.
- Lines, frame numbers, titles, fades and blends other than Standard aren't part of it. The read-me beside each file tells you what applies.

### Printing it

“For 3D Printing…” in the menu “Export” turns a filled volume into one solid body: the space between the frames is filled, so a walk becomes a curved form you can hold. It works with frames that were cut out and with whatever “Show” can find, for example what moves. The preview turns when you drag it and shows what will be saved.

- Choose the longest side in millimetres, how fine and how smooth it is, and whether it stands on a floor with supports for the parts that would float.
- STL opens in every program for 3D printers. 3MF can also hold the colours of the film, for printers and printing services that have them.
- The body has the pose and the length in time that you see in the 3D view. A print shows silhouettes: faces have no depth in time.

## The Lab: how far to trust it

The [guide to the Lab](../resources/guide/en/lab.md) says how to use it. “What the Numbers Mean”, in the
menu “Help”, gives the formula, the limits and the source of every number.

### Finding the cuts

“Analyse” measures brightness, colour and, if you like, movement, and finds the cuts. Always check them:
judged by eye, about 97 of 100 found cuts were right and about 95 of 100 real ones were found on a five-minute stretch of *Night of the Living Dead*, and about 93 and 95 of 100 on *Design for Dreaming*, both films the method was adjusted on. In old films that were converted to 24 or 25 pictures per second, repeated pictures no longer make so many false cuts; to benefit in a project you already have, choose “Find cuts again”. Very fast montage is much harder: in one of the quickest passages of *Man with a Movie Camera* only 20 of 34 cuts were found. Dissolves, wipes, fades to white and shots under four frames have to be added by hand. Cuts you correct or confirm survive a new analysis.

### Sound

“Loudness and Pitch”, in the menu “Analyse”, adds a picture of the tones, the loudness (ITU-R BS.1770) and the pitch of the clearest tone to the timeline. Their averages can be used in charts, tables and on volumes like any other measure. Loudness is that of the file, so compare it inside one film; pitch follows one voice. The small loudspeaker below the picture, in the Lab and in “Set Up”, lets you hear the film while it plays.

### What a program finds by itself

Only if you want it. “Find Automatically…”, in the same menu, marks where somebody speaks and where there is music ([YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet)), faces ([YuNet](https://doi.org/10.1007/s11633-023-1423-y)), the shot scale and people ([NanoDet](https://github.com/RangiLyu/nanodet)), and animals and vehicles ([YOLOX](https://arxiv.org/abs/2107.08430)). It all runs on your computer; the file for sound (16 MB) and the one for animals and vehicles (36 MB) are fetched the first time you ask for them. What it found looks paler until you say “It's right” or change it, and tables and charts count what nobody has checked. It's a start, not a measurement: compared with captions that a computer made, it found about 4 of 10 seconds with speech in *Design for Dreaming*, a musical, and 6 of 10 in *Night of the Living Dead*. In 120 pictures of three old films it found people in 71 of the 75 that had some, the right number of faces in 59 of 75 and the right shot scale in 59 of 72; of the vehicles it marked about 4 of 5 were real, but it found only 12 of 21; in a film about cats it saw one in 87 of 212 shots. Subtitles (`.srt`, `.vtt`) come in as a track: move them until they fit, read them in the picture, and find every place where a word is said.

### Files of the Lab

All are in the menu “Export” at the top right, but the import, which is in the menu “Project”.

| Command | What you get |
| --- | --- |
| “Charts…” | SVG and PDF with real text, or PNG at 300 or 600 dpi |
| “Tables…” | CSV, TSV or JSON. A blank cell means “not known”, never 0 |
| “Pictures of the Shots…” | One sheet, or a file of each shot |
| “The 3D View as a Picture or Video…” | A picture up to 4 times as large as on screen, with scale bar, names and legend, or a video in which the frame travels or the camera moves |
| “Everything as a Research Package…” | One folder with the project, all tables, charts, codebook and program versions, without films and without paths of your computer |
| “Import Tables, Shot Lists or Subtitles…” | Lab tables that you changed in a spreadsheet, shot lists of other programs, EDL files, and subtitles. You see what will change first |

A project is one `.kvlab` file. Older versions of KinoVolume can't open one that was saved with this version; this version opens all older ones. It stores where films are only in the settings of your computer; if a film was moved, “Find File…” links it again. Your notes are part of a package, so read them once more before you publish.

## Many films at once

- **Add to Queue**, beside Generate, puts the settings of this moment in line. The volumes are made one after another in the background, and you can go on working: open another film, change settings, look at results. What you change doesn't touch what is in line. **Queue** at the top right shows what runs, what waits and what couldn't be made, with the reason. There you can change the order, pause and stop.
- **Many Films…** makes the same volume of every film in a list. Drop films or a folder on it. Choose the settings (those at the left, or a preset), and which part of each film:
  - the whole film
  - the same time: the marked 1:20 to 1:32 of every film
  - the same part: if the second quarter is marked, the second quarter of every film
  - from the Lab: the films of the project, every shot of a film, or every stretch with the same word, one volume for each
- “At most, of each film” gives short and long films volumes of about the same length. The list says how many frames come out, and which films can't be used.
- While the queue works, Generate comes next in line and opens when it's done. Everything else waits under **Results**, without changing what you look at.

**Comparison sheets.** “Comparison Sheet…”, in the menu “Export”, puts any results on one page: under one another, or in a grid. Where time runs along the pictures, you decide how they are compared:

- **One scale for all**: a second is as long in every film, so a longer stretch is a longer picture. A ruler stands under them.
- **All equally long**: the middle of one film stands under the middle of the other, to compare how they are built.

“3D view”, as the picture, puts the volumes themselves on the page. Choose a **Look** and all are seen from the same side with the same background, or take each as you left it. They are drawn equally large, whatever they last; to compare lengths, use a picture with time along its side.

Each result says which part of the film it shows and how many frames were taken, and a line at the bottom says how the page is to be read. Double-click a name to write another one. Save it as PNG, TIFF or PDF.

## Settings

The gear at the top right, “Settings…” on the first page, or ⌘, on a Mac. Everything counts at once.

| Page | What you choose |
| --- | --- |
| General | Language (English, Spanish, or that of the computer); whether the app begins with the first page or with what was open the last time; back to how it all was at the beginning |
| Saving | Folder for results; a folder of your own for pictures and videos (else `Captures`, beside the results); what happens to results you didn't save; whether each gets a folder of its own; PNG or TIFF, glTF or OBJ, paper size; whether metadata says where the film is |
| 3D view | The look a new volume begins with, one look for all, quality, memory for filled volumes, size of the pictures that “Picture” saves (as on screen or 4K), zoom |
| Video | Size, speed and kind of file that “Render Video…” begins with |
| Lab | Analyse new films by themselves |
| Storage | AI models that were fetched, analyses the Lab keeps, recent films, log files: how much they are, and buttons that delete them |

The kinds of file at the left (“Files”) are for the next results; the settings say what each start begins with. Films, results, looks and presets are never touched by a reset. If the folder for pictures is on a disk that isn't connected, they go to `Captures` until it's back.

## Undo, presets and sessions

- **Undo** (⌘Z, Edit menu) takes back changes of settings and of the marks, one at a time, up to 200. The menu says what would be undone. In the Lab the same keys belong to the Lab.
- **Presets**, in “What to Make”, are settings with a name. Some are built in; “Save These Settings…” adds your own. Places and borders follow the size of the frame, so a preset made on one film fits another. The marked stretch stays as it is.
- **Use Its Settings**, in the list of results and in the menu “Result”, puts the settings of an earlier result back at the left, also from results of older versions.
- **Save Session** (⌘S) writes a small `.kinovolume` file: the film, all settings, the frame you're at, the results and the Lab project. It's a list, not a copy: the film and the results stay in their folders. If you move everything together, it still opens.
- Without a session file you can still **Go On** at the next start: the first page offers what was open the last time, and your recent films and sessions.
- You can drop a film, a session, a Lab project or a result folder on the window.

## Where results are

By default, the app saves into a timestamped subfolder inside your selected output directory:

```text
output_directory/
  video_mode_YYYYMMDD_HHMMSS/
    ...generated files...
  Captures/
    video_mode_3d_YYYYMMDD_HHMMSS.png
```

All pictures and videos that you take of a view, in any mode, go to `Captures`.

### Results you keep

You often make ten volumes to find a good one. A new result is **not saved** until you say so:

- **Save Result**, at the top right, keeps the one you're looking at. Exporting a PDF or a view into its folder keeps it too.
- **Results** lists everything from this session, with a small picture, its frames and its size. Click one to go back to it, so several can be open at once. You can also rename a result there, show it in its folder, or move it to the Trash.
- When you close the app, it asks which unsaved results to keep. The others go to the **Trash**, so you can still get them back. Captures always stay.
- “Unsaved results”, in the settings, changes this: ask before each new one, or save every one as before. If results don't get a folder of their own, everything is saved at once.

If the app stops unexpectedly, nothing is lost: the unsaved results are in the list the next time. The app also asks when unsaved results take more than 5 GB or more than what is free on the disk.

Typical examples:

| Mode | Main files |
| --- | --- |
| Slice | `slice.png` |
| Orthogonal Slice | `slice_vertical.png`, `slice_horizontal.png`, `orthogonal.glb` or `orthogonal.obj` |
| Cuboid Void | six face images, `cuboid.glb` or `cuboid.obj`, optional `cuboid_unfold.pdf` |
| Cuboid Fill | `frames/` with numbered frames, `cuboid_fill.glb` or `cuboid_fill.obj` |
| Cylinder | `surface.png`, cap images, `cylinder.glb` or `cylinder.obj`, optional `cylinder_unfold.pdf` |
| Rings | `rings.png` |
| Slit-scan | `slitscan_vertical.png` / `slitscan_horizontal.png` / `slitscan_oblique.png`, optional `slitscan_planar.glb` |
| Slit-tear | `slittear.png`, `slittear.glb` or `slittear.obj` |

## Speed, memory and disk

KinoVolume can process very large amounts of image data. The most important factors are frame count, video resolution, mask size, and whether you are saving surfaces or full frame stacks.

### What costs most

| Situation | What becomes expensive | Where to change it | What to do |
| --- | --- | --- | --- |
| Long frame ranges at “Skip” at 1 | More decoding, more pixels, larger outputs | In and Out, “Skip”, the buttons that go to the cut before or after | Start with a short range or a higher “Skip”, then refine |
| Cuboid Fill with a large mask | Disk usage can become very large | The line above “Generate” that says how large it gets, “Area”, “Open in 3D when it is finished” | Narrow the mask, shorten the frame range, or use Void if surface data is enough |
| AI segmentation on CPU | Inference can become slow, especially on long clips | `u2netp` (the fast model), “Preview Mask”, “Select Object” | Test on a short range first and use Edge Detect if it is sufficient |
| Orthogonal Slice with many whole frames | Heavier 3D view | The strip below the volume | Begin with one frame, and add more only if you need them |
| Cylinder with large radius and high preview quality | Denser textures and slower interaction | “3D quality” | Use Medium, Low, or No preview while exploring settings |
| Rings with a very large size | Large square image files | “Largest size” | Keep it only as high as your print or screen output requires |
| Slit-scan with a sampling of all frames | Large output images | “Sampling”, “Area” | Use Fit to frame size for lighter outputs |
| Slit-tear with many long lines or wide line width | Taller output images and heavier previews | “Line Width”, “Undo”, “Clear All” | Keep the line set focused and increase width only when conceptually needed |

### Warnings in the app

- Large Slice and Cuboid runs can trigger a high-memory warning dialog.
- The line above “Generate” says what will be made and, for Cuboid Fill, about how much room it takes.

### Advice

- If you are trying things out, begin with a short part.
- If you only need the outer surface of a cuboid, prefer **Void** over **Fill**.
- Lower the quality in 3D, or don't open the volume by itself, when you only want the files.
- Keep output directories on a drive with plenty of free space.

## For people who work on the code

This repository is organized as a desktop research application rather than a Python package library.

Key implementation facts:

- The UI is built with PySide6.
- Video decoding is handled through OpenCV in `models/video_source.py`.
- Each major processing mode runs in its own `QThread` subclass under `processing/`.
- Slice uses memory-mapped arrays so long outputs do not require a fully in-memory image build.
- Cuboid Void pre-allocates only the needed face textures.
- Cuboid Fill writes each masked frame to disk immediately instead of building a full volume in RAM.
- Slit-tear also uses a disk-backed intermediate workflow (`_strips_tmp/`) before assembling the final image.
- Rings uses a vectorized polar look-up-table approach rather than per-pixel Python loops.
- OBJ writing is handled manually in `export/mesh_exporter.py`; GLB export uses trimesh.
- Printable unfold export is handled in `export/unfold_exporter.py` through ReportLab.
- 3D preview widgets are lazy-loaded, and preview textures are capped for responsiveness.
- AI segmentation models are cached under `~/.cache/kinovolume/models/` unless bundled with the application.

Useful source locations:

- [CLINE_MEMORY.md](../CLINE_MEMORY.md): how the parts hold together, and what was decided
- [main.py](../main.py)
- [config.py](../config.py)
- [models/](../models)
- [processing/](../processing)
- [export/](../export)
- [lab/](../lab)
- [ui/](../ui)
- [tests/](../tests)

High-level folder map:

```text
KinoVolume/
  main.py        starts the app
  config.py      limits and folders
  models/        films, settings, results, sessions
  processing/    the seven kinds, looks, moves, sound
  export/        3D files, PDF, video, Blender, sheets
  lab/           the Lab without its windows: projects, analysis, charts
  ui/            all windows
  resources/     icons, styles, guides, languages, networks, example film
  scripts/       pictures of the guides and the README, checks
  plans/         how the app came to be, step by step
  tests/
```

### Build the app for macOS

From the project root, these scripts make what can be given to others:

```bash
chmod +x packaging/macos/create_dmg.sh packaging/macos/build_release.sh
```

Build the app, a DMG and a ZIP that keeps the code signature:

```bash
./packaging/macos/build_release.sh --zip
```

The script puts three things in `dist/`:
- `KinoVolume.app` — the application bundle (ad-hoc signed)
- `KinoVolume-vX.X.dmg` — drag-and-drop installer
- `KinoVolume-vX.X.zip` — code-signature-safe ZIP (uses `ditto`, not plain `zip`)

DMG-only packaging (no rebuild):

```bash
./packaging/macos/create_dmg.sh "dist/KinoVolume.app"
```
