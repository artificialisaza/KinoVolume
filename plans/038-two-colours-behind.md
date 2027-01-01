# 038: A background that goes from one colour to another

## Why

From the user's list: "Backgrounds with gradients, soft shadows, depth of field", with the note
"Not sure about this one". So only the part that costs nothing: a gradient to choose, with the
background as before for everybody who doesn't.

## Decisions

- **A name says it all**: `#rrggbb-#rrggbb`, from the top to the bottom, where so far there was one
  colour, "clear" or nothing. So looks, results and sessions keep it without a new format. An older
  version that finds such a look keeps its own background and uses the rest.
- **One place** (`export/backdrop.py`) reads it, draws it and says whether it's light. The picture
  of the sound takes its darker colours if the middle of the two is light.
- **It goes wherever the view goes**: pictures, videos, comparison sheets, Blender. In a sheet and
  in Blender it runs over the height of the picture, as on screen, whatever the camera does. Blender
  mixes colours as light, so its ramp has 17 stops that follow the numbers on screen.
- **Two ready-made ones and "Two colours…"**. The colours are seen behind the volume while the
  question is open; Cancel brings back what was there.
- **Only for the 3D view.** A flat picture has nothing behind it but its margin.

## Left out

- **Soft shadows**: planes of film are lit from nowhere, and a shadow under hundreds of see-through
  planes needs a floor and light that would change the colours of the film. "What does this pixel
  look like?" must keep one answer. Blender is the place to try a floor and a lamp.
- **Depth of field**: blurs frames by their distance, which is what the volume wants to show.
  Blender's camera has it as a setting.

## Checked

- Drawn and looked at: the dark, the light and an own gradient behind the example film. No steps are
  visible; VTK scatters the last digit.
- The same picture from the app and from Blender 4.4 differs by under 6 of 255 at the side, on every
  height (`tests/test_blender_scene.py`).
- Backgrounds with one colour are as before; no expected value of an older test was touched.
