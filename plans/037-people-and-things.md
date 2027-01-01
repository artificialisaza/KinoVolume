# 037: Faces, shot scale, people, animals and vehicles, found by a program

## Why

From the user's list: "Optional faces, shot scale and object detection, always marked as automatic",
with the note "I don't understand this but it can be useful I guess". So it has to explain itself.

## What it is for

A person who studies films counts such things by hand: how near the camera is, how many people are
in the shot, where a car appears. A program can go through the film first and mark the places. The
person looks at them, says "It's right" or deletes them, and has a table, a chart or a wall of all
faces in minutes instead of hours.

## Decisions

- **The same window as speech and music**, renamed "Find automatically…". What is found is a
  section like any other, paler until somebody checks it (036).
- **Nobody is recognised.** Faces are counted. None is compared or kept.
- **Shot scale is one word for a shot**, from the size of the largest face or person: close-up,
  medium, long. Finer words (extreme close-up, medium close-up) need a person's judgement.
- **Two pictures of each second.** A shot has at least one unless it is under half a second. Sections
  end exactly at the cuts, and each shot is judged by itself.
- **Small models come with the app** (YuNet 0.2 MB, NanoDet 3.8 MB), so faces, shot scale and people
  work at once and without internet. Vehicles and animals need a larger one (YOLOX-S, 36 MB), which
  is fetched when somebody asks. The small one found hardly any vehicles in old films.
- What the networks saw is kept in a file, so another sensitivity costs nothing.

## What isn't possible

- Dark faces, profiles, backs, people far away and close-ups of eyes or hands are often missed.
- Only the ten animals and eight vehicles of the COCO photographs. Trams and carriages by luck.
- The networks learned from photographs of our time, and don't find all people equally well.
- What people do, feel or are is not asked, on purpose.

## Steps

1. Networks. **Verify:** each gives the boxes that its own code gives; a face is at the same place in
   pictures of any size.
2. Sections. **Verify:** ends at cuts, short gaps, single pictures, films of one frame.
3. The window, the pages, the guide. **Verify:** real windows in both languages, no text cut off.
4. Measure it. **Verify:** 120 pictures of three films, labelled by eye before looking at the results.

## What came out

In 120 pictures of *Man with a Movie Camera* (1929), *Design for Dreaming* (1956) and *Night of the
Living Dead* (1968), labelled by eye:

| What | Result |
|---|---|
| People | in 71 of the 75 pictures that had some, and in 7 of the 35 that had none |
| Number of faces | right in 59 of 75; too few in 12, too many in 4 |
| Shot scale | right in 59 of 72 |
| Vehicles | in 12 of 21 pictures; of 58 sections about 46 were right |
| Animals | of 5 sections 2 were right; in *The Private Life of a Cat* (1947) in 87 of 212 shots |

Single pictures had suggested a lower limit for animals. Over the whole films eight of ten sections
were wrong with it, so it went up from 0.65 to 0.75, checked with the film about cats: at 0.85 it
would have missed cats that anybody sees.

Ten minutes of film take about 30 seconds for faces and people and as long again for things, on a Mac
with an M chip. Without its neural part YOLOX is about five times slower.

On the way: the window cut off its last lines when a text in it grew. It grows with them now.
