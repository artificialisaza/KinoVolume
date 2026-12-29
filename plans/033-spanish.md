# 033: Spanish interface

## Why

"First-run guide with a small example film; Spanish interface. Both things seem perfect."

## Decisions

- **The app starts in the language of the computer** if it has it, else in English (*changed by
  [039](039-settings.md): always in English until another one is chosen*). Help →
  "Language · Idioma" changes it. That works from the next start, because many texts are made while
  the app loads.
- **English stays in the code**, as `tr("Save…")`. A language is one file,
  `resources/language/es.json`, with one text per line. A third language needs that file, its guides
  and one line in `utils/language.py`.
- **A text is either shown or a name.** Modes, looks, columns and such are used by the program and
  stay English inside, in projects and in files. They're translated only where they're shown: with
  `tr(name)`, or in a `Choice` (`ui/widgets/choice.py`), a list that shows translations and speaks
  English.
- **Files stay readable for programs everywhere.** File names, column names and stored values are the
  same in every language. What people read is translated: "Read me.txt", the codebook, the
  explanations of the columns, the titles in charts.
- **Numbers in texts and tables keep the decimal point**, as in the CSV files. Boxes to type in
  follow the computer.
- **The guides are translated by hand**, with pictures of the Spanish app and Spanish words in the
  example project.

## Words

Those of film studies in Latin America: plano, corte, fotograma, tramo, sección, marca, palabra, pista.
"Slit-scan" and "Slit-tear" stay. ASL is "DMP (ASL)", so that it's found in the literature.

## What it brought to light

- **Four mix-ups of a shown text and a name**, found by running all tests in Spanish: they changed
  charts, the package of a project, the picture sheet and lists. Fixed.
- **The sidebar was cut off at its right edge**, by 22 pixels in English too. It now takes the width
  of what is in it.
- **An empty gap around the settings** of every mode except Cuboid. Qt asks *all* pages of a stack how
  high they want to be. Fixed.
- **The Lab didn't fit in a small notebook window.** "Undo" and "Redo" became arrows, long names end
  in "…", lists give way first, and the buttons under the 3D volume always have their room.

## Checks

- `scripts/check_language.py es`: texts without a translation, translations nothing uses, and places
  for values that differ. All three must be 0.
- `tests/test_language.py`: no text on screen was forgotten (in a made-up language that puts every
  text in brackets), choosing, what stays English in files.
- `tests/test_fits.py`: opens each mode with each of its settings, and all pages of the Lab, in
  1280 × 860, and measures every text. In both languages.
- `tests/lab_ui/test_guide.py`: each “name” in a Spanish guide is written like that in the app, and
  both guides have the same parts.
- `KINOVOLUME_LANGUAGE=es pytest` runs all tests in Spanish. Those that compare English wording fail;
  what else fails is a mix-up. At the end it lists the texts without a translation.

## Limits

- No second person has read the Spanish.
- Messages of the system and of libraries (some causes of errors) stay in English.
- Languages that are written from right to left or have more than two plural forms need more work.
