# KinoVolume, step by step

A film is a stack of pictures. Put them one behind the other and you get a block: width, height
and time. KinoVolume cuts that block, opens it and lets you go around it. Your films are never
changed.

This guide is about making volumes and pictures. For finding shots, putting words on films and
comparing them, there is the [guide to the Lab](lab.md).

## In five minutes

1. Choose “Open Film…”, or drop a film on the window.
2. Choose a short part with the two red marks below the picture. A shot of 5 to 20 seconds is
   good to begin with.
3. Choose what to make at the left. “Cuboid Void” is the outside of the block.
4. Press “Generate”. The result opens by itself.
5. Turn it with the mouse. If you like it, press “Save Result”.

[Take me through the first steps with an example film](#show-first-steps)

## The window

![The main window](../pictures/window.png)

1. Your film, and how long and large it is.
2. What is made of the film: one of seven kinds. Below it are its settings.
3. “Generate” makes it. “Add to Queue” makes it later, in the background.
4. The four places: “Set Up” shows the film and where it is cut, “2D View” and “3D View” show
   the result, “Lab” is for studying.
5. The film. Frames and points on it can be dragged.
6. The part that is used, from In to Out.
7. Play, go to the next cut, set In and Out.

At the top right are “Results” with everything that you made, “Save Result”, “Export” to take it
with you, and the gear with the [settings](#settings). The language is there, too.

A small “i” beside a heading explains what is below it. At the end of this guide is a list of
[all menus](#the-menus), in case you look for something.

### Choose a part of the film

Everything begins with a good part. Play with the space bar, go frame by frame with the arrow
keys, and set the beginning with `I` and the end with `O`. The buttons with a line and an arrow
go to the cut before or after. The small loudspeaker lets you hear the film while it plays. A
double click between two cuts takes the whole shot.

“Skip” takes only every second, third or tenth frame. Long parts get smaller and faster by it.

## The seven kinds

![The same dance in seven kinds](../pictures/modes.png)

| Kind | What you get | Good for |
| --- | --- | --- |
| “Cuboid Void” | The outside of the block: what happens at the border of the picture | Going around a scene; paper models |
| “Cuboid Fill” | The block with all pictures in it, one behind the other | Going into a scene; only what moves |
| “Cylinder” | A tube: a circle of the picture through time | A simple form to print and fold |
| “Rings” | A disc, like the rings of a tree: the beginning in the middle | A whole film in one picture |
| “Slice” | One line of the picture through time | Rhythm, camera moves, people who pass |
| “Slit-scan” | A slanted cut: every place shows another moment | Bodies and places that bend |
| “Slit-tear” | The lines that you draw, through time | One detail, or one path |

### Void or fill

“Cuboid Void” takes the border of the picture through time: six sides, light and quick, and good
for paper models. “Cuboid Fill” keeps every picture, so you can look inside. It needs far more
room on the disk; the line above “Generate” says how much.

To have only a part of the picture, drag its red frame inwards, or write numbers at “Area”.

### Cut something out

With “Cuboid Fill” you can take the background away before the volume is made. Open “Cut
Something Out” at the left:

- “Chroma Key”: everything of one colour goes.
- “Edge Detect”: quick, finds clear outlines.
- “AI Segment”: finds the main figure by itself. The first time, it fetches a small model from
  the internet.

Look at one frame with “Preview Mask” first. If only parts of a figure should stay visible, you
often don't need any of this: see [Only what moves](#only-what-moves).

### Slices that cross

In “Slice”, tick “Orthogonal” to cut twice, upright and lying. In 3D the two pictures cross each
other, and the strip below puts whole frames of the film where they belong. A click on the strip
adds one.

## Look at a volume

![The 3D view](../pictures/volume.png)

| To | Do this |
| --- | --- |
| Turn it | Drag, or scroll with two fingers |
| Come closer | Mouse wheel, or pinch |
| Move it aside | Hold Shift and drag |
| Tilt it | Hold ⌘ and drag |
| Look at one point | Double-click there |
| See it from the front, back, left, right, top, bottom | `1` `2` `3` `4` `5` `6` |
| See all of it | `F` |

The bar above the volume has what you do with it:

| Button | What it does |
| --- | --- |
| “Views” | Fixed sides, such as front and top, and how the mouse turns |
| “Fit” | Brings everything into sight |
| “Spin” | Turns the volume by itself |
| “Cut” | Opens it along a plane, as with a knife |
| “Scan” | Sends one frame through it, see [Go through time](#go-through-time) |
| “Camera Moves” | Plans a video, see [A video](#a-video) |
| “Sound” | Puts the sound of the film beside it |
| “Picture”, “Record” | Save what you see as a picture, or what you do as a video |
| “Look and Time” | Shows or hides the panel at the right |

The panel at the right has how it looks. In the part “Look”:

- “Show” chooses what stays visible, see [Only what moves](#only-what-moves).
- “Opacity” makes the frames see-through, and “Blend” is how they mix.
- “Background” is what is behind the volume.

In the part “Time”:

- “Shape” is the line along which the frames stand, see [Bend time](#bend-time).
- “Frames” is how many pictures of the volume are shown. More make it denser and slower.
- “Spacing” pulls them apart.

None of this changes the result, only how you see it.

### Only what moves

“Show” chooses which parts of the pictures you see. The rest is see-through, so that people
become ribbons and walls disappear. Nothing has to be generated again.

- “What moves”: parts that are somewhere else a few frames later.
- “What stands still”: the opposite, the room without the people.
- “What stands out”: parts that differ from the background.
- “Bright parts”, “Dark parts”, “Strong colours”: by light and colour.

“From” says how strong it must be. “More…” has finer settings, such as “Ignore the camera's
movement”.

### Bend time

In a filled volume the frames stand in a straight row. “Shape”, in the part “Time” beside the
volume, puts them along another line:

![Six lines of time](../pictures/shapes.png)

- “Arc”: time turns to one side. At 360° the end meets the beginning, a wheel.
- “Twist”: the frames turn like a corkscrew.
- “Spiral staircase”: time goes round and climbs.
- “Snail”: time goes round, and the film begins in the middle.
- “Wave”: time swings from side to side.
- “Drawn line”: open “More…” and draw it with the mouse.

“Bend” says how much. “More…” also has “Turn upwards” and “The other way round”. More “Frames”
make the line dense. “Spacing” makes the line longer and gives the frames more room. The scan
follows the line, and so do the 3D files, Blender and the 3D printer. In a video, the ready-made
move “Roll up” bends the straight volume into its shape.

### Go through time

The scan sends one frame through the volume, a little like in a hospital. It is the button “Scan”
above the volume. Drag the frame, or press the space bar. “Spotlight” makes all other frames
faint, “Build” lets the volume grow, “Trail” leaves a tail behind the frame.

### Hear the film

An extra that stays off until you ask for it. The button “Sound”, above the volume, puts the sound
of the film beside the volume. The sound of a moment lies beside the frame of that moment, also
when time is bent.

![The tones of a film beside its volume](../pictures/sound.png)

- “Tones” is a picture of everything that sounds: low tones near the volume, high ones further
  away. Voices are stacks of lines, music is steps, noise is a cloud.
- “Loudness” is a wave: wide where it is loud, red where the sound is low, blue where it is high.
- “Where:” puts it on the ground, upright at a side, above or below. If you don't see it, choose
  another place, or press `F` to bring everything into sight.
- “Fade quiet:” makes frames disappear where the film is quiet. Only filled volumes have it.

During a scan, a line shows which moment you see. The sound is in pictures and videos that you make
here, as something to look at: videos have no sound track. It isn't in 3D files, in Blender or in
3D prints, but the fading of quiet frames is in 3D files and Blender.

### Looks

“Choose or Save…”, in the part “Look” beside the volume, changes how a volume is shown, all at
once: camera, background, opacity, and what stays visible. “Save This Look…” keeps yours, for any
other film. “Same Look for Every Volume” is for comparing.

Every result comes back as you left it.

## Take it with you

Everything that you take of a view goes to the folder “Captures”, beside your results, or to the
folder that you choose in the settings.

### A picture

“Picture”, above the volume, saves what you see. “Background”, in the part “Look”, changes what is
behind the volume: one colour, nothing at all (“Transparent”), or a gradient. “Two Colours…” makes
one of your own. For print, the settings have a larger size.

### A video

- “Record” records what you do, until you press it again.
- “Camera Moves” plans a film: choose a ready-made move such as “Turntable” or “Fly through time”,
  or set keyframes of your own. “Render Video…” then draws it picture by picture, up to 4K. PNG
  frames can have a transparent background.

### Other 3D programs

Beside every result with sides is a 3D file, GLB or OBJ. In the menu “Export”, “3D File of This
View…” saves a filled volume as it is shown, and “For Blender…” also takes the camera move with it.

### An object

- On paper: “Paper Model (PDF)…” in the menu “Export” makes a sheet to cut out and fold, for
  “Cuboid Void” and “Cylinder”.
- With a 3D printer: “For 3D Printing…” in the menu “Export” turns what moves in a filled
  volume into one solid body, on a floor that holds it.

## Keep, undo, go on

### Results are yours to keep

You make ten volumes to find a good one. So a new result isn't saved until you press “Save
Result”. When you close the app, it asks about the others; what you don't want goes to the
Trash, and can be taken back from there.

“Results” at the top right lists all of this session. Click one to go back to it. Several can be
open like this at the same time, and “Use Its Settings” brings back how it was made.

If you'd rather save everything, or be asked before each new one, open the settings,
choose “Saving” and then “Unsaved results”.

### Undo and presets

⌘Z takes back changes of settings, one after another. “Presets” are settings with a name.
“Save These Settings…” adds yours.

### Sessions

“Save Session” in the menu “File” keeps the film, the settings, the results and the project of
the Lab together. It is a small list, not a copy. Without it, the first page still offers to
go on where you were.

## Many films at once

- “Add to Queue” puts what is set now in line. You can go on working, also with another film.
- “Many Films…” makes the same volume of every film in a list: of the whole film, of the same
  time, of the same part, of every shot, or of every stretch that has a certain word in the Lab.
  Shots and words are behind the button “From the Lab”.
- “Comparison Sheet…”, in the menu “Export”, puts them on one page. “One scale for all” shows
  a second equally long in every film; “All equally long” puts the middle of one under the
  middle of the other.

## Settings

“Settings…” is behind the gear at the top right, on the first page, in the menu of the app
(⌘,) and in the menu “Project” of the Lab. What you choose counts at once.

| Page | What is there |
| --- | --- |
| “General” | The language, and whether the app begins with the first page or with what was open the last time |
| “Saving” | The folders for results and for pictures and videos, what happens to results that you didn't save, the kinds of file |
| “3D View” | The look that a new volume begins with, its quality, the size of the pictures you take, how the mouse zooms |
| “Video” | What “Render video” begins with |
| “Lab” | Whether a new film is analysed by itself |
| “Storage” | What the app keeps on this computer, how much it is, and buttons that delete it |

![The page “3D View” of the settings](../pictures/settings.png)

To change the language, choose it on the first page or at “General”. The app opens again, and what
was open comes back. [Show me the settings](#show-settings)

“As at the Beginning” takes back everything but the language and the folders.

## The menus

Everything that the program can do is also in the menus. A line that is grey says why, when you hold
the mouse over it.

| Menu | What is there |
| --- | --- |
| File | Films and sessions: open, save, go on |
| Edit | Undo, presets and settings |
| View | The four places, the sides of a volume, and how large it is |
| Make | The seven kinds, and the buttons that make them |
| Result | Save it, look into it, and take it with you |
| Lab | The five pages, the project, analysis and export |
| Help | The first steps, both guides and the keys |

While the Lab is open, undo and redo work on its project.

You can also work without the mouse. Tab goes to the next control and draws a light ring around it.
The space bar presses it, and the arrows choose within a group, such as the seven kinds.

If Tab skips the buttons on a Mac, turn on keyboard navigation in the keyboard settings of the
Mac.

## If something doesn't work

| What you see | What to do |
| --- | --- |
| It takes very long, or the disk gets full | Take a shorter part, a higher “Skip”, a smaller area, or “Cuboid Void” |
| The volume is slow to turn | Fewer “Frames”, or a lower “Quality” |
| The app speaks the wrong language | Both languages are at the bottom of the first page |
| It is only a black block | Lower the “Opacity”, or choose “What moves” or “Bright parts” under “Show” |
| The picture is the wrong way round | Seen from the front, a filled volume is like a mirror. Press `2` for its back |
| A film was moved | The app looks for it beside the results and then asks you |
| The app stopped | Nothing is lost: open it again, and unsaved results are in the list |

“Open Log Folder” in the menu “Help” shows the notes that the app writes about errors. They help
whoever is to find out what happened.
