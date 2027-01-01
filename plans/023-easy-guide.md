# 023: An easy guide to the Lab, inside the app

## Why

The Lab can do a lot and nobody can find it. The user asked for things that existed already
(bands between films, one film alone in Sections), because no text said so. "What the numbers
mean" explains formulas; nothing explains how to work.

## Steps

1. **The text**: `resources/guide/en/lab.md`. Short tasks ("Put a word on a whole sequence"),
   the few words the Lab uses, and what often goes wrong. One file, read by the app and on
   GitHub. **Verify**: every button, menu and key that the text names in “…” exists in the
   code (test), so that the guide can't become wrong without a test failing.
2. **Pictures** made by `scripts/guide_pictures.py` from the running Lab and two films in the
   public domain, with numbers that the text explains. Never drawn by hand.
3. **A window**, `ui/guide_window.py`: contents, search, text. Not modal: read and try at the
   same time. "Show me" links open the page of the Lab they speak of.
4. **Ways in**: the "?" button of the Lab (guide, numbers, keys), the Help menu, and a line in
   an empty Lab. **Verify**: tests of the three.
5. Bundled in `macos.spec`; the README links to it.

## Do not

- Don't explain every option. Tooltips do that.
- Don't promise that bands mean "same content": they mean "same topic".
