# 036: Subtitles, speech and music, as extras

## Why

From the user's list: "Subtitle import as a track; speech and music tracks", with the note
"interesting as an extra and not as default".

## Decisions

- **Only when asked.** Subtitles come from a file. Speech and music are looked for from one window,
  which says first what is fetched, from where and how large it is.
- **What a program finds is a proposal.** The sections are paler, remember how sure the program was,
  and count as yours after "It's right" or any change. Tables, charts and packages say how many
  nobody has checked. A new search replaces only what is unchecked.
- **Checking has to be quick**, or nobody does it: "It's right" and "Delete" go on to the next one,
  the crosshair goes to its beginning, and Space plays it.
- **The film can be heard.** The Lab was silent, so nobody could judge a section of speech. A small
  loudspeaker below the picture, off at first, in the Lab and in Mask Selection.
- **YAMNet** (Apache-2.0, 16 MB) through ONNX Runtime, which the app has already. The file is pinned
  by its checksum. Everything happens on the computer.
- **Subtitles are text, not words of a codebook**: each line is a section with its text as label, on
  a track that charts of topics leave out, because hundreds of topics would bury the others.
- Subtitles hardly ever fit the copy that somebody has, so the window moves them ("First one here")
  and stretches them for another speed, and a click shows the frame.

## What isn't possible

- Singing and speech under music are often missed; some effects are taken for either.
- Who speaks, and what is said: not without much larger models.
- Projects saved now can't be opened by older versions of the app.

## Steps

1. Origin and confidence of sections, `VERSION` 2. **Verify:** old projects open; a new search keeps
   what was checked.
2. Subtitles. **Verify:** real files with overlaps, HTML and odd encodings; another speed; lines
   outside the film are named.
3. Speech and music. **Verify:** pieces give the same as one pass; compared with captions of two films.
4. Downloads that can be cancelled and are checked, also for the cut-out models. **Verify:** broken,
   missing, wrong and stalled ones leave nothing behind.
5. Hearing the film. **Verify:** measured with the real player: under 0.1 s apart at 0.5, 1 and 2
   times the speed; a silent film says so.

## What came out

Compared second by second with captions that a computer made for the same films, which have mistakes
of their own: in *Design for Dreaming* 39 % of the captioned time was found and 76 % of what was
found has a caption; in *Night of the Living Dead* 60 % and 37 %. The first is sung for the most part,
the second has a music track under everything. Ten minutes of film take about two seconds.

On the way: the packaged app read all fonts at the first chart after every start and froze for about
14 seconds. It keeps the list now. The download of a cut-out model could fail in the packaged app,
and "Cancel" ended it by force; both work now.
