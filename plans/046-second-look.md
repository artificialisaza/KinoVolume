# 046 A second look with fresh eyes

The last part of [040](040-a-clearer-interface.md). Somebody who didn't build the new interface went through
it with the old one beside it: every command, both languages, three sizes of window, and ten whole jobs from
opening a film to the finished file.

- **Priority** P1 · **Effort** M · **Risk** LOW · **Depends on** 045 · **Status** DONE

## What was found

- **Nothing got lost.** Of about 1270 names in the old window some 130 had no exact match in the new one. Each
  was looked up by hand. Two things are gone, both on purpose: the four arrows that moved the 2D picture
  (drag it), and the zoom speed inside the 3D View (it is in Settings).
- **271 clicks** on controls in all seven kinds, the 3D column, the tool panels, the 2D bar: no failures.
- **Ten jobs** took 2 to 6 steps each; "Many Films" was followed to its window only, because tests cover the
  rest. The table of old and new places is at the end.

## What was mended

| Flaw | Now |
|---|---|
| The second film in a project waited for its analysis, and only a menu could start it | A line above the picture offers it for every film that lacks it |
| Loading and comparing frames was shown under "Time", also when "Show" had caused it | Below the control that caused it |
| Tab didn't reach everything, and was trapped in the tables of the Lab | Every control, one ring that can be seen, arrows inside a group |
| Undo in the menu Edit did nothing for the Lab | It acts on the project of the Lab |
| Grey controls without a reason | All say what they need, also Delete Chart and Whole Film |
| Slit-tear could be generated without a line | Grey until a line is drawn |
| The steps of the Lab were ticked for a film because another was analysed | Each film counts for itself |
| The player's list of speeds, and ticks in the Lab, were higher or lower than what is beside them | One line |
| Spanish texts cut off at 1100 pixels | A test measures width and height of every text, in both languages |
| The new bar above a view never came to rest: it took its words away to measure itself, and was asked again. One core of the computer was busy in the 2D and 3D View, without anything to see | It works its width out; `tests/test_rest.py` watches every view at three sizes of window |
| The Lab was laid out twice on every visit, first too narrow | Once |
| Two settings of a chart were called "Words"; the tables of the Lab said "Category" and "annotation" where everything else says "Word" and "section" | One name for each thing; exported files keep the names that programs expect |
| "Sidebar" in tips, an ellipsis on buttons that only open a menu, heads in two styles | One way to say and to write each |

Seen in review and left as it is: the section Record stays open after a recording, because it says where the
film went; its × closes it.

**Speed**, measured offscreen on a quiet Mac, this version against the one before plan 040: the window is made in
0.25 s (as before), the Lab opens the first time in 0.47 s (as before), and going to the Lab and back takes 25 ms
instead of 61. It was 90 ms until the Lab was no longer laid out twice, first too narrow.

**At rest**, measured in a real window: pyvistaqt draws the volume five times a second as long as it exists, which
takes a tenth of one core. It went on while nobody saw the volume; now it waits until the 3D View is open again.
With a filled volume loaded, the Lab takes 0.1 % of a core when nobody touches it, instead of 13 %.

## Not checked

- Gestures on a real trackpad, and recording the 3D View on the real screen. Both are covered by tests with
  made-up input only.
- Windows and Linux.

## What could come next

Nothing of this is built. All of it adds functions, and this part was about order. Best first.

**For research**

1. **Analyse all films at once.** With ten films one now does the same thing ten times. *M*
2. **Dissolves and wipes found automatically.** Today only cuts are; films before 1960 are full of dissolves,
   so their shots come out too long. *L*
3. **Follow a point through the film.** Setting it frame by frame is the slowest work in the Lab. *L*
4. **Several charts on one page.** Papers compare two or three, which now means another program. *L*
5. **A session and its Lab project as one file**, to send to a colleague or keep with a thesis. *M*
6. **Captions with film, year and time code** on exported pictures, so that a figure can be cited. *S*
7. **The words of the Lab shown on the volume**, so that a theme is visible as a layer of time. *M*

