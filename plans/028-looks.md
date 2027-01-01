# 028: Looks, and volumes on comparison sheets

## Why

After a long search the volume looks right: the angle, the background, the opacity, the cut. Then
the next film starts from nothing. The user wants to keep a look and give it to another film, and
to compare many films under the same settings. Until now the view also forgot how a result was
looked at as soon as another one was opened.

## Decisions

- **A look is a small dictionary** with parts: camera; colours; what stays visible; planes; cut;
  scan. A part that is missing leaves the view alone, so one can keep "only the background".
- **Everything is relative.** Places are parts of the volume and distances follow its diagonal, so
  a look made on a 10-second stretch fits a whole film.
- **Each result comes back as it was left.** That needs no button. A session keeps it too.
- "Same Look for Every Volume" is a switch, off at first: it helps when one compares, and is in
  the way when each volume is a picture of its own.
- Eight ready-made looks, one of which is "As at the start". Those that need the frames inside
  are off for hollow volumes.
- **Sheets take their pictures with the 3D view of the window**, one after another, because a
  second one would need the same memory again. They are taken only when "3D view" is chosen, and
  the window gets its volume back as it was.
- All volumes of a sheet are cut to the same part of the picture. The line at the bottom says
  that they are drawn equally large, or that their sizes can't be compared.
- A look doesn't change how anything is generated or exported.

## What isn't possible

- What only a filled volume has (Show, planes) does nothing on a hollow one.
- The kind of result, the quality of the preview and camera moves aren't part of a look. Moves
  have their own list.
- On a sheet a volume of one hour is as large as one of ten seconds. Pictures with time along a
  side show true lengths.

## Steps

1. `ui/preview/look.py`. **Verify:** through a file and back; nonsense; another size and length;
   every ready-made look on filled and hollow volumes.
2. `ui/look_desk.py` and the button. **Verify:** coming back to a result; the same look for all;
   sessions; saving some parts only.
3. `ui/sheet_views.py`. **Verify:** each volume is whole; the window is as before afterwards, with
   its settings; closing in the middle; a result whose files are gone.

## What came out

Looking at the ready-made looks with a real film showed an old fault: without perspective, a
filled volume was **invisible from the left, right, top and bottom**, because every frame was seen
exactly edge-on. Those views now turn by a few degrees, just enough to close the gaps.

Measured: five volumes of 150 frames (320 × 240 pixels) are on the sheet after about a second.
Larger frames take longer, because each volume has to be read again.
