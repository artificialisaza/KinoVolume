# 035: What a film sounds like, as an extra

## Why

The user wondered "how to visualize the sound of films, not only loudness but also pitch", where it
would be, and how it would meet the cube. And: "if we add sound visualizations that should be extra
and not by default".

## Decisions

- **Off until asked for**, in both places. Nothing is read from the sound before that, and nothing on
  screen changes.
- **Sound lies beside the cube, along the same line of time.** It isn't mixed into the pictures,
  because then nobody could tell which is which. A moment's sound is beside its frame, so the two can
  be read together, and the line of the scan crosses both.
- **Two pictures.** *Tones*: one row per semitone, the usual picture of music and voices, where pitch
  is a height. *Loudness*: a wave as wide as it is loud, coloured by how low or high the sound is.
  Together they answer "how loud" and "how high".
- **One link back to the cube**: "Fade quiet", for filled volumes. Loud moments stay solid.
- **In the Lab it's a measurement**: loudness, pitch and brightness of the sound for each frame, with
  a page about formula and limits each, usable wherever brightness or movement is.
- Loudness follows ITU-R BS.1770 over 0.4 s. Pitch is the wave that repeats best (normalised
  autocorrelation), blank where nothing repeats clearly. No new library.

## What isn't possible

- Pitch follows one voice; with several at once it jumps or is blank.
- Loudness is that of the file: transfers and video sites set their own level.
- The surface isn't in GLB, OBJ, Blender or prints, and videos have no sound track.
- Spin or scan following the loudness, the older idea, was left out: it would hide what it shows.

## Steps

1. `lab/sound.py`, `processing/sound_reader.py`. **Verify:** tones with known pitch and level; the
   standard's test values; a beep is at the frame where it was put.
2. The Lab: timeline, "Curves", charts, tables, volumes, package. **Verify:** nothing about sound is
   there before; averages appear where other measures do.
3. The 3D view: `sound_picture`, `sound_wall`, `sound_loader`, `volume_sound`, panel, look, scan line.
   **Verify:** a beep between two frames lies beside exactly these planes, also in a hollow volume and
   with time inverted; every place, both backgrounds, all kinds of volume and a bent line were looked
   at with a real film.

## What came out

In the 20 seconds of *Design for Dreaming* that were looked at, the phrases of the music are bulges
of the wave and the short pauses between them are waists, beside the frames they belong to. Loud music hardly changes under "Fade quiet"; it works best with
speech and pauses.