**For artists**

8. **Two volumes side by side** in the 3D View, turning together. *L*
9. **The sound of the film in rendered videos.** *M*
10. **Render Video remembers its last settings.** A series needs the same size and speed each time. *S*
11. **Keyframes with the keyboard**: choose, move, delete. *M*
12. **A comparison sheet straight from Many Films**, where the films are already chosen. *S*

**For the interface**

13. **A start page with pictures** of the last films and results instead of an empty window. *M*
14. **A right column whose width can be dragged.** *S*
15. **A compact Lab for small windows.** Below 1200 pixels three columns leave little room for the film. *M*
16. **The timeline grows by itself** when a word is dropped into a low one. *S*
17. **The button "Look" says which look is in use.** *S*
18. **One place to save in the Lab.** Save and Export are in the menu Project and at the top right; after some
    weeks of use it will be clear which one can go. *S*

**For everybody else**

19. **A test with three to five people** who have never seen KinoVolume: one artist, one researcher, one student.
    Thirty minutes each will show more than any other review. *M*
20. **A Mac app that opens with a double click** (signed by Apple), then one for Windows. Today one needs Python. *L*
21. **A new Quick Start film.** The one that the README links to shows the older window. *M*

## From the old window to the new one

For people who know KinoVolume as it was at `aa5ece9`. Names and keys that aren't here are where they were.
Single keys (1 to 6, 0, F, P, I, O, J, K, L, the arrows, Space) and ⌘O, ⌘S, ⌘Z, ⌘Y, ⌘Return are the same.

How it was checked: "click" = clicked in an offscreen window, and the effect seen (value, picture, file or
window). "seen" = seen in the open window or menu by a script that went through all states of both versions.

### Everywhere

| Old | New | Checked |
|---|---|---|
| ≡ at the top left (Toggle sidebar) | Same button, ‹Show or hide the settings at the left›; also View › Settings at the Left | click |
| Mask Selection | **Set Up** (⌘1) | click |
| 2D Preview | **2D View** (⌘2) | click |
| 3D Preview | **3D View** (⌘3) | click |
| Lab | **Lab** (⌘4) | click |
| Results: 3 ▾ | Results: 3, top right | click |
| Save Result | Top right; in the Lab the same place says Save Project | click |
| File › Save for Blender…, Save for 3D Printing… | **Export** › For Blender…, For 3D Printing…; also menu Result | seen, 3D printing click |
| Export this view… (3D) | **Export** › 3D File of This View… | seen |
| Export PDF, with paper and scale (left) | **Export** › Paper Model (PDF)…, which asks for both | click |
| Comparison Sheet… (in Results) | Still there; also Export › Comparison Sheet… | seen |
| Reveal in Finder | **Show in Folder** (Results, Export, queue) | seen |
| Progress, "Ready" | The line at the bottom; the queue at the top right when it runs | seen |

### Set Up (left)

