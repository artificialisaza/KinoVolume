# KinoVolume: working memory for agents

> Read this first. Last checked against the code: 2027-01-01, plan 046.
> Trust the code over this file, and correct this file when they differ.
> The roadmap is in `plans/README.md`. "Development Manual" (no longer here) and `EFFICIENCY_PLAN.md`
> are older and partly out of date; plan 010 has the verdict on each efficiency idea.

## What it is

A desktop app that treats video as a block of space and time and turns it into 2D
images, 3D volumes, meshes and printable PDFs. Python 3.11+, PySide6 (interface),
OpenCV (video), NumPy and Pillow (images), PyVista/VTK (3D), trimesh (meshes), ONNX
Runtime (AI cut-outs), ReportLab (PDF). One process; each generation runs in a QThread.

## How a result is made

1. `ui/sidebar/video_panel.py` opens a `VideoSource`; `FrameScrubber` sets In, Out, Skip
   in `ProjectState`.
2. Generate: `MainWindow._on_generate` starts the mode's processor
   (`processing/*_processor.py`), which opens its own decoder with `VideoSource.clone()`.
3. The processor writes images to an output folder and emits `finished(result: dict)`.
4. `MainWindow._on_generation_finished` saves metadata, shows a preview and adds **one**
   mesh export to `self.exports`, using sidebar values. Exports run one at a time in the
   background, write to a hidden folder and move their files when complete.
5. `_on_preview_toggle` redraws `_last_result` for Mask (0), 2D (1) or 3D (2).
   Every result is tagged with the mode that made it (`models/result.py`).
   `_present_result(result, view)` is the only place that picks a preview, and
   `export/export_result.py` the only one that picks a 3D exporter. Never use
   `state.current_mode` for an existing result.
6. "Open Result Folder…" rebuilds a result from `metadata.json` (`load_result`), or guesses from
   file names.
7. Every result is on `MainWindow.shelf` (`models/result_shelf.py`). A folder that the app
   made has the file `.not-saved` until the user keeps it. **Only `unsaved.throw_away` may
   remove a result, only with that mark, and only to the Trash.** Before files go or move,
   call `_leave_result` (no view reads them) and `exports.drop(folder)`.

## Files

