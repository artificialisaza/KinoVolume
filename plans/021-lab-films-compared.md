# 021. Lab: the same thing in several films, connected and counted

Written 2026-12-29.

## Why

The page Films shows only groups. A word, or a label written on an observation, that is used
in two films can't be seen in both, and nothing says how the films differ in it.

## Steps

1. **`lab/topics.py`**, without Qt: a topic is a group, a word, or a label. By name, a word
   and a label that are written alike (without regard to capitals) are one topic, whatever
   kind of item has it. Totals for a film: how often, how long together (what overlaps is
   counted once), share of the film, mean length. **Verify**: overlaps, films without it.
2. **Lines for topics** on the page: all by name, groups, one track, labels only. The colour
   is that of the group or word, the same in every film.
3. **Connections**: bands from a film to the next one that has the topic: the first section
   with the first and so on, or every one with every one. A topic in focus is drawn strongly
   and the others step back.
4. **Table below**: a row for each topic, a column for each film, with one measure at a time.
   Choosing a row brings the topic into focus.
5. Words can be dropped on a film, and dragging along a film marks a stretch.

## Do not

- Don't merge words that are only similar. "Door" and "doors" stay two topics; the user
  renames one.
- A band says "same topic", never "same content". The guide says so.
