# 027: Only what moves stays visible

## Why

A Fill volume is a solid block: the first frame covers the rest. Lower opacity turns it to fog,
and cut-outs have to be decided before generating. The user liked one idea most of all: only what
moves stays visible, so that a dance becomes a ribbon and the room disappears.

## Decisions

- **A way of looking, not of generating.** It works on every Fill volume that exists, changes no
  file, and can be tried in a second.
- One list, "Show": everything; what moves; what stands still; what stands out from the
  background; bright parts; dark parts; strong colours. A slider for how strong, and behind "…"
  the softness, how far away the compared frames are, and whether a moving camera is ignored.
- **Two steps.** Every part of a frame gets a strength (slow, once, on threads). Strength becomes
  opacity (at once, on the graphics card). So sliders answer immediately with hundreds of planes.
- **Preview and export use the same sum**, as with everything else in Fill.
- **What counts as moving.** A part must differ from the frame before *and* the one after; if
  either were enough, a figure would drag a ghost of the room along, and a cut would make
  everything move. Inside plain clothes nothing differs, so optical flow fills them, but only near
  real differences: alone, it sees movement in empty skies.
- **Old films**: differences in brightness between two frames are evened out, and what differs
  everywhere by about the same is taken for grain.
- **What stands out** compares with the median of eight frames around, inside the same shot. Where
  the shot is short, it looks less far.
- **The moving frame of a scan stays whole**, so that one sees where the figures come from. Can be
  turned off.
- A move can hold the strength as a channel of its own. The ready-made one is called Dissolve.
- **Without a choice nothing may look different** from before, not even by a rounding.

## What isn't possible

- It doesn't know what a person is. Smoke, water and scratches move; a sleeping person doesn't.
- With cut-outs the pictures have to be made anew after each change of the slider, about a second
  for a hundred frames, and the moving frame of a scan isn't whole.
- The film's own edge moves when an old print isn't steady. Cut the frame a little smaller.

## Steps

1. `processing/visible_parts.py`. **Verify:** a ball over a patterned wall; with a turning camera;
   a cut; flicker; one frame only.
2. Shader, planes and controls. **Verify:** no picture is read again for a slider; a choice made
   while reading wins; stop and continue; cut-outs; off again gives the picture from before.
3. Scan, moves, export. **Verify:** the exported picture's opacity equals the view's; everything
   is put back after a move.
4. Look at it with *Design for Dreaming* (colour, dancers, a crowd) and *Man with a Movie Camera*
   (grain, flicker, unsteady print).

## What came out

About 25 ms a frame for "what moves" and 50 ms for "what stands out", on three threads: a second
or two for 120 frames. The first version compared pictures only; a test with a plain ball showed
that it was hollow, which is why the flow was added.