| File | Role |
|---|---|
| `main.py`, `config.py` | start-up and OpenGL settings; constants |
| `models/project_state.py` | all settings for all modes in one object |
| `models/video_source.py` | video access; `get_frame` seeks, `get_frame_range` reads in sequence |
| `processing/` | one processor per mode, plus chroma, object and cut detection |
| `models/result_shelf.py`, `ui/results_list.py` | the results of the session; their list and the question what to keep |
| `models/recipe.py` | all settings as one dictionary: checked, fitted to another film, compared |
| `models/settings_history.py`, `models/presets.py`, `ui/settings_desk.py` | undo; presets; the only place that puts a recipe into the window |
| `models/session_file.py`, `ui/session_desk.py`, `utils/recent.py`, `ui/start_page.py` | sessions, the File menu, recent files, the first page |
| `ui/tour.py`, `resources/example/`, `scripts/example_film.py` | the first steps: a strip, a frame around the place, ten `Step`s; its film |
| `ui/commands.py` | what one can do in each view and in the Lab, by name; the bars and the menus are made from it |
| `ui/top_bar.py`, `ui/widgets/popup_button.py` | the four places, and at the right what comes out: queue, results, save, export, settings |
| `ui/menus.py`, `ui/command_menu.py` | the menu bar, the index of everything; a menu that asks the views each time it opens |
| `ui/export_desk.py`, `ui/paper_dialog.py` | the Export menu and why something can't be exported; the paper box, its size and folder |
| `ui/icons.py`, `scripts/theme_icons.py` | the line icons, as SVG in code; the few that the style sheet needs as files |
| `ui/widgets/view_bar.py`, `section.py`, `info_button.py` | the bar above a view; a part of a panel that folds; the small "i" |
| `ui/explanations.py` | what is behind each "i": a few sentences and the part of the guide |
| `ui/garbage.py` | Python's garbage is collected in the thread of the interface only |
| `models/job.py`, `processing/generation.py` | one volume to be made, with all it needs; a processor for it, and its result |
| `processing/generation_queue.py` | makes jobs one after another; never asks, says why one failed |
| `processing/estimates.py` | memory and disk a result needs |
| `ui/queue_desk.py`, `ui/queue_list.py`, `ui/batch_dialog.py` | the queue in the window; its list; the same settings for many films |
| `models/sheet_pictures.py`, `export/comparison_sheet.py`, `ui/sheet_dialog.py` | which pictures a result has and how time runs in them; results on one page |
| `ui/sheet_views.py` | borrows the 3D view to take pictures of volumes for a sheet, and gives it back |
| `export/small_pictures.py`, `ui/small_reader.py` | small copies of pictures, read on a thread |
| `utils/unsaved.py`, `utils/captures.py` | marks, sizes and the Trash; folder and names of captures |
| `export/fill_scene.py` | which Fill frames are shown, where; used by the preview **and** the export |
| `export/fill_mesh.py` | writes the Fill volume as GLB or OBJ |
| `export/export_result.py` | result -> files, whole or not at all; no Qt |
| `export/glb_file.py` | writes a GLB with one picture in memory at a time |
| `export/loaded_pictures.py` | a result's pictures, shared read-only by preview and exports |
| `processing/export_job.py`, `ui/widgets/export_status.py` | the export queue; its text and cancel button |
| `processing/picture_writer.py` | saves PNGs on several threads, in a limited queue |
| `scripts/benchmark.py` | time, memory and output hash of every mode; compare before and after |
| `export/mesh_exporter.py` | OBJ and GLB for the other 3D modes |
| `export/unfold_exporter.py` | printable PDF for cuboid and cylinder |
| `ui/main_window.py` | connects everything; most branching by mode |
| `ui/preview/preview_3d.py` | the 3D view; one `display_*` method per kind of scene |
| `ui/preview/fill_volume.py` | the Fill planes: one kept actor per frame, background reading, memory budget |
| `processing/visible_parts.py` | how much each part of a frame moves, stands out, shines; the choice "Show" |
| `ui/preview/visible_shader.py`, `ui/widgets/visible_controls.py` | that strength as opacity on the graphics card; its controls |
| `ui/preview/camera_math.py` | camera poses and moves; plain numbers, no Qt or VTK |
| `ui/preview/camera_controller.py` | the only thing that moves the 3D camera: smoothing, views, spin |
| `ui/preview/navigation.py` | mouse, wheel and trackpad over the 3D view; nothing reaches VTK |
| `ui/preview/clipping.py` | cutting the 3D view open with planes on the mappers |
| `ui/preview/scan_model.py` | what a scan shows at a position, and where it is at a time; no Qt or VTK |
| `ui/preview/volume_scan.py` | joins a scan's player, marks, film, dragging and keys; the 3D view asks it |
| `ui/preview/scan_player.py`, `scan_film.py`, `scan_marks.py`, `scan_drag.py`, `scan_panel.py` | its clock; film frames; outline, number and handle; dragging; controls |
| `ui/preview/motion_timeline.py`, `move_presets.py` | keyframes and what they give at a moment; ready-made moves; no Qt or VTK |
| `ui/preview/look.py`, `ui/look_desk.py`, `utils/named_store.py` | how a volume is looked at, as a dictionary; looks per result, saved or the same for all; things kept under a name in a file |
| `ui/preview/scene_director.py` | puts a moment of a film into the 3D view, and everything back afterwards |
| `ui/preview/video_recorder.py` | writes MP4, PNGs or ProRes on a thread; whole or not at all |
| `ui/preview/render_video.py`, `render_dialog.py` | renders a film picture by picture; its settings |
| `export/backdrop.py`, `ui/preview/two_colors.py` | the background as one word (`#top-#bottom`, one colour, "clear", None): read, drawn, asked for |
| `ui/preview/blender_job.py`, `export/blender_scene.py`, `resources/blender/open_in_blender.py` | asks the view for every moment of a film; writes pictures and `scene.json` and starts Blender; builds the scene inside Blender |
| `export/print_solid.py`, `print_file.py`, `print_picture.py` | a Fill as one closed body; STL and 3MF; a picture of it without a graphics card |
| `ui/print_dialog.py`, `ui/print_preview.py` | "For 3D Printing…" in Export; the body that turns, made on a thread |
| `ui/preview/record_panel.py` | records the view live |
| `ui/preview/captions.py` | title, credit, timecode, time ruler and fades, drawn on a picture |
| `ui/preview/moves_panel.py`, `safe_frame.py`, `ui/widgets/move_timeline.py` | the strip for camera moves, and the frame of the video |
| `lab/model.py`, `lab/history.py` | the research data: frozen items; every change with undo |
| `lab/store.py` | `.kvlab` files: whole or not at all, backups, autosave, migrations |
| `lab/units.py`, `lab/measure.py` | frames to time with exact fractions; the measurements |
| `lab/tables.py`, `lab/films.py` | tables, matrix and CSV; recognising a film and finding its file |
| `lab/features.py`, `processing/analysis_job.py` | numbers for every frame, kept on disk; the pass over the film |
| `lab/subtitles.py`, `ui/lab/subtitle_dialog.py` | reads `.srt` and `.vtt`; the window that moves them until they fit |
| `processing/speech_finder.py`, `lab/speech_music.py`, `ui/lab/find_dialog.py` | scores of the sound; sections made of them; the window that asks (`FINDERS`) |
| `processing/picture_finder.py`, `lab/on_screen.py` | faces, people, animals and vehicles in two pictures of each second; sections and shot scale made of them |
| `processing/models.py` | AI models: where from, checksum, download that can be cancelled; small ones are in `resources/models` |
| `ui/widgets/film_sound.py` | the film's sound while it plays, for both playbacks; off until asked |
| `utils/fonts.py` | matplotlib's list of fonts: kept between starts, made on a thread |
| `lab/shots.py`, `lab/shot_lists.py`, `lab/stats.py` | finding and correcting cuts; importing lists; ASL and the like |
| `ui/locate_video.py` | asks for a missing film |
| `utils/language.py`, `resources/language/es.json`, `scripts/check_language.py` | the words of the interface in other languages; what lacks |
| `utils/preferences.py` | what is chosen once for the whole app: names, usual values, what makes sense |
| `ui/preferences_window.py`, `ui/preferences_desk.py` | the window with those settings; carries them out in the main window, language, restart |
| `utils/restart.py` | opens the app again when it has ended (`main.py`), for the language |
| `ui/widgets/choice.py`, `ui/widgets/short_label.py` | a list that shows translations and speaks English; a line that ends in … |
| `ui/preview/known_cuts.py` | cuts of an analysed film for the timeline and the 3D strip |
| `ui/widgets/view_panels.py` | the Views, Spin and Cut open panels |
| `ui/preview/frame_strip.py` | the strip that chooses whole frames for the orthogonal view |
| `ui/preview/frame_planes.py` | those frames as planes; outline and number until the picture is there |
| `ui/preview/orthogonal_frames.py` | joins strip, decoder, cache and view; the only place that knows all of them |
| `models/time_map.py` | layer <-> source frame, both directions of time |
| `models/frame_cache.py` | decoded frames in memory, limited in bytes |
| `export/orthogonal_view.py` | writes the orthogonal view; no Qt |
| `utils/find_video.py` | describes a film in metadata and finds it again |
| `ui/widgets/fill_sliders.py` | Frames, Spacing and "Keep total length"; sidebar and 3D view |
| `ui/preview/texture_tiles.py` | splits very large pictures into tiles the graphics card accepts |
| `ui/preview/frame_viewer.py` | the film in Set Up: overlays and dragging |
| `ui/preview/frame_scrubber.py`, `ui/widgets/range_slider.py`, `ui/widgets/transport_bar.py` | timeline: playhead, In/Out marks, buttons, boxes |
| `ui/preview/playback.py` | play, step, mark, shortcuts, cut search |
| `models/frame_service.py` | background decoder; newest request wins, late pictures are skipped |
| `ui/preview/slice_preview.py` | the 2D result view |
| `ui/widgets/number_field.py` | every field with decimals: a point in all languages, a comma is understood |
| `ui/fill_export_dialog.py` | choices for "Export this view…" |
| `utils/export_metadata.py` | `metadata.json`, with `SCHEMA_VERSION` |

