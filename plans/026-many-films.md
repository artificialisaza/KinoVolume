# 026: Many films, one setting: a queue and comparison sheets

## Why

Comparing films needs the same volume of each of them. Today that means opening every film,
setting the marks, pressing Generate, waiting, and doing it again; nothing can be prepared while
a volume is made, and putting the results side by side needs another program.

## Decisions

- **A job carries everything it needs**: the film, the settings and the stretch, in its own
  `ProjectState`. While it runs, nothing of it is read from the window. The user can go on
  working, open other films or change settings.
- **One job at a time.** Two would compete for memory and the disk. "Generate" goes first: the
  queue waits until it's done, and "Generate" while a job runs puts the settings next in line.
- **The queue never asks.** Nobody may be there at night. A job that can't be done (film gone, no
  room on the disk, no lines drawn) is marked with the reason, and the next one starts. What is
  doubtful is said in the dialog, before anything starts.
- Results of the queue go to the Results list and wait there like all others. They don't take
  over the view.
- **Same settings on another film**: places follow the size of the frame, widths of slits don't
  (`recipe.fit`, plan 025).
- **Which part of each film**: the whole, the same time (from 1:20 to 1:32), the same part (the
  second quarter), or stretches from the Lab: each section, or every stretch of one topic.
- **How many frames**: every n-th as now, or "at most N of each film", so that a short and a
  feature film give volumes of about the same length. The skip is a whole number, so the count
  isn't exact; the dialog says what comes out.
- **A comparison sheet** is one picture: the results with name, stretch and sampling, and a line
  that says how it was made. Pictures with time along them can share **one scale of time** (a
  second is as long in every film) or be **stretched to the same length** (parts of the film are
  compared). Others stand in a grid. 3D results as volumes, all seen from the same place,
  come with plan 028, which has looks.
- A sheet can be made of any results in the list, not only from one queue.

## Steps

1. `models/job.py`: a job and how to plan jobs for films, stretches and settings, without Qt
   widgets. **Verify:** sizes, frame rates and lengths; skips; nonsense refused.
2. `processing/estimates.py`: memory and disk, taken out of `GeneratePanel`, for both.
   **Verify:** the same warnings as before.
3. `processing/generation_queue.py`. **Verify:** order; a failed job doesn't stop the rest;
   cancel one, cancel all; no folder is left behind; closing during a job; the window's state
   changes nothing.
4. The window: "Add to Queue" and "Many Films…" under Generate, the list of the queue beside
   Results. **Verify:** change settings and film while a job runs: its result and metadata say
   what it was started with.
5. `ui/batch_dialog.py`. **Verify:** films of other sizes and rates; a film that can't be opened;
   sections and topics from the Lab.
6. `export/comparison_sheet.py` and `ui/sheet_dialog.py`: PNG, TIFF and PDF. **Verify:** one
   scale of time is exact to a pixel; long names are shortened; 1, 2, 7 and 40 results; light and
   dark; no half file after cancelling.

## What came out

- Time runs from left to right on every sheet, tested in every mode with a film whose colours say
  when and where. No picture had to be changed.
- **Found on the way:** a picture with more than 178 million pixels (a whole feature film, every
  frame) was made but could never be opened again, because Pillow takes it for an attack. Fixed in
  `main.py`.

## Do not

- Don't run jobs at the same time.
- Don't average or "normalise" pictures: a sheet shows results as they are.
- Don't hide that something was scaled: the sheet says it.

## Added later

- "From the Lab" also offers every shot of a film, one volume for each. A shot of one frame is
  said in the list and left out.
- A film whose file the Lab couldn't find ended the dialog with an error; now the list says so.