| Old | New | Checked |
|---|---|---|
| Video, facts of the film | **Film** | seen |
| Mode (a list) | **What to make**: seven kinds to click; also menu Make | click |
| Cuboid with "Void (edges only)" or "Fill (all pixels)" | Two kinds: **Cuboid Void**, **Cuboid Fill** | click |
| Presets (button) | Presets, beside What to make; also Edit › Presets | seen |
| Mask Borders, L R T B | **Area**: Left, Right, Top, Bottom | click |
| Slit-scan, Scan Direction | **Scan** | click |
| Slice, Slit Position and Width | **Slit** | click |
| Perpendicular slit position and width | Slit, when "Orthogonal (two crossing slices)" is on | click |
| Cylinder, Center X, Y, radius | **Circle**: Centre X, Y | click |
| Rings, Max Resolution | Kind Rings: size of the picture | click |
| Slit-tear, Drawn Lines, Undo, Clear All | **Lines** | seen |
| Extraction (None, Chroma Key, Edge Detect, AI Segment) | **Cut something out**, folded, for Cuboid Fill | click |
| Pick, Select object, Clear point, Preview Mask, Invert mask, model, thresholds | Same section, each with its way of cutting out | seen |
| 3D Fill Options (frames, spacing, keep total length) | **Frames in 3D** before making; **Time** at the right of the 3D View afterwards | click |
| Generate 3D preview after export | **Open in 3D when it is finished** | click |
| Output Directory, Browse…, formats, Auto-name subfolder | **Files**: folder (…), formats, A new folder for every result | seen |
| Unsaved results: (ask when I close, ask before the next one, save every one) | Settings › Results that you didn't save | seen |
| Export (the big button) | **Generate** (⌘Return, as before), Add to Queue beside it | click |
| Open Result Folder… (left) | File › Open Result Folder…; also the arrow beside Open Film | seen |

### 3D View

| Old | New | Checked |
|---|---|---|
| Views, projection and zoom speed | **Views**; zoom speed, direction and two-finger scroll are in Settings › 3D View only | Views click, settings seen |
| Reset view | Views › Three-quarter (0) | click |
| Straighten (icon) | Views › Straighten | click |
| − and + | Zoom Out, Zoom In beside Fit | click |
| How to navigate the 3D view | The **i** and Help › Guide to KinoVolume | seen |
| Camera icon (snapshot) | **Picture** | seen |
| Background, Opacity, Blend, Show, Quality, Wireframe, Looks | **Look**, at the right (button Look and Time) | click |
| Shape, frames, spacing, Invert time | **Time**, at the right (Flip Time) | click |
| Spin, Cut, Scan, Camera moves, Sound, Record (icons) | Same row, with their names | click; Record only seen |
| Settings of these tools, in the corners of the picture | Spin, Cut, Sound: at the right. Scan, Camera Moves: below, where time is | click |
| Number of frames, disk size | **About this volume**, folded | seen |

### 2D View

| Old | New | Checked |
|---|---|---|
| Save | **Export** › Picture of This View | seen |
| R T L B, Flip | Right, Top, Left, Bottom, Flip | click |
| ⟲ ⟳ | Turn Left, Turn Right | click |
| Fit, 1:1, Fill, − and + | Same, with their names | click |
| Four arrows for moving the picture | Gone on purpose (plan 040, point 17): drag the picture | not a fault |

### Lab

| Old | New | Checked |
|---|---|---|
| Save…, Project | **Project** › Save Project, Save Project As…; Save Project at the top right | click |
| Project › Export … (charts, tables, view, package) | **Export**, top right; also Project › Export and menu Lab | seen |
| Tracks, Tables, Details (buttons) | Three buttons at the right of the bar: Films and Words, Tables, Details and Groups | click |
| One film, Films, Sections, Pictures, Charts | Same five, in the middle | click |
| Select, Time span, Point, Line, Angle, Region, Motion slope, Box (eight buttons) | One button that shows the tool in use and opens the others; keys V T P L A R S B as before | Point click, others seen |
| View… | **Look From** | seen |
| Marks | **Show** | seen |
| Mark | **Mark Time** | seen |
| Words: + Word, Colour, Key | + Word, **Change** › Rename, Colour…, Key…, Delete | + Word click |
| Tracks (button in the panel) | **Track** › New Track with Words, for Free Text, Starter, Codebook | seen |
| Find… | **Find File…** (a film marked "(not found)", after choosing it) and Analyse › Find Automatically… | seen |
| Not now (note about analysis) | × at the end of the line of steps | test |
| ? beside the kind of picture, THIS CHART | **About This Picture**, **About This Chart** | seen |
| ↑ | **First to Last** | seen |
| This style… | How it looks › This Style | seen |
| Export… (under the tables) | **Export Tables…** | seen |