## Modes

| Mode | 3D | Mesh | PDF | Key in the result |
|---|---|---|---|---|
| Slice | no | no | no | `image_path` |
| Slice, orthogonal | yes | yes | no | `orthogonal` |
| Cuboid Void | yes | yes | yes | `face_paths` with `front` |
| Cuboid Fill | yes | yes | no | `fill_mode`, `frames_dir` |
| Cylinder | yes | yes | yes | `face_paths` with `surface` |
| Rings | no | no | no | `image_path` |
| Slit-scan, planar cut | yes | yes | no | `sampling_mode` |
| Slit-scan, other | no | no | no | `image_path` |
| Slit-tear | yes | yes | no | `rasterized_lines` |

## The window

Left is what will be made, above a picture is how one looks at it, at its right how it looks, below
it time, and at the top right what comes out of it. Plan 040 says why. The rules:

- The four places are "frame" (Set Up), "2d", "3d" and "lab" (`PLACES`). The code still says
  `_btn_mask`, `_btn_2d`, `_btn_3d`, `_btn_lab`.
- The sidebar shows **kinds** (`KINDS` in `ui/sidebar/mode_selector.py`). Cuboid Void and Cuboid Fill
  are two kinds and one mode: results, metadata, presets and sessions keep mode "Cuboid"
  with `cuboid_fill_mode`.
- What can't be used stays in its place, is grey and says why in its tooltip. Nothing disappears
  because something else was chosen, except settings that belong to another kind.
- A command has one name and one entry in `ui/commands.py`. Views answer `can(name)`,
  `why_not(name)`, `is_on(name)` and carry out `do(name)`; bars and menus only ask.
- What is rarely needed is in a `Section` that folds, with a line that says what it is set to.
- An "i" (`InfoButton`) needs an entry in `ui/explanations.py` and a part of a guide.
- `CommandMenu` lets go of the greyness when a menu closes: otherwise a key of the menu would stay
  dead after things changed. The button behind it refuses what can't be done.

## Coordinates (easy to get wrong)

- 3D view: x = picture width, y = height (up), z = time. The camera starts at **-Z**
  looking to +Z, so **+X is on the viewer's left**.
- `display_cuboid` corrects for this by mirroring faces. `display_cuboid_fill` does not:
  it shows the first frame nearest with the picture mirrored, and "Invert time" mirrors
  the picture back (the order never changes). **The user wants this. Don't "fix" it.**
- Side faces are saved as (height, frames); top and bottom as (frames, width).
- A layer is a sample, not a source frame: `source = start + index * skip`, counted from
  the other end if time is reversed. Only `models/time_map.py` may do this sum. A frame
  stands in the **middle** of its layer (`index + 0.5`).
- Fill depth is `0.4 * longest side * spacing`, regardless of the number of frames,
  while "Keep total length" is on. Off, spacing scales the gap between frames instead.
