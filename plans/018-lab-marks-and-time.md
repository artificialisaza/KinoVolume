# 018. Lab: whole pictures, choosing marks, and moving between fragment and film

Written 2026-12-29 against `6a90bfb`, from what the user met in real work.

## Why

- A saved 3D picture was cut at the left, top and right. `View.needed()` cuts on purpose at
  the edge of the panel when the block goes past it, and nothing said so.
- With many marks the picture is unreadable: every region, box, time span and track is drawn,
  and only whole tracks can be hidden.
- Going from a fragment to the whole film and back needs the timeline or the key W, and the
  times that are shown can't be typed.

## Steps

1. **Whole by default.** `View.whole` (True): a block that goes past the view is drawn at
   zoom 1 and centred, in the same direction. "As on the screen" in the dialog keeps the cut.
   **Verify**: a test with zoom 8 and shift finds every edge of the block and every bracket
   inside the sheet, for a picture and for a video.
2. **Overlapping brackets get their own rows**, and many rows move closer together, so that
   the marks never hang lower than the block is high.
   **Verify**: test with 12 overlapping time spans: no two brackets of a row overlap.
3. **Marks to show.** `Tools.shows` (cuts, sections, groups, measurements, names) and
   `Tools.hidden` (ids of tracks, words, groups and measurements). One list with ticks,
   `ui/lab/marks_list.py`, used by the 3D view, the Sections page and the save dialog.
   Saved with the project.
   **Verify**: hiding one word hides its sections in the timeline and in the volume; the
   dialog begins with what the view shows and changes nothing in the view.
4. **Names that say something.** In a saved picture a time span without a label shows its
   length, a region without a label no name.
5. **The stretch bar** above the timeline: Whole film (on and off; back to the last
   fragment), Shot, Marked, Chosen, one stretch back and on, and the two times as fields that
   take `1:02`, `0:01:02.5`, `62.5` or a timecode. W does the same as the first button.
   The box in the overview can be made longer and shorter at its edges.
   **Verify**: tests for the button, the fields (also nonsense) and the edges.
6. **Fit** in the View list: everything that is drawn, with its brackets, fits the panel.
7. **More for a saved picture**: its shape (cut to content, 16:9, 4:3, square, upright), the
   size of the letters, a title.

## Do not

- Don't change where a frame is in the block, or the scale bar: they are measured.
