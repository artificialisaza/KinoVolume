# KinoVolume: Space-time Video Visualization Lab

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-444444)
![License](https://img.shields.io/badge/License-GPLv3-blue.svg)
![Status](https://img.shields.io/badge/Status-Research%20Software-2D6A4F)

<img src="resources/icons/Icon-macOS-512x512@2x.png" width="150" align="left" />

KinoVolume is a desktop tool for turning video into images, 3D forms, and printable models. Instead of treating video only as playback, it lets you work with it as a spatial-temporal volume where time becomes depth.

It is designed for media researchers, artists, designers, and students who want approachable ways to slice, unwrap, fold, compare, and spatialize moving images.

> **Abstract**  
> KinoVolume is research software for transforming video into spatial-temporal images, 3D exports, and printable artifacts. It supports slit-scan, orthogonal slice, cuboid, cylinder, rings, and slit-tear workflows, combining direct frame inspection with interactive 2D and 3D preview. The project is intended for artistic practice, media research, and technical experimentation around time-based image analysis and object-oriented video representation.

**Developed by** Andrés Isaza-Giraldo, researcher at i2ADS in Porto  
**Website** https://isaza.xyz

<!-- Suggested hero asset path: docs/images/interface/hero.gif -->
<!-- Suggested main interface screenshot path: docs/images/interface/main-window.png -->

## Download

> [!IMPORTANT]
> **KinoVolume is available for macOS.** Because the app is ad-hoc signed, browsers add a quarantine flag that causes "damaged" or "malicious software" errors.
>
> ### Manual download
>
> Download the file, unzip, and place the KinoVolume.app in you Applications folder.
> 
> | Platform | Download |
> | --- | --- |
> | macOS | [⬇ Download latest release](https://github.com/artificialisaza/KinoVolume/releases/latest) |
>
> If you download via browser, you **must** strip the quarantine flag before opening:
>
> ```bash
> sudo xattr -cr /path/to/KinoVolume.app
> ```
>
> Or if already moved to Applications:
>
> ```bash
> sudo xattr -cr /Applications/KinoVolume.app
> ```

## What it does

KinoVolume treats a video as a block of pixels in space and time:

- `x` and `y` come from the original frame
- time becomes depth
- each mode samples that volume differently

Depending on the workflow, the app can produce:

- Interactive 2D and 3D previews inside the application with screen captures
- 2D images for analysis, presentation, publication, or print
- 3D meshes for Blender and other DCC tools
- Printable PDF unfolds for paper mockups

The current build includes:

- Slice and Orthogonal Slice
- Cuboid Void and Cuboid Fill
- Cylinder
- Rings
- Slit-tear
- Chroma key, edge detection, and AI segmentation inside Cuboid Fill
- [Many films at once](#many-films-at-once): the same volume of every film, and sheets that compare them
- [The Lab](#the-lab), for finding shots, labelling, measuring and comparing films

## At a glance

| You start with | You can make | Good for |
| --- | --- | --- |
| One video file | 2D images, 3D exports, printable PDFs, and in-app previews | media research, artistic experimentation |

## Who this is for

- Media researchers exploring duration, rhythm, repetition, and temporal structure
- Artists translating video into images, objects, meshes, and printables
- Teachers and students working with spatialized moving-image analysis
- Developers and research assistants who need a readable codebase for further experimentation

## Credits and context

- Developed by Andrés Isaza-Giraldo at i2ADS, Porto.
- Parts of the codebase were developed with the aid of coding agents, especially Claude Opus 4.6.

### Interface inspiration

The interface direction and slit-scan workflow were informed by Andrew Ringler's [video-2-slit-scan](https://github.com/andrewringler/video-2-slit-scan).

### Research that shaped this project

KinoVolume draws on a body of work exploring video as a spatial and temporal object:

- **Fels, Sidney, Eric Lee, and Kenji Mase** — *Techniques for Interactive Video Cubism* (2000). One of the foundational papers on treating video as a navigable spatial volume. [https://doi.org/10.1145/354384.354535](https://doi.org/10.1145/354384.354535)
- **Ferguson, Kevin L.** — *Volumetric Cinema* (2015). A video essay exploring what it means to slice and re-spatialize cinematic time. [https://doi.org/10.16995/intransition.11331](https://doi.org/10.16995/intransition.11331)
- **Tang, Anthony, Saul Greenberg, and Sidney Fels** — *Exploring Video Streams Using Slit-Tear Visualizations* (2008). The direct inspiration for the slit-tear mode. [https://doi.org/10.1145/1385569.1385601](https://doi.org/10.1145/1385569.1385601)
- **Kitasenju Design** — *Structure of Slit-scan* (2022). A clear visual explanation of how slit-scan sampling works geometrically. [https://kitasenjudesign.com/slitscan/structure/](https://kitasenjudesign.com/slitscan/structure/)


## Interface

![Mask selector: In The Mood for Love - 2000 - Wong Kar-Wai](docs/images/interface/mask-window.jpg)
*Mask selector with a frame of the film In The Mood for Love (花樣年華) (2000, Wong Kar-Wai)*

![2D Preview: In The Mood for Love - 2000 - Wong Kar-Wai](docs/images/interface/preview-2d.jpg)
*2D Preview of a cuboid (void) with visualization from the film In The Mood for Love (花樣年華) (2000, Wong Kar-Wai)*

![3D Preview: In The Mood for Love - 2000 - Wong Kar-Wai](docs/images/interface/preview-3d.jpg)
*3D Preview of a cuboid (fill) with visualization from the film In The Mood for Love (花樣年華) (2000, Wong Kar-Wai)*

## Installation

### Requirements

- Python 3.11 or newer
- macOS or Windows
- A video format supported by OpenCV in your environment (`.mp4`, `.avi`, `.mov`, `.mkv`, `.webm`)
- Enough free disk space for exports, especially Cuboid Fill
- Internet access the first time you download an AI segmentation model

### Run from source

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python main.py
```

On Windows, activate the environment with:

```bash
.venv\Scripts\activate
```

If you want the test tools as well:

```bash
python -m pip install -e ".[dev]"
```

### macOS: installing a pre-built release

The **recommended** method is the terminal install command shown in the [Download](#download) section above. It avoids all quarantine issues.

If you downloaded a DMG or ZIP via a browser instead:

**DMG** — double-click the `.dmg` file, drag `KinoVolume.app` into `Applications`, then strip quarantine:

```bash
xattr -cr /Applications/KinoVolume.app
```

**ZIP** — extract the `.zip` file, move `KinoVolume.app` to `Applications`, then run the same `xattr -cr` command above.

> **Why is this needed?** KinoVolume is ad-hoc signed (no paid Apple Developer account). When you download via a browser, macOS adds a `com.apple.quarantine` extended attribute that Gatekeeper rejects for ad-hoc signatures, showing "damaged, move to Trash" or "malicious software." The terminal install method (`curl | bash`) avoids this entirely because `curl` does not add quarantine. If you already downloaded via browser, `xattr -cr` removes the quarantine flag so the app can run.

### macOS build

From the project root, these scripts produce distributable macOS artifacts:

```bash
chmod +x packaging/macos/create_dmg.sh packaging/macos/build_release.sh
```

Build unsigned app + DMG + code-safe ZIP:

```bash
./packaging/macos/build_release.sh
```

The script outputs three artifacts in `dist/`:
- `KinoVolume.app` — the application bundle (ad-hoc signed)
- `KinoVolume-vX.X.dmg` — drag-and-drop installer
- `KinoVolume-vX.X.zip` — code-signature-safe ZIP (uses `ditto`, not plain `zip`)

DMG-only packaging (no rebuild):

```bash
./packaging/macos/create_dmg.sh "dist/KinoVolume.app"
```

## Quick start

<div align="center">
  <a href="https://vimeo.com/1204675712">
    <img src="https://i.vimeocdn.com/video/2173072810-95418661f49fbc7b494afd62633a7fa84d7ab8ee8898d5d33ff43029d6d87f0d-d_1280" alt="KinoVolume – Quick Start" width="720" />
  </a>
</div>

**New here?** *Help > First Steps with an Example Film* leads you in ten small steps from a short film of 1897 to a first volume and into the Lab. It shows where to press, and can do each step for you. **[The guide](resources/guide/en/app.md)** explains the rest with pictures; it is under Help, too.

**¿En español?** KinoVolume starts in English. *Español* at the bottom of the first page, or in **Settings**, changes it: the app opens again and brings back what was open. La aplicación empieza en inglés; con *Español*, abajo en la primera página, se abre de nuevo en español. Las guías también están en español: [la aplicación](resources/guide/es/app.md) y [el Laboratorio](resources/guide/es/lab.md).

1. Click **Open Film…** and choose a source clip, or drop it on the window.
2. Use the frame scrubber to choose the frame range you want to process.
3. Adjust the sampling rate to skip frames when you want a lighter, faster run.
4. Choose a visualization mode from the sidebar.
5. Tune the mode-specific parameters while watching the overlay in the frame preview.
6. Choose the output image format, output directory, and, where available, 3D export format.
7. Click **Generate**.
8. Switch between **Mask Selection**, **2D Preview**, and **3D Preview** after generation.
9. Press **Save Result** if you want to keep it. **Results** at the top right lists everything you made in this session; see [Results you keep](#results-you-keep).
10. If needed, use **Open Result Folder…** later to reopen a previously generated output folder.

Useful workflow tip: the frame scrubber includes **Prev Cut** and **Next Cut** helpers for quickly finding likely hard cuts when you want to isolate a shot manually.

If you are new to the app, start with a short frame range and a higher sampling step. It is the easiest way to understand how each mode behaves before running a large export.

## Common controls

| Control | What it does | Why it matters |
| --- | --- | --- |
| Frame range | Sets the first and last processed frame | This is the fastest way to limit export size and processing time |
| Sampling rate | Processes every `N`th frame instead of every frame | The single most important performance control in the app |
| Output directory | Chooses where results are saved | The app can auto-create a timestamped subfolder for each run |
| Image format | `PNG` or `TIFF` | PNG is usually the best default; TIFF is useful for archival or print workflows |
| Preview buttons | Toggle between mask, 2D result, and 3D result | Helps you validate settings before committing to another run |
| Auto-name subfolder | Creates `{video}_{mode}_{timestamp}` | Keeps experimental runs separated and easier to revisit |
| Unsaved results | Ask when you close, ask before the next one, or save every one | Tries don't pile up in your folder |

### Settings

The gear at the top right, *Settings…* on the first page, or ⌘, on a Mac. Everything counts at once.

| Page | What you choose |
| --- | --- |
| General | Language (English, Spanish, or that of the computer); whether the app begins with the first page or with what was open the last time; back to how it all was at the beginning |
| Saving | Folder for results; a folder of your own for pictures and videos (else `Captures`, beside the results); what happens to results you didn't save; PNG or TIFF, glTF or OBJ, paper size; whether metadata says where the film is |
| 3D view | The look a new volume begins with, one look for all, quality, memory for filled volumes, size of the pictures of the camera button (as on screen or 4K), zoom |
| Video | Size, speed and kind of file that *Render video…* begins with |
| Lab | Analyse new films by themselves |
| Storage | AI models that were fetched, analyses the Lab keeps, recent films, log files: how much they are, and buttons that delete them |

The format and the paper in the sidebar are for the next results; Settings say what each start begins with. Films, results, looks and presets are never touched by a reset. If the folder for pictures is on a disk that isn't connected, they go to `Captures` until it's back.

### Undo, presets and sessions

- **Undo** (⌘Z, Edit menu) takes back changes of settings and of the marks, one at a time, up to 200. The menu says what would be undone. In the Lab the same keys belong to the Lab.
- **Presets**, under the mode, are settings with a name. Some are built in; "Save These Settings…" adds your own. Places and borders follow the size of the frame, so a preset made on one film fits another. The marked stretch stays as it is.
- **Use Its Settings**, in the Results list, puts the settings of an earlier result back into the sidebar, also from results of older versions.
- **Save Session** (⌘S) writes a small `.kinovolume` file: the film, all settings, the frame you're at, the results and the Lab project. It's a list, not a copy: the film and the results stay in their folders. If you move everything together, it still opens.
- Without a session file you can still **Go On** at the next start: the first page offers what was open the last time, and your recent films and sessions.
- You can drop a film, a session, a Lab project or a result folder on the window.

### Many films at once

- **Add to Queue**, beside Generate, puts the settings of this moment in line. The volumes are made one after another in the background, and you can go on working: open another film, change settings, look at results. What you change doesn't touch what is in line. **Queue** at the top right shows what runs, what waits and what couldn't be made, with the reason. There you can change the order, pause and stop.
- **Many Films…** makes the same volume of every film in a list. Drop films or a folder on it. Choose the settings (those of the sidebar, or a preset), and which part of each film:
  - the whole film
  - the same time: the marked 1:20 to 1:32 of every film
  - the same part: if the second quarter is marked, the second quarter of every film
  - from the Lab: the films of the project, or every stretch with the same word, one volume for each
- "At most N frames" gives short and long films volumes of about the same length. The list says how many frames come out, and which films can't be used.
- While the queue works, Generate comes next in line and opens when it's done. Everything else waits under **Results**, without changing what you look at.

**Comparison sheets.** *Results > Comparison Sheet…* puts any results on one page: under one another, or in a grid. Where time runs along the pictures, you decide how they are compared:

- **One scale for all**: a second is as long in every film, so a longer stretch is a longer picture. A ruler stands under them.
- **All equally long**: the middle of one film stands under the middle of the other, to compare how they are built.

*Picture: 3D view* puts the volumes themselves on the page. Choose a **Look** and all are seen from the same side with the same background, or take each as you left it. They are drawn equally large, whatever they last; to compare lengths, use a picture with time along its side.

Each result says which part of the film it shows and how many frames were taken, and a line at the bottom says how the page is to be read. Double-click a name to write another one. Save it as PNG, TIFF or PDF.

## Mode guide

If you are unsure where to start, use this table first and then read the detailed sections below.

| Mode | Core idea | Main output | Good starting use |
| --- | --- | --- | --- |
| Cuboid | Build a rectangular video volume (void surface or filled interior) | Face textures, 3D mesh, PDF unfold, frame stack | fast iteration (void), surface-based or dense temporal volumes |
| Cylinder | Sample a circular perimeter through time | Cylinder textures, 3D mesh, PDF unfold | simple printable cylinders |
| Rings | Turn frames into concentric rings | One radial image | chronology, cycles, long-duration summaries |
| Slice | Sample one straight strip through time | One 2D image | motion traces, edits, camera drift, simple analysis |
| Slit-scan | Sample a spatial-temporal cut plane through the video volume | One 2D image and 3D preview | planar sweeps through the video cube |
| Slit-tear | Draw custom lines and sample them through time | One 2D image and 3D preview | irregular paths, bodies, and multi-line sampling |

## Visualization modes

### Cuboid

Cuboid treats a selected rectangle inside the frame as a box moving through time. The result can either capture only the box surface or preserve all interior pixels.

Shared parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Left / Right / Top / Bottom | Insets from the frame edges | Defines the cuboid mask area |
| Fill Mode | `Void (edges only)` or `Fill (all pixels)` | This is the main aesthetic and performance decision |
| Generate 3D preview after export | Toggles immediate in-app 3D preview | Useful to disable for very large runs |

#### Cuboid Void

![Cuboid Void: Glimpse of a Garden - 1957 - Marie Menken](docs/images/outputs/cuvoid_void_1.jpg)
*Cuboid Void spatial projection. "Glimpse of a Garden" (1957) by Marie Menken.*

![Cuboid Unfold: Glimpse of a Garden - 1957 - Marie Menken](docs/images/outputs/cuboid_unfold.jpg)
*Printable PDF unfold generated from the Cuboid Void mesh. "Glimpse of a Garden" (1957) by Marie Menken.*

Cuboid Void is the lighter workflow. It samples only the outer border of the chosen rectangle across time, producing six face textures.

Best for:

- fast iteration
- surface-based reconstructions
- mesh export and printable unfold workflows

Outputs:

- `front.png`, `back.png`, `top.png`, `bottom.png`, `left.png`, `right.png`
- `cuboid.glb` or `cuboid.obj`
- `cuboid_unfold.pdf`
- in-app 2D unfolded preview and 3D cuboid preview

#### Cuboid Fill

![Cuboid Fill Chroma: STREAMSSECTIONSECTIONSSECTIONED - 1971 - Paul Sharits](docs/images/outputs/cuvoid_chroma.jpg)
*Cuboid Fill spatial volume extracted using Chroma Key. "STREAMSSECTIONSECTIONSSECTIONED" (1971) by Paul Sharits.*

![Cuboid Fill Fast AI: Battleship Potemkin (Бронено́сец Потёмкин) - 1925 - Sergey Eisenstein](docs/images/outputs/cuboid_fastAI.jpg)
*Volumetric figure trails isolated via Fast AI segmentation. "Battleship Potemkin" (Бронено́сец Потёмкин, 1925) by Sergey Eisenstein.*

![Cuboid Fill Slow AI: The taste of Tea (茶の味) - 2004 - Katsuhito Ishii](docs/images/outputs/cuboid_slowAI.jpg)
*Dense temporal accumulation obtained through high-precision AI segmentation. "The Taste of Tea" (茶の味, 2004) by Katsuhito Ishii.*

Cuboid Fill preserves the entire masked area for every sampled frame. Instead of saving only the outside faces, it saves a frame stack to disk for volumetric preview. It is very resource intensive, for efficiency make small samples and preview with fewer frames.

Best for:

- dense temporal volumes
- figure trails and interior accumulation
- chroma or extraction-based isolation of subjects

Outputs:

- `frames/frame_000000.png` and subsequent numbered frames
- in-app filled 3D preview

Important current behavior:

- Drag **Frames** and **Spacing** over the 3D view to change how many frames are shown and how far apart they stand. **Keep total length** decides whether more frames make the volume denser or longer.
- **Export this view…** saves the planes as they are shown, as GLB or OBJ.
- Cuboid Fill does **not** currently expose the printable unfold export.
- When transparency is needed, frame slices are saved as PNG so the alpha channel is preserved.

Extraction methods inside Cuboid Fill:

| Method | Relevant parameters | Use when |
| --- | --- | --- |
| None | No extra extraction parameters | You want the full masked image area as-is |
| Chroma Key | Color, Tolerance, Fade | You have a keyed background or controlled color field |
| Edge Detect | Canny Low, Canny High, Close gaps, Min area, Invert mask, Select object | You want a fast, dependency-light way to isolate contours or track subject movement |
| AI Segment | Model, Confidence, Invert mask, Select object, Download Model | You want higher-quality foreground extraction |

Practical guidance:

- Use **Preview Mask** before a full run when working with Edge Detect or AI Segment.
- Use **Select object** when the automatic mask finds too much foreground.
- Start with `u2netp` for AI segmentation unless you truly need the larger `u2net` model.

### Cylinder

![cylinder.jpg - Elegia - 1965 - Zoltán Huszárik](docs/images/outputs/cylinder.jpg)
*Cylinder made from "Elegia" (Zoltán Huszárik, 1965).*

![cylinder_unfold.jpg - Elegia - 1965 - Zoltán Huszárik](docs/images/outputs/cylinder_unfold.jpg)
*Printable cylinder made from "Elegia" (Zoltán Huszárik, 1965).*

Cylinder samples a circular perimeter in each frame and unwraps it into a textured cylindrical surface. The first and last sampled frames become the front and back caps.

Best for:

- simplest 3D figure to print

Main parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Center X / Center Y | Center of the circular sample | Can be entered numerically or dragged in the preview |
| Radius | Size of the sampled circle | Larger radii produce denser textures and larger caps |
| 3D Preview | High, Medium, Low, Full, or No preview | Lower settings make interactive preview faster |

Outputs:

- `surface.png` or `surface.tiff`
- `cap_front.png`, `cap_back.png`
- `cylinder.glb` or `cylinder.obj`
- `cylinder_unfold.pdf`

### Rings

![Rings: Masculin Féminin - 1966 - Jean-Luc Godard](docs/images/outputs/rings_2.jpg)
*Radial chronological projection (Rings mode) compressing the temporal duration of "Masculin Féminin" (1966) by Jean-Luc Godard.*

Rings turns the video into a dendrochronology-like image where each frame becomes a ring. The result can read as a compressed chronology, a growth pattern, or a circular archive.

Best for:

- cyclical or seasonal structures
- long-duration 2D summaries
- visualizing chronology as radial growth

Main parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Center X / Center Y | Center of the ring system | Can be adjusted numerically or dragged |
| Sampling | `Fit to frame size`, `All frames (scaled)`, `Equal-area` | Each mode balances chronology, density, and radial spacing differently |
| Max Resolution | Maximum diameter in pixels | Strongly affects output size and memory use |
| Reverse time | Reverses chronology | Makes the last frame sit at the center instead of the first |

Outputs:

- `rings.png` or `rings.tiff`

Notes:

- `Fit to frame size` is conservative and avoids exceeding the available radius.
- `All frames (scaled)` keeps one ring per frame.
- `Equal-area` gives wider inner rings and thinner outer rings.

### Slice

![Slice Horizontal: Antonio das Mortes (O Dragão da Maldade contra o Santo Guerreiro) - 1969](docs/images/outputs/slice_horizontal.jpg)
*Horizontal Slice representation mapping horizontal camera and subject motion.*

![Slice Vertical: Antonio das Mortes (O Dragão da Maldade contra o Santo Guerreiro) - 1969](docs/images/outputs/slice_vertical.jpg)
*Vertical Slice representation showcasing linear temporal structure through vertical sampling.*

![Slice Z Orthogonal: Antonio das Mortes (O Dragão da Maldade contra o Santo Guerreiro) - 1969](docs/images/outputs/slice_z_orthogonal.jpg)
*Orthogonal Z Slice composite mapping planar crosses. Extracted from Glauber Rocha's "Antonio das Mortes (O Dragão da Maldade contra o Santos Guerreiro)" (1969).*

Slice extracts a narrow strip from each frame and concatenates those strips across time. It is useful for studying movement, edits, camera drift, or the temporal behavior of a specific line through the image.

Best for:

- efficient space-time analysis
- temporal compression into a 2D image (or 3D)
- comparing motion density across long durations
- Orthogonal slice the frames in synch with frames helps a lot to undestand what the visual signatures represent.

Main parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Orientation | Vertical or Horizontal slit | Vertical grows left-to-right over time; Horizontal grows top-to-bottom |
| Slit Width | Width of the sampled strip in pixels | Larger values capture more context per frame and enlarge the output |
| Slit Position | Where the strip sits in the frame | Can be set numerically or dragged directly in the preview |
| Orthogonal | Enables a second perpendicular slit | Creates two intersecting slice images and a 3D cross-plane preview |
| Perpendicular Slit Width | Height of the second slit | Independent of the first slit's width |

Outputs:

- Standard Slice: `slice.png` or `slice.tiff`
- Orthogonal Slice: `slice_vertical.png`, `slice_horizontal.png`
- Orthogonal Slice mesh: `orthogonal.glb` or `orthogonal.obj`
- Views you export from the 3D window: `orthogonal_view_01.glb` or `.obj`, with the frames shown at that moment

#### Whole frames in the orthogonal view

After generating, a strip below the 3D view chooses which whole frames of the film stand inside the volume. Each one stands exactly where the slit pictures show its moment.

| Action | Result |
| --- | --- |
| Click the strip | Adds a frame there |
| Drag a marker | Moves the frame, live |
| Left / Right (with Shift: 10) | Moves the selected frame by one |
| Delete | Removes the selected frame |
| Frame box | Types an exact frame number |
| Distribute, Every N | Spreads frames evenly over the volume |
| Follow | Shows one frame that follows the pointer; double-click keeps it |

At most 120 frames are shown at once. Nothing is saved until you use "Export this view…". The frames are read from the film, so `metadata.json` remembers where the film is; if it has moved, the app looks beside the results and then lets you locate it. Turn off "Include video location in metadata" before generating if you'd rather not store the path, for example when you share the folder.

Notes:

- Standard single-slit Slice is a 2D workflow.
- Orthogonal Slice adds a 3D representation of two crossing planes through the video volume.

### Slit-scan

![Slit-scan Vertical 2: Psychohydrography - 2010 - Peter Bo](docs/images/outputs/slitscan_vertical%202.jpg)
*Slit-scan (Vertical Sweep) visualizing progressive spatial translation into temporal duration.*

![Slit-scan Vertical 3: Psychohydrography - 2010 - Peter Bo](docs/images/outputs/slitscan_vertical%203.jpg)
*Alternate Slit-scan vertical sampling revealing architectural motion. Extracted from Peter Bo Rappmund's "Psychohydrography" (2010).*

Slit-scan samples a spatial-temporal cut plane through the video volume. It supports planar cuts (diagonal sweeping through the cube), all-frames sweeps, and oblique mode with four user-defined control points. In the later two the slit moves progressively through the frame.

Best for:

- planar sweeps through the video cube
- comparing spatial and temporal structure in one image
- good for extracting change in a single-shot
- oblique cuts across (x, y, t) space

Main parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Mask Type | Vertical, Horizontal, or Oblique | Defines the axis and geometry of the scan |
| Sampling | Planar cut (3D), All frames, or Fit to frame size | Planar produces a true 3D-diagonal plane through the cube |
| Scan Direction | Direction of the sweep | L→R, R→L, T→B, B→T |
| Slit Width | Width of the sampled strip in pixels | Used in All frames and Fit to frame size modes |
| Mask Borders | Left/Right/Top/Bottom insets | Defines the active scan region |

Outputs:

- `slitscan_vertical.png` / `slitscan_horizontal.png` / `slitscan_oblique.png`
- `slitscan_planar.glb` or `slitscan_planar.obj` (planar mode only)

### Slit-tear

Slit-tear lets you draw one or more freeform lines on the frame and sample those paths through time. The result is a composite image whose vertical axis is built from the pixels under your drawn lines.

Best for:

- following irregular contours or bodies
- comparing multiple trajectories in one output
- drawing a custom temporal sampling path instead of using a straight slit

Main parameters:

| Parameter | What it changes | Notes |
| --- | --- | --- |
| Drawn Lines | The actual paths being sampled | Draw directly in the frame preview by clicking and dragging |
| Line Width | Width of the sampled band around each line | Wider values capture a thicker region around the path |
| Undo / Clear All | Line editing controls | `Ctrl+Z` also removes the last drawn line |

Outputs:

- `slittear.png` or `slittear.tiff`
- in-app 3D curtain-style preview

Important current behavior:

- The main workflow currently provides a 3D preview for Slit-tear, but it does **not** automatically write a mesh export file.
- Multiple lines are separated by gray separator rows in the 2D image.

## Export formats and previews

### Image formats

| Format | Good default use | Notes |
| --- | --- | --- |
| PNG | Most workflows | Compact, lossless, widely supported |
| TIFF | Print and archival contexts | Larger files, LZW compression in the app |

### 3D export formats

| Format | Strengths | Tradeoffs |
| --- | --- | --- |
| glTF / GLB | Single file, embedded textures, strong Blender interoperability | Usually the best default |
| OBJ (Wavefront) | Very widely supported | Separate material and texture references |

Current mesh-export coverage in the main workflow:

- Cuboid Void: yes
- Orthogonal Slice: yes
- Cylinder: yes
- Slit-scan planar: yes
- Cuboid Fill: output is provided but not compatible with extraction
- Slit-tear: yes
- Rings: -

Mesh and PDF exports run in the background, one after another. The status bar shows how far they are and has a Cancel button; you can keep working meanwhile. Files appear in the folder only when they are complete.

### Printable PDF export

Printable unfold export is available for face-based outputs:

- Cuboid Void -> `cuboid_unfold.pdf`
- Cylinder -> `cylinder_unfold.pdf`

PDF options:

| Parameter | Options | Notes |
| --- | --- | --- |
| Paper size | A4, A3, Letter, Legal, Tabloid | Useful for different print workflows |
| Scale | Fit, Stretch | `Fit` keeps proportions; `Stretch` lets the temporal axis fill more of the page |

### In-app preview modes

| Preview | What you see |
| --- | --- |
| Mask Selection | Current frame, overlay, and frame scrubber |
| 2D Preview | The generated image or unfolded face layout |
| 3D Preview | The generated object or spatial reconstruction |

After a generation, the app automatically switches to the most relevant result preview for that mode.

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

Three toolbar buttons open small panels:

- **Views and navigation**: the views above, zoom speed, zoom direction, and "Two-finger scroll zooms" if you prefer that. These choices are remembered.
- **Spin**: speed and direction (−180 to 180 degrees per second), axis, and Swing for turning back and forth. It shows how long one turn takes, which helps when planning a video. Holding the volume with the mouse pauses the spin.
- **Cut open**: hides part of the volume along time, width, height, or the direction you look in. Slab keeps only a slice. It changes the view only: **exported files stay whole**.

### Looks

A look is how a volume is shown: camera, background, opacity, blend, what stays visible, planes, cut and scan. **The button with the three coloured circles** in the 3D toolbar opens the list.

- **Every result comes back as you left it**, also after opening a session.
- **Ready-made looks**: on white paper, flat from the side, opened in the middle, one frame with the others faint, glass, only what moves, frames far apart. *As at the start* takes everything back.
- **Save This Look…** keeps yours under a name. You choose what belongs to it: with only "Background, opacity…" ticked, using it later leaves the camera where it is.
- **As in Another Result** takes over the look of a volume you opened before.
- **Same Look for Every Volume** shows the next ones like the one before them, which helps when you compare.

A look fits films of any size and length: places and distances are parts of the volume. It changes only the view, never the result or its files.

**The background** has its own button beside the camera: the colour of the window, black, white, any other colour, transparent, a dark or a light gradient, or *Two colours…* from top to bottom, which you see behind the volume while you choose. It belongs to the look, and pictures, videos, comparison sheets and Blender scenes have it too.

### Only what moves stays visible

In a Cuboid Fill, **Show** (bottom right of the 3D view) chooses which parts of the frames you see. The rest is see-through, so people become ribbons and walls disappear. Nothing is generated again; you can try it on any Fill volume you already have.

| Show | What stays |
| --- | --- |
| What moves | Parts that are somewhere else, or look different, a few frames before and after |
| What stands still | The opposite: the room without the people |
| What stands out | Parts that differ from the background, which is what most of the frames around show. Also finds people who stand still for a moment |
| Bright parts, Dark parts, Strong colours | Lights and skies, shadows and silhouettes, or anything far from grey |

- **From** sets how strong it must be, from everything (0 %) to nothing (100 %). It answers at once.
- The **…** button has softness, the distance between the compared frames (more finds slower movement), and "Ignore the camera's movement".
- With a scan, the moving frame shows everything while the others show only their parts. "Whole frame" in the scan panel turns this off.
- The camera move **Dissolve** goes from whole frames down to the parts and back. Each keyframe holds its own "From".
- **Export this view…** writes the same see-through parts into the GLB or OBJ.

This compares pictures; it doesn't know what a person is. Smoke, flicker, scratches and the edge of an unsteady old print count as movement too, and a very plain wall may hide a slow camera. For clean figures, generate with AI Segment.

### Bending time

In a Cuboid Fill, **Time** (below "Show") chooses the line along which the frames stand. "Straight" is the volume as always.

| Time | The line | Bend |
| --- | --- | --- |
| Arc | Turns to one side, like the pages of an open book | up to 360°, a closed wheel |
| Twist | Straight, but the frames turn around it like a corkscrew | up to 4 turns |
| Spiral staircase | Goes round and climbs | up to 6 rounds |
| Snail | Goes round and gets farther from the middle, where the film begins | up to 6 rounds |
| Wave | Swings from side to side, 1 to 12 times | up to 90° |
| Drawn line | Any line that you draw with the mouse | 0 to 100 % |

- The **…** button has "Turn upwards", "The other way round", the number of waves and the sheet to draw on.
- **Bends are never so tight that neighbouring frames cut through each other**; the line gets longer instead. "Spacing" makes it longer still, so there is more air between the frames. A drawn line that crosses itself does have frames that cut through each other.
- The scan follows the line, and "Cut open" along time cuts along it too.
- The camera move **Roll up** bends a straight volume into its shape. Each keyframe holds its own "Bend".
- GLB, OBJ, Blender and 3D printing take the shape with them. A print that climbs or twists gets no floor; the program of the printer can add supports.
- The shape is part of a look, and changes only the view.

### Scanning through a volume

The scan button in the 3D toolbar sends one frame through the volume, a little like an MRI. Play it, or move it by hand: drag the frame, or the round handle beside the volume.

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

An extra, off until you click the button with the small bars in the 3D toolbar. It puts the sound of the film beside the volume, along the same line of time, so the sound of a moment lies beside its frame.

- **Tones** shows everything that sounds, one row for each semitone: low tones near the volume or at the bottom. **Loudness** shows a wave: wide where it is loud, red where the sound is low, blue where it is high.
- **Where** puts it on the ground, upright at a side, above or below. `F` brings it into sight together with the volume.
- **Fade quiet** makes the frames of a Cuboid Fill disappear where the film is quiet.
- While scanning, a line shows the moment of the travelling frame.
- It works for every kind of volume, follows a bent line of time, and is in the captures and videos you make in the app, as a picture. Videos have no sound track. GLB, OBJ, Blender and prints don't have the surface; faded frames are faded in GLB and Blender too.

### Making videos

There are two ways, both in the 3D toolbar. Videos are saved in the `Captures` folder of your output directory.

**Record** saves what you do in the view, at 30 pictures per second, until you press Stop or `Esc`. It's quick and follows your hand. If drawing is too slow, some pictures repeat, and the panel tells you how many. The video always lasts as long as the recording.

**Camera moves** plans a film and renders it picture by picture, so nothing is missed however heavy the volume is:

1. Choose a ready-made move, or place the volume as you like and press "Add keyframe". Place it differently, add the next one, and so on.
2. Drag the diamonds to change the timing. Each keyframe can hold the view, the position of the scan, and for Fill also the spacing, the opacity and how much stays visible.
3. "Render video…" sets size (up to 4K), speed, title, credit, timecode, a time ruler and fades. "Test 5 pictures" shows them before you wait for the whole film.

| Ready-made move | What it shows |
| --- | --- |
| Turntable | One turn that repeats without a seam |
| Scan through, Orbit with scan | The inside, from a still or a turning view |
| Fly through time | A trip into the film, first frame to last |
| Rise | From the picture in front to the pattern of time on top |
| Accordion, Build up, Peel | The frames apart, added one by one, or taken off (Fill only) |
| Dissolve | Whole frames melt down to what moves, or whatever "Show" says (Fill only) |
| Dolly zoom | Flatter perspective at the same size |

The thin frame in the view is what the video will show. Files can be MP4 (H.264, opens in QuickTime), numbered PNGs, or PNGs with a transparent background. If `ffmpeg` is already on your computer, ProRes 4444 with transparency is offered too; the app doesn't include it.

### Going on in Blender

"File > Save for Blender…" (or "Blender scene" as the kind of file in "Render video…") saves the volume on screen together with its move: the camera, the scan, the opacity, the spacing and what "Show" leaves visible, with one key for each picture. [Blender](https://www.blender.org/) is a free 3D program. If it's on your computer, KinoVolume lets it build the `.blend` file, and a double click opens it. If not, you get a folder with the pictures and a note on how to open it later.

- The scene looks like the view, compared picture by picture in Blender 4.4 and 5.3. Where many see-through frames overlap it's a little brighter.
- The pictures shine by themselves. To light them with lamps, set "Lamps" to 1 in the node group "KinoVolume".
- Lines, frame numbers, titles, fades and blends other than Standard aren't part of it. The read-me beside each file tells you what applies.

### Printing it

"File > Save for 3D Printing…" turns a filled volume into one solid body: the space between the frames is filled, so a walk becomes a curved form you can hold. It works with frames that were cut out and with whatever "Show" can find, for example what moves. The preview turns when you drag it and shows what will be saved.

- Choose the longest side in millimetres, how fine and how smooth it is, and whether it stands on a floor with supports for the parts that would float.
- STL opens in every program for 3D printers. 3MF can also hold the colours of the film, for printers and printing services that have them.
- The body has the pose and the length in time that you see in the 3D view. A print shows silhouettes: faces have no depth in time.

## The Lab

The Lab is a third tab beside Mask Selection and the previews. It is for studying films: find the shots, label sections, measure, compare several films and publish the numbers. When you open it, it offers to take in the film and the result you were working on; "Add…" brings in other films.

**[The easy guide to the Lab](resources/guide/en/lab.md)** goes through all of it with pictures: the first ten minutes, what each page is for, and how to do the things people ask for most. The same guide is in the app, under Help, with buttons that open the page it talks about.

**Look.** One stretch of film is shown as a frame, two slices through time and a 3D volume. All share one crosshair: click anywhere and the others follow. The timeline below holds shots, your tracks and your groups. The bar above it chooses what the volume holds: the whole film, one shot, what you marked, or two times that you type. "Marks" ticks what is drawn on the volume, and "Save…" saves all of it, also when you are zoomed in.

**Analyse.** "Analyse" measures brightness, colour and, if you like, movement, and finds the cuts. Always check them: judged by eye, about 97 of 100 found cuts were right and about 95 of 100 real ones were found on a five-minute stretch of *Night of the Living Dead*, and about 93 and 95 of 100 on *Design for Dreaming*, both films the method was adjusted on. In old films that were converted to 24 or 25 pictures per second, repeated pictures no longer make so many false cuts; to benefit in a project you already have, choose "Find cuts again". Very fast montage is much harder: in one of the quickest passages of *Man with a Movie Camera* only 20 of 34 cuts were found. Dissolves, wipes, fades to white and shots under four frames have to be added by hand. Cuts you correct or confirm survive a new analysis.

**Listen**, if you want to. "Loudness and pitch", in the list beside "Analyse", adds a picture of the tones, the loudness (ITU-R BS.1770) and the pitch of the clearest tone to the timeline. Their averages can be used in charts, tables and on volumes like any other measure. Loudness is that of the file, so compare it inside one film; pitch follows one voice. The small loudspeaker below the picture, here and in Mask Selection, lets you hear the film while it plays.

**Let a program look first**, also only if you want to. "Find automatically…", in the same list, marks where somebody speaks and where there is music ([YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet)), faces ([YuNet](https://doi.org/10.1007/s11633-023-1423-y)), the shot scale and people ([NanoDet](https://github.com/RangiLyu/nanodet)), and animals and vehicles ([YOLOX](https://arxiv.org/abs/2107.08430)). It all runs on your computer; the file for sound (16 MB) and the one for animals and vehicles (36 MB) are fetched the first time you ask for them. What it found looks paler until you say "It's right" or change it, and tables and charts count what nobody has checked. It's a start, not a measurement: compared with captions that a computer made, it found about 4 of 10 seconds with speech in *Design for Dreaming*, a musical, and 6 of 10 in *Night of the Living Dead*. In 120 pictures of three old films it found people in 71 of the 75 that had some, the right number of faces in 59 of 75 and the right shot scale in 59 of 72; of the vehicles it marked about 4 of 5 were real, but it found only 12 of 21; in a film about cats it saw one in 87 of 212 shots. Subtitles (`.srt`, `.vtt`) come in as a track: move them until they fit, read them in the picture, and find every place where a word is said.

**Label and measure.** Make tracks with your own words and give each a colour and a key. A word goes on a shot, on several shots or on any stretch between two marks: click it, press its key, or drag it onto the timeline, a volume or a film. Pull its ends to make it longer or shorter. Measure points, lines, angles, regions, time spans and the speed of a movement. A group collects similar sections of several films, highlights them everywhere and shows them side by side at the same time scale.

**Compare.** "Films" puts films under each other and joins sections with the same word by a band of its colour; click a word to see it alone, line the films up on it, and read below how often and how long each film has it. "Sections" shows sections, shots or a whole film as volumes, side by side or one at a time, with their marks. "Pictures" shows each shot or section as one picture (a still, the average of all its frames, or a map of where it moves), sorted by any measure; choose many and give them a word together, or save them as a sheet. "Charts" has thirteen linked charts, among them bars of your own words, film beside film, with your choice of colours, fonts, size and titles. Clicking a bar or a point opens that shot. "What the numbers mean…" in the Project menu gives the formula, the limits and the source of each one.

**Take it with you**, all in the Project menu:

| Command | What you get |
| --- | --- |
| Export charts… | SVG and PDF with real text, or PNG at 300 or 600 dpi |
| Export tables… | CSV, TSV or JSON. A blank cell means "not known", never 0 |
| Export the 3D view… | A picture up to 4 times as large as on screen, with scale bar, names and legend, or a video in which the frame travels or the camera moves |
| Export a research package… | One folder with the project, all tables, charts, codebook and program versions, without films and without paths of your computer |
| Import tables, shot lists or subtitles… | Lab tables that you changed in a spreadsheet, shot lists of other programs, EDL files, and subtitles. You see what will change first |

A project is one `.kvlab` file. Older versions of KinoVolume can't open one that was saved with this version; this version opens all older ones. It stores where films are only in the settings of your computer; if a film was moved, "Find…" links it again. Your notes are part of a package, so read them once more before you publish.

## Output folder structure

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
- Under Export, "Unsaved results" changes this: ask before each new one, or save every one as before. Without "Auto-name subfolder" everything is saved at once.

If the app stops unexpectedly, nothing is lost: the unsaved results are in the list the next time. The app also asks when unsaved results take more than 5 GB or more than what is free on the disk.

Typical examples:

| Mode | Main files |
| --- | --- |
| Slice | `slice.png` |
| Orthogonal Slice | `slice_vertical.png`, `slice_horizontal.png`, `orthogonal.glb` or `orthogonal.obj` |
| Cuboid Void | six face images, `cuboid.glb` or `cuboid.obj`, optional `cuboid_unfold.pdf` |
| Cuboid Fill | `frames/` directory with numbered slices |
| Cylinder | `surface.png`, cap images, `cylinder.glb` or `cylinder.obj`, optional `cylinder_unfold.pdf` |
| Rings | `rings.png` |
| Slit-scan | `slitscan_vertical.png` / `slitscan_horizontal.png` / `slitscan_oblique.png`, optional `slitscan_planar.glb` |
| Slit-tear | `slittear.png` |

## Performance and memory guidance

KinoVolume can process very large amounts of image data. The most important factors are frame count, video resolution, mask size, and whether you are saving surfaces or full frame stacks.

### High-cost situations and how to control them

| Situation | What becomes expensive | Built-in controls | Recommended strategy |
| --- | --- | --- | --- |
| Long frame ranges at sampling rate `1` | More decoding, more pixels, larger outputs | Frame range, Sampling rate, Prev/Next Cut helpers | Start with a short range or a higher sampling step, then refine |
| Cuboid Fill with a large mask | Disk usage can become very large | Fill-mode estimate label, 3D preview checkbox, mask borders | Narrow the mask, shorten the frame range, or use Void if surface data is enough |
| AI segmentation on CPU | Inference can become slow, especially on long clips | `u2netp` fast model, Preview Mask, Select object | Test on a short range first and use Edge Detect if it is sufficient |
| Orthogonal Slice with many display frames | More files and heavier 3D view | Display Frames options | Start with `Central frame` and only add more planes if needed |
| Cylinder with large radius and high preview quality | Denser textures and slower interaction | 3D Preview quality | Use Medium, Low, or No preview while exploring settings |
| Rings with a very high Max Resolution | Large square image files | Max Resolution | Keep it only as high as your print or screen output requires |
| Slit-scan with a high sampling mode | Large output images | Sampling mode, mask borders | Use Fit to frame size for lighter outputs |
| Slit-tear with many long lines or wide line width | Taller output images and heavier previews | Line Width, Undo, Clear All | Keep the line set focused and increase width only when conceptually needed |

### Automatic warnings already in the app

- Large Slice and Cuboid runs can trigger a high-memory warning dialog.
- Cuboid Fill shows an estimated disk-usage label before generation.

### Important practical advice

- If you are exploring, do a short test export first.
- If you only need the outer surface of a cuboid, prefer **Void** over **Fill**.
- Disable or lower previews when your goal is export, not real-time inspection.
- Keep output directories on a drive with plenty of free space.

## Technical notes for advanced users and agents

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

- [Development Manual](Development%20Manual)
- [main.py](main.py)
- [config.py](config.py)
- [models/](models)
- [processing/](processing)
- [export/](export)
- [ui/](ui)
- [tests/](tests)

High-level folder map:

```text
deep_vid_visualizer/
  main.py
  config.py
  models/
  processing/
  export/
  ui/
  resources/
  tests/
```

## Citation

If you use this software in a research project, publication, artwork, or teaching context, please cite the software record in [CITATION.cff](CITATION.cff).

Suggested software citation:

```text
Isaza-Giraldo, A. (2026). KinoVolume (Version 0.1.0) [Computer software]. i2ADS. https://isaza.xyz
```

## License

This repository is released under the GNU General Public License v3.0. See [LICENSE](LICENSE).

GPL is a good fit for this project because it keeps the software open and requires redistributed modified versions to remain under the same license.

Like most GPL software, KinoVolume is distributed without warranty. Third-party dependencies keep their own licenses. So do the three small neural networks that come with the app; see [resources/models/LICENCES.txt](resources/models/LICENCES.txt).

## Current limitations

- The Lab finds the shots of a film, but volumes can't be generated for all of them in one go yet.
- Shot detection finds hard cuts and fades to black. Dissolves, wipes and fades to white have to be marked by hand.
- AI segmentation depends on ONNX Runtime and downloaded model files.
- Signed distribution requires a valid Apple Developer identity and notarization credentials on the build machine.

## Development and verification

The project includes automated tests under [tests/](tests). If you are extending the software rather than using it as an end-user tool, start with the [Development Manual](Development%20Manual) and then inspect the processors and previews for the mode you want to modify.

**Translations.** Each language is one file, [resources/language/es.json](resources/language/es.json), with one text per line; correcting a word is one edit. `python scripts/check_language.py es` says what is missing, and `KINOVOLUME_LANGUAGE=es python main.py` starts the app in that language once. File names, column names and stored values are English in every language, so that projects and tables can be shared.