- In Void, Orthogonal, planar and inverted Fill, **picture column c stands at
  x = W - c**. In Fill that isn't inverted it stands at x = c.
- glTF viewers usually look from +Z. The Fill export is therefore turned 180 degrees
  about Y, so the first frame is nearest there too. The other modes aren't turned.
- The planar export sets depth to 40% of the longest side; its preview uses the real
  number of frames. Deliberate, but the two have different proportions.
- Fill shows a chosen number of evenly spaced frames, always with the first and last
  (0 = about every 10th). "Export this view" uses the sliders over the 3D view; the
  automatic export uses the sidebar, which follows those sliders.
- `tests/test_export_matches_preview.py` and `tests/test_fill_export.py` compare rendered
  files with the preview. Run them after touching coordinates on either side.

## Camera

- Every camera change goes through `Preview3D.camera` (`CameraController`), or recorded
  paths won't repeat. Never call `camera.zoom` or set VTK's camera elsewhere.
- Movement comes from elapsed time, never from a count of ticks. The timer stops at rest.
- Clipping is applied to every actor in `_apply_opacity`, and to Fill planes that load
  late. A new actor that skips this stays whole.
- `begin_scene` clears spin, clip, wireframe and inverted time; `_redraw` keeps the pose.

## Scan

- `scan_opacities` is the only place for new looks. Everything follows from a position,
  and the position from a time (`ScanPlayer.set_time`), so a moment always looks the same.
- "Faint" is what a whole group of planes covers together, not each plane.
- A scan sorts the planes and uses SSAA in 16-bit colours: peeling has too few layers, and
  8 bits lose planes under about 1%. Without a scan, nothing about rendering changes.
- Void, cylinder and orthogonal results have no frames inside. Theirs comes from the film,
  cut to `result["crop"]`; `FilmPart` says how. The label names the picture on screen.
- Scans end with `begin_scene` and never reach an export.

## Visible parts ("Show" over a Fill volume)

- Two steps: a *strength* for each part of a frame, 0 to 255, and `Show.opacity(strength)`.
  The view does the second one in a shader, the export in Python. **Change both or none**;
  `test_the_file_shows_what_the_view_shows` compares them.
- The strength is the fourth channel of the pictures, so sliders and inverting cost nothing.
  Only another measure (`Show.measured()`) reads the pictures again. Cut-outs already use
  that channel: theirs are baked with `cut_out` and made anew when the slider rests.
- Movement is the smallest difference to the frames before **and** after, plus optical flow
  where something differs nearby. Difference alone leaves plain clothes hollow; flow alone
  invents movement in empty skies.
- With "Show" on, planes are sorted and drawn with SSAA like in a scan. With "Everything",
  planes have no shader property at all and nothing about rendering changes.
- `VideoJob.run()` doesn't let Qt work: finish loading first in tests.

## Shape of time

- `export/time_shape.py` is the only place that knows where a frame stands: `placed(shape, …)`
  gives centres and turns. View, GLB/OBJ, Blender and print all ask `FillLayout`; its `box` and
  `length` are those of the bent volume. A straight one goes the old way and must stay identical.
- Every kind is made of how much the line has turned at each part of it, so an amount of 0 is a
  straight line and moves can go there step by step (`bend`, 0 to 1, times the amount).
- `_TIGHTEST` keeps bends wider than half a picture. A tighter wish makes the line longer.
- Positions along time are still `z` of the straight volume: scan, "Cut open" and keyframes don't
  know about the shape. Only `placed(z)` turns them into places.
- The planes of a cut have a turn *and* a distance; for Blender both are channels of the scene.

## Sound

- `lab/sound.py` calculates, `processing/sound_reader.py` reads the file, `SoundCache` keeps it. The
  main 3D view and the Lab share all three. A changed formula raises `SoundSettings.version`.
- `FEATURES` is what is seen, `HEARD` what is heard, `MEASURES` both. Code that needs a value for each
  frame asks `session.values_of(name)`; nobody may assume that a film was listened to.
- Sound is an extra: nothing listens, and nothing about sound is shown, before somebody asks.
- In the 3D view, `VolumeSound` joins loader, surface (`SoundWall`) and `sound_picture.Moments`, which
  knows the frame of the film at every place along time. `clock_of(result)` says which frames a
  result holds. The volume isn't touched; only "Fade quiet" multiplies `_plane_opacities`.
- VTK draws see-through things in the order of the renderer's list: `SoundWall.arrange` puts the
  surface before or after the planes whenever the camera moves.
- The clip plane cuts the surface only along "Time" (`Clipping.apply(along_time=…)`).
- While playing, pictures keep the time and `FilmSound` corrects the sound (over 0.12 s apart, at
  most every 0.6 s). The first start of a loudspeaker takes about 0.8 s. Never make a real player in
  a test: it can be heard.

## Found by a program

- What a program finds are ordinary sections with `origin="auto"` and a `confidence`. Any change of
  start, end, word or label by a person, or `coding.confirm`, makes them "manual". `coding.put_found`
  replaces only what is still "auto" on that track, and nothing lies over what is checked.
