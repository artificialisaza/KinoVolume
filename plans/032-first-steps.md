# 032: First steps with an example film, a guide to the whole app, better cuts in old films

## Why

"First-run guide with a small example film. Both things seem perfect". And about the Lab: "make
sure there is an easy guide to understand the manual". The Lab has its guide (023); the rest of the
app had only the README.

## Decisions

- **A strip above the picture, not a window over it.** Ten steps. Each says what to do, draws a
  frame around the place, notices when it's done, and can do it itself ("Do It for Me"). Only one
  step is a must: the volume has to be made before the next steps can show it.
- **Never by itself.** The start page offers it, with two more lines for newcomers. It stays in the
  menu "Help".
- **The example film is history itself**: four Edison films of 1894 to 1897, 25 seconds, 2.6 MB. The
  veil dance becomes a volume that anyone understands, and the four parts give the Lab three cuts
  to find. `scripts/example_film.py` makes it.
- **A guide to the whole app** beside the one to the Lab, with pictures made by a script
  (`scripts/guide_pictures_app.py`), and with the same tests: every “name” in it exists in the code.
- **"Generate" stays in sight.** While making the pictures it turned out that the most important
  button was below the edge of the window in almost every mode. It now stands under the settings,
  which scroll above it.

## Cuts in old films (`shots/3`)

The example film showed 9 cuts instead of 3. Films shot at 16 to 20 pictures per second are filled up
to 24 or 25 by showing some twice. Beside a repeated frame every movement looks like a cut.

- Repeated frames are found and passed over.
- Cuts spread over two mixed frames count as one, not only over one.
- Beside repeats a cut needs less (2.4 times instead of 3), if it's 1.4 times higher than each frame
  near it. A movement that begins or goes on isn't.

Every cut where the old and the new version disagree was judged by eye:

| Film | Cuts before / now | Real ones | False ones |
|---|---|---|---|
| Man with a Movie Camera (from 0:00, 24 700 frames) | 312 / 297 | 10 more, 6 fewer | 19 fewer |
| Night of the Living Dead (11 minutes) | 126 / 121 | the same | 5 fewer |
| Design for Dreaming (all) | 111 / 113 | 2 more | the same |
| The example film | 9 / 3 | the same | 6 fewer |

These films were also used to choose the limits, so other films may do less well. Nine Edison films
with hardly any cuts were only looked at: *Crissie Sheridan* (a part of it is in the example film)
went from 28 to 12 and *Sandow* from 24 to 22; the others stayed the same. So flickering old prints
still need a look.

**What went wrong on the way.** The first version only left out the repeats. On Vertov that looked
good, and a limit was then loosened, together with the expected value of a test. *Night of the
Living Dead* showed that it lost 5 real cuts. The test has its old values again, and there are new
ones from the cases that failed.

A project keeps the cuts it has. "Find cuts again" uses the new method and leaves alone what was
corrected by hand.

## Steps

1. `ui/tour.py`, start page, menus. **Verify:** `tests/test_tour.py` walks the whole way, by "Do It
   for Me" and by hand.
2. `resources/guide/en/app.md` and its pictures. **Verify:** `tests/lab_ui/test_guide.py`.
3. `lab/shots.py`. **Verify:** the table above; tests that fail without each rule.

## Not checked

Nobody new to the app has tried it yet. Watching one person do the ten steps would teach more than
any test.
