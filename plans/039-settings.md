# 039: Settings for the whole app

## Why

"The software immediately starts in Spanish, I tried to find a way to change it to English but did
not find it. Make sure I can change it, I'd definitely prefer to work with the English interface.
There could be a whole settings, think what can go there!"

The app followed the language of the computer, and the only way to change it was a line in the menu
"Ayuda". Other choices were spread: some in the sidebar, some in a panel of the 3D view, some
nowhere.

## Decisions

- **English until somebody chooses.** A computer that is set to Spanish is no longer a reason.
  "Like the computer" is a choice for those who want it.
- **The language can be seen from the first page**, each by its own name, so that nobody is lost in a
  foreign one. It is in the settings and in the menu "Help", too.
- **A change opens the app again.** Many texts are made while the app loads. It asks first, in the
  new language, closes with the usual questions about what isn't saved, and brings back what was open.
- **Six pages**: General, Saving, 3D view, Video, Lab, Storage. Everything counts at once; there is
  no OK and no Cancel. Each row has a few words that say what it is good for.
- **Only what is chosen once.** Settings of a volume stay in the sidebar, where undo, presets and
  sessions know them. What is in both places (format, paper, unsaved results) shows the same; the
  format in the sidebar is for the next results, the one in the settings for each start.
- **Odd values count as not chosen**, so neither a damaged file nor one of a later version can stop
  the app.
- **"As at the Beginning"** leaves language and folders alone, and never touches films, results,
  looks or presets.
- **What the app keeps can be seen and deleted**: fetched models, analyses, the recent list. Files
  beside a project and models that come with the app aren't offered.

## New possibilities

- Begin with what was open the last time. If the app ends while it brings that back, the next start
  shows the first page instead, or it could never be opened again.
- A folder of one's own for pictures and videos. While its disk is away, they go beside the results.
- A look that new volumes begin with. Results that were open before still come back as they were.
  The usual one is called "Keep colours and shape", because that is what always happened: the next
  volume takes opacity, "Show" and the shape of time from the one before it, which helps somebody
  who tries another crop. "As at the start" takes all of it back.
- Pictures of the camera button in 4K. More isn't offered: the graphics card draws 4096 pixels with
  smooth edges, and larger steps came out the same.
- More memory for filled volumes, up to half of what the computer has.
- What "Render video" begins with, and analysing new films by itself in the Lab.

## Found on the way

- The remembered folder for results was used but not shown in the sidebar.
- Two places kept their own copy of how zooming feels; now they follow each other.

## Checked

`tests/test_preferences.py`: values, damaged files, the reset, both places in step, folders that come
and go, the language and the restart, the start with the last session, looks, 4K pictures (also with a
transparent background), videos, the Lab, and what may be deleted. The restart was also done with the
real program: English, choose Spanish, it closes, opens in Spanish with the same film. Every page was
looked at in both languages.

## Limits

- The language changes only with a restart.
- Restarting was tried from the source on a Mac; the built app uses `open -n`.