- They look paler everywhere, and every table and chart that counts them says how many aren't
  confirmed (`coding.to_check`). A new place that counts sections has to say it too.
- Another thing to look for is another `Finder` in `ui/lab/find_dialog.py`, with a page
  `<name>_found` in `methods.py`. Scores are cached, so another sensitivity costs nothing.
- Say measured numbers and their limits in the page and the guide, never "AI" alone.
- A model is fetched only after somebody asked, is pinned by its SHA-256, and is thrown away if it
  isn't that. A new one needs its licence and page in `processing/models.py`.
- In the packaged app matplotlib used a new folder at every start and read all fonts again, 14 s
  long, at the first chart. `fonts.keep_the_list` runs in `main.py` before matplotlib is imported.

## Looks

- `look.take(view)` and `look.put(view, look)` are the only way in and out. A new control of the
  3D view that isn't a setting of the sidebar needs a line in `_READERS`, in `take` and in `put`.
- Everything in a look is relative to the volume. The camera holds the `dims` it was made for;
  `camera_math.fitted` moves it to other ones, for looks and for moves.
- A new volume is seen from `camera_math.home(dims, aspect)`, never nearer than what shows all of it. As
  long as nobody turns it, a window of another size places it again (`Preview3D.eventFilter`).
- `begin_scene` tells `LookDesk.left` how the old scene looked and asks `wanted` for the new one;
  `_finish_scene` applies it. While `LookDesk.paused`, neither happens: `SheetViews` uses the view.
  Empty the view *before* ending the pause, or the last picture's look is kept for that result.
- Looks change planes, which are settings of the sidebar: `SheetViews` blocks the view's signals.
- Side views of a filled volume without perspective turn a few degrees (`camera_math._EDGE_ON`);
  exactly edge-on there is nothing to see.

## Videos

- A film is anything with `length` and a moment `at(t)`. `director.begin(film)` borrows the
  view, `follow` shows a moment, `release` puts back what it found. Nothing else may.
- Everything follows from the time, never from the picture before, so the test, the view
  and the video agree.
- While a video renders, VTK's own drawing is off; only `VideoJob` draws.
- A new volume ends a recording (saved) and a render (cancelled, no file left).
- H.264 comes from the encoder in PySide6: OpenCV ignores quality and shifts colours, and
  is only the fallback. It works in the packaged app (checked with PyInstaller 6.21).
- Read the window with `read_window`. Three channels take the graphics card about four
  times as long as four.

### Blender scenes

- `BlenderJob` has the signals and attributes of `VideoJob`; `by_hand` says why Blender still has
  to build the scene. `scene.json` and the script share a `version`.
- View (x, y, z) becomes (-(x - W/2), z - D/2, y - H/2) / longest side: a turn, not a mirror.
- Spacing is the scale of the empty "Volume" along time; planes keep their part of the depth.
- EEVEE sorts see-through objects by their origin. `_mix` picks "sorted" only where that is the
  true order at every moment, otherwise "scattered" (dithered).
- The opacity sum of "Show" is now in three places: the shader, `processing/visible_parts.py` and
  the node group. Change all or none.
- A new kind of surface in the view has to appear in `Preview3D.surfaces()`.
- To compare, render the same moment in both with "Standard" view transform (the script sets it).

### Printing

- Inside `print_solid` lengths are cells and the field is `[time][height up][width]`, positive
  inside. Whatever changes the field must keep the outermost cells negative, or the body has holes.
- View (x, y, z) becomes (x, -z, y) on the plate: a turn, not a mirror. `side_of` gives the
  preview the camera of the view.
- An exception raised in `progress` stops `make`; the preview uses that to drop outdated wishes.

## The Lab

- `lab/` knows nothing of Qt, VTK or `ui`. Widgets show and collect; every number comes
  from here. `plans/LAB_DESIGN.md` has the words and the unit rules.
- Change a project only through `History`; never put something into its dictionaries.
- Spans are half-open. The app's In and Out marks include the last frame: add 1.
- Changing the format needs a new `VERSION`, a function in `MIGRATIONS` and a new golden
  file. Changing a formula raises the number in its method name.
- `lab.units.timecode` counts like editing software. The timeline's own `timecode` follows
  the clock, so at 23.976 and 29.97 fps the two differ by 3.6 s per hour.
- Uneven frame rates show only when reading frames in a row, never after a jump.
- Cuts are found in the cached features, never in the film. `METHOD` in `shots.py` and
  `VERSION` in `features.py` go up when a formula or a default changes.
- A cut belongs to the shot that begins with it. What the researcher made, moved or
  confirmed (`origin="manual"`), and shots with a note, tag or theme, survive a new
  detection. Dissolves, wipes and fades to white aren't found.
- `_join_blends` counts a cut with one or two mixed frames as one. Its limits 0.95 and 0.9 are
  tight on purpose: with 0.8 a five-minute stretch of a real film got 163 extra cuts from
  movement.
- `_repeats` (since `shots/3`) finds frames that only show the one before again, as in silent
  films at 25 fps or films at 24 on 30 fps. They used to make false cuts. Leaving them out alone
  loses real cuts in films that move a lot; the rule with `_BEATS` and `_LESS` brings them back.
