# 031: The volume as a solid body for a 3D printer

## Why

An idea from the list: "Solid, printable volume from cut-out frames (STL or 3MF)". The user asked
how it would look. The GLB and OBJ files hold flat pictures without thickness, so no printer can
use them.

## Decisions

- **The space between the frames is filled.** Each frame gives an outline: what was cut out, or
  what "Show" leaves. An outline becomes a field that says how deep inside or how far outside each
  place is, and the fields of neighbouring frames are blended. A walk becomes one curved body
  instead of a row of cards.
- **It stands as the volume stands on screen**, turned but never mirrored, and the preview begins
  on the side that the camera sees. Its length in time follows the spacing. All frames count, not
  only the planes shown.
- **One piece that can be printed**: thin parts are thickened a little, dust is left out, hollows
  nobody can see are filled, and a floor with round supports holds what would float.
- **A dialog with a preview** ("File > Save for 3D Printing…"), because size, smoothness and
  what becomes solid can't be judged from numbers. It uses coarse cells, about 110 along the
  longest side, and works beside the window.
- **STL, 3MF and 3MF with colours.** STL knows only the shape. A colour comes from the film at that
  place and moment, or from up to two layers beside it if an outline breaks there.
- **A full block is refused**, with the reason. If the frames weren't cut out and "Show" is off, the
  dialog starts with "What moves".
- No new library: OpenCV and VTK are already there. The preview is drawn without the graphics card.

## What isn't possible

- An outline only: a face has no depth in time, so a print shows silhouettes. The film's colours
  carry the rest.
- Only filled volumes. The other kinds are surfaces with pictures on them.
- Cells smaller than the memory allows (about 70 million); the dialog says which size it takes.

## Steps

1. `export/print_solid.py`. **Verify:** each edge in exactly two triangles that run in opposite
   directions; volume of a rod; supports make one piece; mirrored with "Invert time".
2. `export/print_file.py`. **Verify:** read back; 3MF against the schemas of the 3MF Consortium.
3. `export/print_picture.py`, `ui/print_preview.py`, `ui/print_dialog.py`, the menu. **Verify:** the
   last wish wins, closing ends the work, dragging, wheel, keys.
4. The same volume in the app and as a body, side by side.

## What came out

A dancer from *Design for Dreaming* (95 frames, cut out with the AI outline) becomes a flowing
sculpture that stands exactly as in the 3D view, with "Invert time" as well. 120 mm at 0.6 mm takes
between one and two seconds (500 000 triangles); 250 mm at 0.54 mm took nine seconds and about 2 GB
of memory. The 3MF files with colours are valid by the consortium's core and materials schemas
(their materials schema has a type that doesn't exist, which was corrected for the check).

Not checked: a real print, printing services, slicers. Outlines that jump from frame to frame make
rough surfaces; "Smooth over" helps, better outlines help more.
