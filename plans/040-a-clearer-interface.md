# 040: A clearer interface

The analysis of the whole interface and the plan for a new order. 041 to 046 are its parts.

## Why

"I feel there is some lack of organization and logic to the menus. I would like in this session that
we try to come up with a new interface, now that we know most of the features of the software so that
it looks organized, works well for the user to find the stuff, and is also aesthetically pleasing.
[…] Make sure you don't change the behavior of the tools and everything works."

Thirty-nine plans each added their control where there was room. Nobody had looked at all of them
together. For this plan every state of the window was photographed (`scripts/interface_pictures.py`,
about 70 pictures: each mode, view, panel, menu, dialog and page of the Lab) and looked at, one by
one.

## What works, and stays

- **The three things one does** are already separate: set up a volume, look at it, study films. The
  buttons at the top follow them.
- **Generate is always in sight**, with what it will cost just above it.
- **Direct manipulation**: the mask, the slit, the circle, the travelling frame and the marks are
  dragged where they are seen. Numbers follow.
- **The linked views of the Lab**: picture, volume, two slices and timeline show one moment.
- **Nothing is lost by accident**: undo, recovery, results that wait for a decision.
- **Quiet, dark colours with one accent.** They leave the film alone. They stay as they are.
- **Honest words**: what a number means, and when it misleads.

## What gets in the way

Each with the principle it offends. Numbers were counted in the pictures at 1280 × 860.

### Where things are

1. **The most important choice is hidden.** What to make is one closed list, so that nobody sees that
   there are seven possibilities. Void and Fill are a second list inside the first. They differ in what
   they look like, cost (a few MB against hundreds), need, offer in 3D and can be exported as: they are
   two kinds of volume. *(Recognition rather than recall.)*
2. **Six ways out, in six places.** PDF in the sidebar, "Export this view…" in a corner of the 3D view,
   Blender and 3D printing in the menu File, the camera among the icons, the video inside the camera
   moves, the comparison sheet inside the list of results. Somebody who wants a file must know where
   its kind lives. *(One place for one job.)*
3. **The sidebar mixes before and after.** The box "Export" holds choices for the next volume (format,
   folder) and actions for the last one (PDF). Five of its eight controls are in the settings as well.
   It takes 360 of 1080 pixels, and so the settings that one changes each time need scrolling.
4. **The stretch of the film belongs to the settings, but its numbers stand alone** in a row of their
   own below the picture, far from everything else that says what will be made.
5. **The menus at the top hold 12 commands of about 90.** On a Mac, the menu bar is where people look
   for a name, and the search in Help only finds what is in it. *(Discoverability.)*

### How it looks

6. **17 icons without a name** in the 3D view, in rows that follow the order in which they were
   invented: camera, sound, box, colours, info, house, arrows. Some are grey on grey and look switched
   off. *(Visibility; meaning before decoration.)*
7. **The controls of a volume come from four corners**: icons top right, looks bottom right, panels top
   left, strips below. They lie on the volume, and at 1100 × 750 they cover a third of it. Nothing says
   which corner will answer. *(Proximity; consistency.)*
8. **Boxes in boxes.** "Cuboid Parameters" holds "Mask Borders" and "Extraction", each with a frame,
   margins and a title. The frames take room and say little.
9. **Everything weighs the same.** "Open Result Folder…", needed once a week, is as wide as Generate. A
   film that is open still shows a button for opening one, and four lines of facts.
10. **The 2D view is a different app**: its own pad of arrows for moving (dragging does it), five tiny
    buttons R, T, L, B and Flip without a word, a second Save.
11. **A ticked box is a red square** without a tick, and a list shows a dot where others show an arrow.
    Without colour vision, on and off differ only in brightness. *(Accessibility.)*

### The Lab

12. **Four rows of buttons before the film begins**: window, project, analysis note, tools. The eight
    tools take a row of their own, though one of them is in use at a time, and nothing says what the one
    in use waits for.
13. **Names that collide**: "Tracks" opens a panel whose heading is TRACKS AND WORDS and that has a button
    "Tracks"; "Marks" is beside "Mark"; "Save", "Save Result" and "Save…" are on screen together and save
    three things.
14. **The panels stay as they were on every page**, so that a chart gets a quarter of the window, between
    a table and the details of a film.
15. **It explains itself in a window elsewhere.** The guide is good, but one must leave the thing that
    one doesn't understand, and know what it is called. *(Help where the question arises.)*
16. **The start is a wall**: an empty Lab shows all its tables and tools at once, and the three steps that
    everything else needs (add a film, analyse it, choose what to do) aren't said.

### Less useful

17. The arrows for moving the 2D picture; zoom speed and direction inside the 3D view (they are in the
    settings, where one sets them once); the long list of numbers under each mode, of which one line
    matters while choosing.

## The order

**One place for each job.** Learn these five and everything can be found:

| Where | What |
|---|---|
| **Left** | What will be made: film, kind, area, time, files. Generate below. |
| **Above the picture** | How I look at it: views, tools, zoom. Always a word beside the icon. |
| **Right** | How it looks: the settings of what is on screen, and of the tools that are on. |
| **Below** | Time: the film, the travelling frame, the camera's move. |
| **Top right** | What comes out: Save, Export, Results. |

The Lab has the same order: project at the left, tools above, details at the right, time and tables
below, Export at the top right.

**Rules**

1. Everything has a name. An icon stands alone only if everybody knows it (plus, minus, play), and even
   then a tip says its name and its key.
2. The menu bar is the complete index: each command is there, with its key, also those that have a button.
3. What is needed each time is open. The rest is folded to one line that says what it is set to.
4. The same thing looks and works the same everywhere: one section, one bar, one info button, one icon
   for one meaning.
5. What can't be used now is grey, in its usual place, and says what it needs.
6. An explanation is beside the thing: an **i** opens three sentences, and from there the right part of
   the guide.
7. Nothing changes its meaning. Modes, settings, file names, sessions, projects, presets and keys stay
   what they are; old ones open as before.

## The plan

| Part | What | Who |
|---|---|---|
| 041 Building blocks | Line icons, sections that fold, the bar above a view, info buttons, ticks and arrows in the theme | main |
| 042 The window | Kinds of volume at a glance, sidebar, top bar, Export, menu bar, start | main |
| 043 The pictures | Bar and panel of the 3D view, the same for 2D | subagent A |
| 044 The Lab | One row less, tools as a menu that says what to do, panels for each page, first steps, info buttons | subagent B |
| 045 The words | Guides in both languages, first steps, README, all pictures | subagent C, after the others |
| 046 A second look | Somebody who didn't build it tries to find every command of the old interface in the new one, in both languages and three sizes | subagent D |

**Why so.** 041 comes first because the others stand on it. 042 touches what everything hangs on (the
window, the state, sessions) and must fit all the others, so it isn't given away. 043 and 044 are large,
closed in themselves and don't touch the same files, so they can be made at the same time, each on a copy
of the code. Texts and pictures come when nothing moves any more. The review needs eyes that don't know
where things are.

Each part keeps all tests green; a test may change only where it names a place that moved, never what it
expects a tool to do. Afterwards the same pictures are taken again and laid beside the first ones.

## Not done, on purpose

- **No other colours, fonts or toolkit.** The look is liked, and it works.
- **No modes by "simple" and "expert".** Two interfaces are twice as much to learn. Folding does it.
- **No panels that can be dragged anywhere.** They would bring back the four corners.
- **No change to what a tool does**, even where one could think of something better. Those ideas are in
  the list at the end of 046.