- Try a new rule on several real films, look at every cut where old and new disagree, and don't
  change the expected value of a test to make a limit pass. 032 has the numbers.
- Close the generator of `VideoSource.get_frame_range`: an open one keeps the film locked.
- Paths of films stay in the settings of this computer (`lab_films`), never in the file.

- `ui/lab/workspace.py` is the Lab in the main window: projects, pages, panels, and what is
  remembered in `view_state`. `ui/lab/session.py` holds the project and what is chosen;
  views follow its signals and never talk to each other. `ui/lab/keys.py` has every key.
- The Lab's 3D view is painted with QPainter in a parallel projection, not with VTK: equal
  times look equal, and it can be tested off screen. Column 0 is on the left there; in the
  main 3D view it's at x = W.
- Under 1200 px the Lab shows one view and the right panel lies over it as a drawer.
- Each page of the Lab remembers its own panels (`page_panels` in `view_state`; `panels` stays for
  older versions). Lower than 700 px (a window of 800) the tables begin closed.
- What the Lab can do has a name in `ui/commands.py`; its bar, menus and keys call
  `LabWorkspace.do/can/is_on/why_not`. `ui/lab/parts.py` has the rows, forms and heads of all pages.
- A result says which frames it holds in `result["sampling"]` (`sampling_of`; `end` is the
  last frame). `lab/results.py` turns a result into a volume of a project.
- Corrected cuts of the Lab win over the calculated ones on the main timeline
  (`Playback.correct_cuts`).
- Values in `view_state` come from a file: restore them in guarded parts.
- The theme's stylesheet sets font sizes, so `setFont` does nothing on tables.
- `ui/lab/volume_drawing.py` draws the 3D view from a plain `Scene`, for the screen and for
  files. `ui/lab/figure.py` saves pictures and videos with it, in the background, and reads
  the planes from the film in full size. The scale bar must keep the length of the time map.
- `ui/lab/on_volume.py` has what volumes and timelines share when words are dropped on them
  or a stretch is marked (`WordTarget`, `Marker`). `session.stretch_for` alone decides where
  a word goes: marks, then what is under the pointer, then free room.
- `lab/topics.py`: a topic is a group, a word or a label; alike in writing means the same
  topic. The page Films and the charts of words count with it. Never merge similar words.
- Page Pictures: `lab/pictures.py` makes one picture of a stretch, frame by frame, without Qt.
  `ui/lab/picture_loader.py` reads few frames for the screen, `picture_files.py` many for files.
  A new kind needs a line in `KINDS` and a page in `methods.py`. The common scale covers four in
  five maps on purpose; the largest value would leave the others dark.
- Pages that show "What is chosen" keep `_all`: a click there chooses one and must not make the
  others vanish. Empty it when something else is shown.
- Page Sections: `Scene.reach` keeps one scale for all volumes of a page or sheet.
- Charts: `lab/charts.py` prepares numbers, `lab/figures.py` draws with matplotlib. Import
  `figures` only when needed (0.5 s). A saved chart holds its settings, never a picture.
- `macos.spec` copies the collected files into `MacOS/` only when PyInstaller left that folder
  empty. Doing it always doubled the app (1.8 GB) and broke its signature. After a build,
  `codesign --verify --deep --strict dist/KinoVolume.app` has to be silent.
- `macos.spec` names matplotlib's SVG and PDF parts and copies the libraries' version
  records: without them the built app can't save such charts, and nothing here shows it.
  Try saving in a built app after changing either.
- `lab/package.py` writes files: never over an existing one, nothing left if cancelled, no
  path of a computer. `lab/imports.py` shows a preview first; a missing row deletes nothing.
- `LabSession.exports` is a second queue, so files don't wait for a long analysis. Work there
  gets `package.snapshot(project)`, because the project may change meanwhile.
- A new measure, statistic or chart needs its page in `lab/methods.py`.
- The guides are `resources/guide/<language>/lab.md` and `app.md`, shown by `ui/guide_window.py`.
  A test finds every “name” of a guide in the code, so rename buttons in both. Links `#show-films`
  open a page. `scripts/guide_pictures.py` (Lab, two films) and `scripts/guide_pictures_app.py`
  (the example film) make the pictures anew, `scripts/readme_pictures.py` the still ones of the
  README and `scripts/readme_movies.py` its moving ones. `PICTURES_HOME=folder` keeps the analysis
  of the long film between runs. They draw without a screen; never photograph the real one.
- The README is the way in, `docs/reference.md` has every detail. `tests/test_readme.py` checks
  links, alt texts, “names” on the screen, unused pictures and that they stay under 15 MB.
- The small "i" beside a head shows a text of `ui/explanations.py`: what it is, when it helps and
  at most one tip. The guide says the rest.
- Spanish in the Lab: a film has “cortes”, a picture through time is a “rebanada”. Never mix them.
- `StripsCanvas._fill_height`: few films use the whole page. Buttons in a narrow bar: hide the
  slider before letting text be cut.
- `tests/lab_ui/test_worked_example.py` is the acceptance test of the Lab.

