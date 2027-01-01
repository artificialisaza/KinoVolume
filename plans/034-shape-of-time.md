# 034: Time along a bent, twisted or drawn line

## Why

An idea from the list: "Curved, twisted or spiral time axis; volumes that follow a drawn path". The
user found it interesting. Until now the frames of a filled volume always stood in a straight row.

## Decisions

- **It changes the view, not the result.** A list "Time" below "Show" in the 3D view: Straight, Arc,
  Twist, Spiral staircase, Snail, Wave, Drawn line. Nothing is generated again, and "Straight" draws
  exactly what it drew before.
- **One slider, "Bend"**, from straight to as far as the shape goes. What only some people need is
  behind the button with three dots: upwards, the other way round, number of waves, the sheet to
  draw on.
- **Frames stay flat and whole.** They stand across the line instead of being bent themselves.
- **Neighbouring frames never cut through each other.** A bend is at least half a picture wide; if
  someone wants it tighter, the line gets longer.
- **A drawn line is seen from above**, begins at a dot, and is smoothed. The first frame looks the
  way that the line begins.
- **Everything follows**: scan, cut, spacing, looks, camera moves, GLB, OBJ, Blender, 3D printing. A
  new move, "Roll up", goes from straight to bent.
- Printed bodies that climb or twist get no floor and no supports of ours; slicers do that better.

## What isn't possible

- Flat frames seen exactly from their edge leave a thin slit, for example across a wheel.
- A drawn line that crosses itself has frames that cut through each other there.
- Only filled volumes. The sides of a hollow Cuboid are pictures of their own that would have to be
  bent.

## Steps

1. `export/time_shape.py`: the lines, and where each frame stands. **Verify:** 0 is straight; frames
   stand across the line, at even distances, turned but never mirrored; a wheel closes.
2. The view: planes, scan with its handle and marks, cut, box, camera, moves, looks. **Verify:** the
   scan handle stays on the line; a straight volume is the same as before.
3. The files. **Verify:** GLB and OBJ against the view; Blender's picture against the view in five
   cases; the printed body around the line.
4. The controls. **Verify:** a lopsided line goes the way it was drawn, also upwards; both languages
   fit.

## What came out

A dancer of 1896 becomes a wheel, a tower or a snail. Most telling is "Bright parts" together with a
bend: the skirt becomes one flowing ribbon around the middle. Blender shows the same picture as the
app in all five cases that were compared, also while a volume rolls up.
