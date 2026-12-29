# 022. Lab: charts of words and labels, and charts that look as you want

Written 2026-12-29.

## Why

Nine charts are about shots and measures. Of words there is only a timeline and what occurs
together: no simple bars, and labels that were written on observations appear nowhere. A chart
can be coloured, grey or dark and nothing else.

## Steps

1. **Table `topics`** (`lab/tables.py`): a row for each section of each topic of `lab.topics`,
   with the mean features. Charts are drawn from tables, so they can be drawn again from
   exported files; the package gets this table too.
2. **Three kinds** in `lab/charts.py` and `lab/figures.py`:
   - `amounts`: bars. How often, how often per minute, time, share, mean length; films or words
     as colours, beside each other, stacked or as parts of 100 %; order, number of bars, lying
     or upright, numbers on them.
   - `connected`: the picture of the page Films, for print: films as lines, topics in colour,
     bands between.
   - `values`: a measure (length, brightness, movement …) of each section of a topic, film
     beside film, with the median.
   **Verify**: numbers against hand-made ones; nothing is added up that can't be (mean lengths).
3. **Style** as fields of the spec that every kind has: palette, own colour for anything that
   has one, font, size of letters, own size in cm, thickness, place of the legend, names of the
   axes, background or none, grid, the text below, an own note. `figure.colors` says what has a
   colour. **Verify**: a chart saved before draws as before.
4. **Panel**: these fields; one style for all kept charts; a style as the usual one; copy.
5. A page in `lab/methods.py` for each kind.

## Do not

- Don't raise `VERSION`: an old spec is still read rightly, new fields have defaults.
- Don't put numbers into a spec.
- Don't stack what can't be added: mean lengths are no parts of a whole.