## Threads and the interface

A worker that often calls something that briefly releases Python's lock (a Qt signal is
enough) can keep the interface from ever getting a turn. `ExportJob._report` limits its
reports and sleeps 1 ms for this reason. Do the same in any new worker made of Python
loops. The processors were measured (11 runs): longest wait 24 ms, so they're left alone.

Python's automatic garbage collection is off (`ui/garbage.py`): it ran in whatever thread was at
work, and when that one drew a chart while closed windows lay around, Qt crashed. A timer of the
interface collects instead; in tests, the end of each test does.

`sizeHint` and its relatives never change a widget, not even for a moment: each change asks for a
new layout, which asks for the size again. Everything looks right then and one core is busy until
the end. It happened to `ViewBar`; `tests/test_rest.py` finds it.

## Known faults at this commit

- Slit-tear in 3D: curtains stand at x = px, so a line drawn on the left should appear
  on the right, in preview and export. Seen in the code, not rendered; no plan covers it.

The user reports a crash when typing frame numbers. It was **not** reproduced in 40
random edits in the full window. Don't claim it's fixed without evidence. A crash log
is now written to `~/Library/Logs/KinoVolume/crash.log` (Help > Open Log Folder).
Only `RangeSlider.set_values` and `FrameScrubber._set_range` may move the marks.

## Already solved (older notes said otherwise)

- Each processor has its own decoder, and `VideoSource` has a lock.
- Slit-scan, oblique too, reads in sequence and keeps no frames. Until plan 010 oblique
  left black pixels where one batch of rows needed more than 60 frames.
- Slit-tear and Slice build large images on disk (`np.memmap`).
- The 3D view can use the GPU, and logs a warning if it falls back to software.
- `onnxruntime` already includes CoreML. Don't add `onnxruntime-silicon`.

## Testing

- `QT_QPA_PLATFORM=offscreen .venv/bin/python -B -m pytest -q`. All tests
  should pass. Fixtures are in `tests/conftest.py`.
- A real `QtInteractor` **segfaults** with the offscreen platform. Use the
  `preview3d` or `fake_interactor` fixture.
- The main window without 3D works off screen, including typed input.
- Don't let tests write to `~/Desktop/KinoVolume` or `~/.kinovolume_settings.json`.
- `KINOVOLUME_LANGUAGE=es` runs them in Spanish. Tests of English wording fail then; anything else
  that fails uses a shown text as a name. The end of the run lists texts without a translation.
- `tests/test_fits.py` measures every text of the main window and the Lab in 1280 × 860.
- `audit_script.py` is out of date; `audit_exporter.py` can't see material faults.

## Measurements (Apple M1)

| What | Result |
|---|---|
| Seek to a random frame, 720p H.264 | 11-92 ms |
| Next frame in sequence | 1.9 ms |
| Random frame of a 5-minute 1080p H.264 film, through `FrameService` | median 129 ms, slowest of 40: 245 ms |
| Load Fill, 30 / 120 / 300 planes, 1080p noise PNGs | 0.7 / 2.2 / 7.0 s; first 24 planes in 0.6 s |
| Move the loaded planes | 0.2 / 0.4 / 0.8 ms |
| Draw them at 1600x1000 and read the picture back | 13 / 37 / 62 ms |
| Whole benchmark film (600 frames 1080p): most modes / Fill / oblique | about 2 / 7 / 3 s; peak 345-541 MB |
| PNG of a 1080p frame, level 6 / 3 / 1 | 152 ms, 2.85 MB / 101 ms, 2.91 MB / 77 ms, 4.43 MB |
| One scan tick, 120 planes from 1080p, view 1920x1064 | median 4-22 ms, by look; the slowest 5% of the heaviest looks 26-44 ms |
| 10 s of video, 1920x1080, 25 per second, 120 planes with scan and captions | 11.8 s; memory about 1.1 GB, 4K too |
| Live recording of 120 planes, 2200x1520 | about 20 new pictures a second, the rest repeat |
| Largest texture | 16384 px |
| `cv2.VideoWriter` with `avc1` | works; no ffmpeg on this Mac |

## Things to watch

- Preview quality lives in `state.preview_quality` and applies to every 3D view;
  `cylinder_preview_quality` only adds "No preview". `set_quality` never redraws.
- Every `display_*` starts with `_start_scene(images)` and ends with `_finish_scene()`.
  Add faces with `_add_textured_quad` or `_add_textured_surface`; they reduce to the
  chosen quality and split above the graphics limit. Each side is reduced separately.
- SSAA and depth peeling exclude each other (`_set_render_mode`). Peeling covers 8 layers.
- Use `_scene_kind == "fill"` for "is Fill", never a row's `isVisible()`: that is false
  until the page shows.
- Orthogonal frames aren't in `_mesh_actors`; only `FramePlanes` may touch them. The list
  survives a redraw and ends with `begin_scene`. `result["shown_frames"]` keeps it.
- Metadata version 2 has `source_video.path` (unless switched off) and `display_frames`.
  Version 1 folders still load. Never put the path anywhere else in the file.
