# 025: Settings you keep: undo, presets, sessions, recent files

## Why

A good volume comes from small changes: the borders, the slit, the stretch of film. There is no
way back to the setting before, no way to use the same settings tomorrow or on another film, and
no file that brings back an afternoon of work. The next step (many films, one setting) needs
settings that can be written down as well.

Reading the code for this showed a mistake: dragging the circle of a Cylinder or the centre of
the Rings changes the picture but not the numbers beside it. The next change of any number there
puts the circle back.

## Decisions

- **One description of all settings** (`models/recipe.py`): a plain dictionary with the settings
  of every mode, the marked stretch and the size of the film they were made for. Undo, presets,
  sessions, `metadata.json` and later the batch all use this one form.
- **On another film, places follow the size of the frame**: borders, centres, slits, drawn lines
  and the smallest area of an outline. Widths of slits stay in pixels, because they decide how
  long the picture gets: one column per frame is one column per frame in every film.
- What is unknown, of the wrong kind or outside the frame is left out or brought inside. A file
  that somebody edited can't break the app.
- **Undo is for settings**, one step per change that the user would call one: a drag is one step,
  and so is typing a number. A new film begins a new history. In the Lab ⌘Z belongs to the Lab.
- **Presets belong to a mode** and leave the marked stretch alone. Some are built in, with places
  as parts of the frame, so that they fit every film. The user's own lie beside the settings file.
- **A session** (`.kinovolume`) is a list, not a copy: the film, the settings, the results, the
  Lab project. Paths are kept twice, whole and seen from the file, so that a folder with all of
  it can move. Saving a session saves the results in it.
- Without a session file nothing is lost either: the last state is remembered when the window
  closes and offered at the next start. No question about it.
- The empty window becomes a place to start: open a film, go on, recent films and sessions.

## Steps

1. `models/recipe.py`: `take`, `clean`, `fit`, `put`, `changes`, from old `metadata.json`.
   **Verify:** taking and putting back changes nothing; 320 × 180 to 640 × 360 doubles places and
   leaves widths; nonsense is dropped; borders never leave less than 10 px.
2. Every panel shows the state (`show_settings`), without announcing a change.
   **Verify:** for each mode, put, show, and read again gives the same settings.
3. The two drags reach the numbers. **Verify:** drag, change the radius, the centre stays.
4. `models/settings_history.py` and the Edit menu. **Verify:** a drag is one step; undo across a
   change of mode shows that mode; ⌘Z in the Lab does what it did.
5. `models/presets.py` and a button in the Mode box. **Verify:** each built-in preset generates
   on a wide and on a tall film; own ones survive a restart and a damaged file.
6. `models/session_file.py`, the File menu, recent files, the start page, dropping a file on the
   window. **Verify:** save, close, open: film, settings, frame, results and view are back; a
   moved folder still opens; a missing film is asked for and can be skipped.
7. "Use Its Settings" for a result. **Verify:** also for results from before this plan.

## Do not

- Don't ask about unsaved settings when no session file is open.
- Don't put the output folder or "Unsaved results" into presets: they belong to the computer.
- Don't change what any setting does.
