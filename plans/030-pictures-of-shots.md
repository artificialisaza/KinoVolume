# 030: One picture for each shot, sorted by any measure

## Why

The user wanted "average image, difference image and motion heat map for a section" and "a gallery
with one still per shot, sortable by any measure". Both answer the same question: what does each
part of a film look like as one picture? So they are one page.

## Decisions

- **A fifth page of the Lab, "Pictures".** It shows what the page Sections shows (shots, words,
  groups, the marked stretch, what is chosen, whole films), but flat: hundreds fit.
- **Eight kinds of picture:** three stills, average, brightest, difference of first and last,
  movement, and movement without the camera.
- **Movement is measured, not only drawn.** Pairs of frames 1/12 s apart, so that films of
  different speed can be compared. Pairs across a cut are left out.
- **One scale for all by default,** a round number that covers four in five pictures. When the
  largest decided, one dissolve left all others dark. "Each its own" is there for quiet shots.
- **Quick on screen, thorough in files.** On screen at most 48 frames are read for each section,
  and only for those near what one sees. A sheet reads up to 300, single files up to 1500.
- **It is also a place to work:** many pictures can be chosen at once and get a word together.
- Sections without a value come last in every order, and are never counted as 0.

## What isn't possible

- The maps show change, not speed: a dark coat before a dark wall runs without a trace, a
  flickering lamp seems to move. Dissolves count as movement.
- Taking out the camera works for pans, turns and zooms over something with details. In a forward
  drive near things still move against far ones.
- When everything in the picture changes, the grain can't be told from the rest. So at most 8 of
  255 is ever taken off.

## Steps

1. `lab/pictures.py`: kinds, sums frame by frame, scale, order. **Verify:** made films with a known
   square in a known place, a moving camera, a cut, grain.
2. `ui/lab/picture_loader.py`: a thread with a limited store. **Verify:** closing in the middle.
3. `ui/lab/pictures_view.py`: the page. **Verify:** order, choice, keys, words, restoring.
4. `ui/lab/picture_files.py`, `pictures_dialog.py`: a sheet, or a folder with a table. **Verify:**
   cancelling leaves nothing, nothing is written over, the numbers in the table.
5. `lab/methods.py` and the guide. **Verify:** each kind has its page.

## What came out

Looked at with parts of *Man with a Movie Camera* and *Design for Dreaming* (38 shots together, and
later all 112 shots of the second). The first version of the grain filter took the usual difference
for grain and so hid most of the movement when the camera moves over details; on these films the
real grain was between 1 and 4 of 255.

Found on the way and mended, on the page Sections too: going from "Shots" to "What is chosen" went
on showing all shots, and leaving out a film did nothing to the chosen ones.