- Only `FillVolume` may touch the Fill actors. Its planes arrive after the scene is set
  up: reset the clipping range when they do, and use `plane_added` for new actors.
- Fill pictures share 1.5 GB (`fill_memory` in the settings). "Full" is reduced to fit and says so.
- When comparing renders, use a new `pv.Plotter` for each scene. A bare plotter reused
  after `clear()` drew with an old camera; the app's own preview doesn't.
- `Preview3D` is one shared widget: inversion, wireframe and clip flags outlive a scene.
- Processors replace QThread's `finished` with their own `Signal(dict)`. Before deleting
  one, `wait()` for it. `ExportJob` keeps QThread's signal and reports with `saved`.
- An export works on what it was given when it was added. Nothing in it may read
  `ProjectState` or a widget. Trimesh exports can be cancelled only between steps.
- Don't generate into the folder of a running export; `MainWindow` refuses it.
- Captures of every view go to `captures_dir(state.output_dir)`, which knows the folder of the
  settings; name them with `capture_path`, and in messages the folder with `captures_name()`. `_present_result` tells the views where before it draws.
- `reason_against`, `prepare` and `complete` in `processing/generation.py` serve Generate and the
  queue. A new check or a new entry in the metadata belongs there, or the two differ.
- A job reads its own `ProjectState`, never the window's. The queue holds while the window
  generates; while a job runs, Generate adds one that comes next.
- `pictures_of` says for each picture whether time runs ACROSS, DOWN or not at all. A new kind of
  picture needs a line there and one in `test_time_runs_from_left_to_right_on_a_sheet`.
- `main.py` switches off Pillow's limit of 178 million pixels: a whole film can be one picture.
- Tests: `conftest.py` answers the closing questions and replaces the Trash.
- Tests: call `finish_exports(window)` before looking for exported files.
- After changing a processor or exporter, run `scripts/benchmark.py`; hashes must match.
- Many `except Exception` blocks and `print` warnings hide failures. Log and show instead.
- `ProjectState` checks nothing: borders can exceed the frame. `recipe.fit` does check.
- A new setting needs a line in `recipe.FIELDS`, a widget in the panel's `show_settings`, a value
  in `presets.py` and one in `OTHER` (`tests/test_settings_you_keep.py`). Undo, presets, sessions
  and the batch then know it. Names in `FIELDS` are part of saved files.
- **Settings of the app** (`utils/preferences.py`) are not settings of a volume (`recipe.FIELDS`).
  A new one needs a line in `PREFERENCES`, a row in `ui/preferences_window.py`, a branch in
  `PreferencesDesk.follow` if it can count at once, and a line in both guides. Read them with
  `preferences.get`, never `load_setting`: a value that makes no sense then counts as not chosen.
  The language is English until somebody chooses another one, whatever the computer speaks.
- `show_settings` never announces a change (`ui/sidebar/quiet.py`). What the user changes must
  end in one of the signals in `SettingsDesk.watch`, or undo doesn't see it.
- ⌘O, ⌘S and ⌘Z also belong to the Lab. While it is open the window's own keys are *removed*:
  a disabled action still keeps its key in a native Mac menu.
- macOS moves menu lines that begin with "Settings", "About" or "Quit" to the program's own menu and
  gives "Cut" the job of cutting text. `StaysHere` (`ui/command_menu.py`) prevents it: add new
  menus through it.
- `ui/appearance.py` sets the style "Fusion" and a dark palette before the first window. The
  native Mac style draws other edges and arrows than the offscreen pictures; with one style, what
  the tests and `scripts/interface_pictures.py` show is what people see. Call `appearance.dress`
  in each new script that makes windows.
- A `QPushButton` with a menu and its text on the left loses its padding: use `SideMenuButton`.
- Never photograph the screen (`QScreen.grabWindow`): macOS asks the user for permission and the
  picture shows whatever is on it. `widget.grab()` is enough.
- Unused: `_show_slitscan_3d_preview`, `_show_slitscan_void_3d_preview`,
  `_show_slitscan_mask_selector`, `SLITSCAN_MAX_OUTPUT`. Confirm before deleting.
- `testing_vid/` and the output folder may hold private material. Don't upload it.

- A text is either shown (`tr("…")`, `counted(n, "1 shot", "{n} shots")`) or a name that the
  program uses (English; shown with `tr(name)` or in a `Choice`, whose signal is `name_changed`).
  Never compare or store what `tr` gives. Column names, file names and stored values stay English.
- New texts use `tr` from the start and get a line in `es.json`; `scripts/check_language.py es` must
  say 0, 0, 0. Names shown with `tr(name)` belong in `lists()` there, since no search finds them.
- No fixed widths for what holds text: Spanish is a third longer. Lists may shrink
  (`setMinimumWidth`), long names are a `ShortLabel`.
- A stack that changes its height with its page must not say `hasHeightForWidth`: Qt then takes the
  highest of all pages.

## Working rules

- One plan at a time; tests before and after; update `plans/README.md`.
- Follow the workspace review rules (kluster) when those tools exist.
- Don't change how generated images look unless the plan says so.
- When a plan changes a fact here, update this file in the same commit.
