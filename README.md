# KinoVolume

KinoVolume turns a film into a body that you can go around, cut open, study and print: the pictures
stand one behind the other, and time becomes depth.

![A dancer with long veils becomes a grey block of pictures, which rolls up into an arc and then into a snail](docs/images/readme/time-bends.gif)

*A dance, and its time bent into an arc and a snail. From films of the Edison Manufacturing Company, 1894 to 1897.*

- **Make volumes** of a shot: a full block, its outside, or a tube.
- **Make pictures of time**: slices, slit-scans, rings, or the lines that you draw.
- **See only what moves**, bend time, and send a frame through the volume.
- **Study films in the Lab**: find the shots, put words on them, measure, and compare films.
- **Take it with you**: pictures, videos, 3D files, Blender scenes, 3D prints and paper models.
- **Work with many films**: the same volume of each, side by side on one page.

It is for artists, media researchers, teachers and students. It speaks English and Spanish, and it
never changes your films.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-444444)
![License](https://img.shields.io/badge/License-GPLv3-blue.svg)
![Status](https://img.shields.io/badge/Status-Research%20Software-2D6A4F)

[Download](#download) · [First steps](#first-steps) · [What you can make](#what-you-can-make) ·
[Look at a volume](#look-at-a-volume) · [The Lab](#the-lab) · [Take it with you](#take-it-with-you) ·
[Work on the code](#work-on-the-code) · [Credits and research](#credits-and-context) ·
[Citation](#citation)

## Download

**[Download the latest version for macOS](https://github.com/artificialisaza/KinoVolume/releases/latest)**,
and put `KinoVolume.app` in your folder Applications.

> [!IMPORTANT]
> The first time, macOS may say that the app is damaged or malicious. It says so because KinoVolume is
> signed without a paid Apple Developer account, and the browser marks what it downloads. Open the app
> Terminal, and take the mark away with this line:
>
> ```bash
> xattr -cr /Applications/KinoVolume.app
> ```
>
> If your account may not change that folder, write `sudo` before it.

On Windows, KinoVolume [runs from its source](#run-it-from-the-source).

## First steps

<a href="https://vimeo.com/1204675712"><img src="https://i.vimeocdn.com/video/2173072810-95418661f49fbc7b494afd62633a7fa84d7ab8ee8898d5d33ff43029d6d87f0d-d_1280" alt="Film on Vimeo: KinoVolume, Quick Start" width="480"></a>

*A short film shows the way from a video to a volume. It was made with an earlier version, so some buttons
are in other places now.*

1. Press “Open Film…”, or drop a film on the window.
2. Choose a short part with the two red marks below the picture. 5 to 20 seconds are good to begin with.
3. Choose what to make at the left. Lines and frames on the film show where it will be cut.
4. Press “Generate”. The result opens by itself.
5. Turn it with the mouse. If you like it, press “Save Result”.

![The window of KinoVolume with numbers: the film and the seven kinds at the left, four places above, the film in the middle, the timeline below](resources/guide/pictures/window.png)

*1 the film, 2 what to make of it, 3 make it, 4 the four places, 5 the picture to cut, 6 the part that is
used, 7 play and go to the next cut. The film is the example that comes with KinoVolume.*

**No film at hand?** “First Steps with an Example Film”, in the menu “Help”, leads you in ten small
steps from a film of 1897 to a first volume and into the Lab. It shows where to press, and can do each
step for you.

**The guides** explain everything with pictures. They are also in the menu “Help”, with buttons that open
the page they talk about: [the app](resources/guide/en/app.md) and [the Lab](resources/guide/en/lab.md).
A small “i” in the window explains what is beside it.

**¿En español?** Elige *Español* abajo en la primera página, o en los ajustes: la aplicación se abre de
nuevo en español. Las guías también están en español: [la aplicación](resources/guide/es/app.md) y
[el Laboratorio](resources/guide/es/lab.md).

## What you can make

![The film and the same moment made in seven kinds: two blocks, a tube, a disc of rings, a slice, a slit-scan and a slit-tear](resources/guide/pictures/modes.png)

*A dance of 1897 and what becomes of it in all seven kinds. Edison Manufacturing Company.*

| Kind | What you get | Good for |
| --- | --- | --- |
| [Cuboid Void](docs/reference.md#cuboid-void) | The outside of the block | Going around a scene, paper models |
| [Cuboid Fill](docs/reference.md#cuboid-fill) | The block with all pictures in it | Going into a scene, seeing only what moves |
| [Cylinder](docs/reference.md#cylinder) | A circle of the picture through time | A simple form to print and fold |
| [Rings](docs/reference.md#rings) | A disc, like the rings of a tree | A whole film in one picture |
| [Slice](docs/reference.md#slice) | One line of the picture through time | Rhythm, camera moves, people who pass |
| [Slit-scan](docs/reference.md#slit-scan) | A slanted cut, where every place shows another moment | Bodies and places that bend |
| [Slit-tear](docs/reference.md#slit-tear) | The lines that you draw, through time | One detail, or one path |

Begin with a short part and a higher “Skip”, which leaves frames out. It is the quickest way to see what
each kind does.

### Made with KinoVolume

<table>
<tr>
<td width="50%"><img src="docs/images/outputs/cuvoid_void_1.jpg" alt="A long dark box that runs into the distance, with the title card of the film in front and stripes of colour along its sides"><br><em>Cuboid Void spatial projection. "Glimpse of the Garden" (1957) by Marie Menken.</em></td>
<td width="50%"><img src="docs/images/outputs/cuboid_unfold.jpg" alt="The box laid flat on a white page: a wide field of stripes, the title card and the card of the end, with flaps to glue"><br><em>Printable PDF unfold generated from the Cuboid Void mesh. "Glimpse of the Garden" (1957) by Marie Menken.</em></td>
</tr>
<tr>
<td><img src="docs/images/outputs/cuvoid_chroma.jpg" alt="A pale violet and white block full of strokes, with turquoise columns in it and ragged edges"><br><em>Cuboid Fill spatial volume extracted using Chroma Key. "STREAMSSECTIONSECTIONSSECTIONED" (1971) by Paul Sharits.</em></td>
<td><img src="docs/images/outputs/cuboid_fastAI.jpg" alt="Grey figures and faces of many people, one behind the other in a long row on black"><br><em>Volumetric figure trails isolated via Fast AI segmentation. "Battleship Potemkin" (Бронено́сец Потёмкин, 1925) by Sergey Eisenstein.</em></td>
</tr>
<tr>
<td><img src="docs/images/outputs/cuboid_slowAI.jpg" alt="Faces and bodies of a family in the evening light, cut out and layered over one another"><br><em>Dense temporal accumulation obtained through high-precision AI segmentation. "The Taste of Tea" (茶の味, 2004) by Katsuhito Ishii.</em></td>
<td><img src="docs/images/outputs/rings_2.jpg" alt="A black and white disc of fine rings, with a face in the middle"><br><em>Radial chronological projection (Rings mode) compressing the temporal duration of "Masculin Féminin" (1966) by Jean-Luc Godard.</em></td>
</tr>
<tr>
<td><img src="docs/images/outputs/cylinder.jpg" alt="A tube of dark and golden bands, with a white horse on its round front"><br><em>Cylinder made from "Elegia" (Zoltán Huszárik, 1965).</em></td>
<td><img src="docs/images/outputs/cylinder_unfold.jpg" alt="The tube laid flat on a white page: one striped sheet and its two round ends, with flaps to glue"><br><em>Printable cylinder made from "Elegia" (Zoltán Huszárik, 1965).</em></td>
</tr>
<tr>
<td><img src="docs/images/outputs/slitscan_vertical%202.jpg" alt="Upright strips of sea, trees, rocks and sky, each in the light of another hour"><br><em>Slit-scan (Vertical Sweep) visualizing progressive spatial translation into temporal duration. "Psychohydrography" (2010) by Peter Bo Rappmund.</em></td>
<td><img src="docs/images/outputs/slitscan_vertical%203.jpg" alt="The sea under an orange sky, broken into short upright strokes"><br><em>Alternate Slit-scan vertical sampling revealing architectural motion. Extracted from Peter Bo Rappmund's "Psychohydrography" (2010).</em></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/outputs/slice_horizontal.jpg" alt="A long strip: zigzag lines at the left, then red, white and dark waves"><br><em>Horizontal Slice representation mapping horizontal camera and subject motion. "Antonio das Mortes" (1969) by Glauber Rocha.</em></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/outputs/slice_vertical.jpg" alt="A long strip: rows of dark upright marks at the left, then dense red and green strokes"><br><em>Vertical Slice representation showcasing linear temporal structure through vertical sampling. "Antonio das Mortes" (1969) by Glauber Rocha.</em></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/outputs/slice_z_orthogonal.jpg" alt="Two striped slices that cross in space, with whole frames of a crowd standing between them"><br><em>Orthogonal Z Slice composite mapping planar crosses. Extracted from Glauber Rocha's "Antonio das Mortes (O Dragão da Maldade contra o Santo Guerreiro)" (1969).</em></td>
</tr>
</table>

## Look at a volume

Everything here changes only how you see a volume. You can try it on any volume you have, and nothing has
to be made again. The bar above the volume has what you do with it, and the panel at the right has how it
looks.

### Only what moves

![A solid block of a man who walks on a fence melts away until only his movement is left, then comes back](docs/images/readme/only-what-moves.gif)

“Show” chooses which parts of the pictures stay. People become ribbons, and walls disappear.

![The same block four times: everything, what stands out, what stands still, and bright parts](docs/images/readme/what-stays-visible.png)

*One volume with four choices of “Show”. Edison Manufacturing Company, 1894 to 1897.*

It compares pictures and doesn't know what a person is. Smoke, scratches and an unsteady print count as
movement, too. [More about “Show”](docs/reference.md#only-what-moves-stays-visible)

### Bend time

![Six volumes of the same dance along six lines: arc, twist, spiral staircase, snail, wave and a drawn line](resources/guide/pictures/shapes.png)

The frames don't have to stand in a straight row. “Shape” puts them along an arc, a corkscrew, a
staircase, a snail, a wave, or a line that you draw.
[More about the shapes](docs/reference.md#bending-time)

### Go through time

<table>
<tr>
<td width="50%"><img src="docs/images/readme/scan.gif" alt="An outlined frame travels to the back, and the body of a dancer grows behind it"></td>
<td width="50%"><img src="docs/images/readme/fly-through-time.gif" alt="The camera flies along the movement of a man, from the first frame to the last"></td>
</tr>
<tr>
<td>“Scan” sends one frame through the volume. Here the dance grows behind it.</td>
<td>“Camera Moves” plans a video. This is the ready-made move “Fly through time”.</td>
</tr>
</table>

*Both from films of the Edison Manufacturing Company, 1894 to 1897.*

### Hear it

![A volume with a picture of its sound on the ground beside it; lines and steps show voices and music](resources/guide/pictures/sound.png)

“Sound” puts the tones or the loudness of the film beside the volume, along the same line of time. So
you see what sounds at which moment. Videos that you make have no sound track. The film is Design for
Dreaming, 1956, William Beaudine.

## The Lab

The other places make volumes. **The Lab is for studying films**: where are the cuts, how long is somebody
on screen, which shots are alike, how do two films differ? You put your own words on moments, and the
Lab finds, counts and compares them.

**A beginning in ten minutes:** add a film, press “Analyse” to find the shots, make a track with three
words, put them on five shots, and open “Charts”.
[The guide to the Lab](resources/guide/en/lab.md#in-five-minutes) goes through it step by step, and “Show
Me Around the Lab”, in the menu “Help”, shows you the places.

The Lab has five pages. Each of them answers another kind of question.

| Page | Your question |
| --- | --- |
| [One Film](#one-film-what-happens-here) | What happens at this moment, and where is the cut? |
| [Films](#films-when-does-it-happen) | When does a topic appear, in this film and in the others? |
| [Sections](#sections-how-does-it-look-in-time) | How do all moments with this word look in time? |
| [Pictures](#pictures-which-shots-are-alike) | Which shots are alike, darkest, longest, most restless? |
| [Charts](#charts-how-much-and-how-often) | How much, how often, how fast? |

*All pictures of the Lab: Man with a Movie Camera, 1929, Dziga Vertov (ten minutes of it), and Design for
Dreaming, 1956, William Beaudine. The words on them are an example.*

### One Film: what happens here?

![The page One Film with six numbers: films and words at the left, a red car in the picture, a small volume, two striped slices, and a timeline with orange blocks named Car](docs/images/readme/lab-one-film.png)

Here you watch, correct cuts, and put words on shots.

1. The films of your project. Click one to see it.
2. Your words. Each has a colour and a key: press the key, and the shot gets the word.
3. The picture at this moment.
4. The same minute as a volume, with your words along it.
5. Two slices through time. A cut is a sharp edge, and a movement is a slanted line.
6. The timeline: the shots that were found, and below them your words.

All of them show the same moment. Click anywhere, and the others follow.

#### Its tools

![The open menu of the tools: Select, Time span, Point, Line, Angle, Region, Motion slope and Box, each with what it measures; at the right the brightness and colour of a region named Red car](docs/images/readme/lab-tools.png)

The menu above the picture has eight tools, and says what each is for. Take one, click or drag in the
picture, and the values appear at the right. The line beside the menu says what to do next.

| To measure | Take |
| --- | --- |
| How long something lasts | “Time span” |
| The colour of a place, or the light of a part | “Point”, “Region” |
| A length or an angle in the picture | “Line”, “Angle” |
| How fast something moves | “Motion slope”, drawn along a slanted line in a slice |
| A part of the picture over time | “Box” |

### Films: when does it happen?

![The page Films: two films as long strips, one above the other, with coloured bands that join the same words, and a table that counts them](docs/images/readme/lab-films.png)

Every film is a strip, from its beginning to its end. A band joins the sections that have the same word. So
you see that both films wake up at the beginning, and that the road comes late in the second one. The
table below counts how often or how long each film has a topic.

*Good for:* comparing films, versions or episodes, and finding where a topic begins.

### Sections: how does it look in time?

![The page Sections: five blocks side by side, each one a shot with the word Machine, from both films; longer shots are longer blocks](docs/images/readme/lab-sections.png)

Every moment with the same word as a small volume, from all films. All have one scale, so that a longer
block is a longer moment. Turn one, and all turn. “Play All” plays them together.

*Good for:* seeing movement and rhythm side by side, for example all entrances of one person.

### Pictures: which shots are alike?

![The page Pictures: the shots of a film as small pictures in rows, sorted by brightness, with their words on them](docs/images/readme/lab-pictures.png)

The whole film at a glance, one picture for each shot. Sort the shots by brightness, length, colour or
movement. Choose many of them, and give them a word together.

*Good for:* finding your way in a film, and putting words on many shots quickly.

A picture doesn't have to be a still. It can also hold all frames of the shot:

![The same shot of a red car four times: a still, an average where the woman is a blur, the difference of first and last frame, and a map of movement in bright colours](docs/images/readme/lab-kinds-of-pictures.png)

*Still: one frame. Average: what stays is sharp, what moves becomes a veil. Difference: what changed from
the first frame to the last. Movement: the brighter, the more it moves.*

### Charts: how much and how often?

![The page Charts: bars that count five words in two films, with the choices for the chart at the left](docs/images/readme/lab-charts.png)

Thirteen kinds of chart, each with the question that it answers. This one counts the words of both films.
Click a bar, and the Lab shows you the moments behind it. “Keep” puts a chart in your project. When you
correct a cut or a word, the chart changes, too.

*Good for:* seeing whether a film gets faster, comparing films in numbers, and figures for an article.
Charts are saved as SVG, PDF or PNG.

### A program can look first

“Find Automatically…”, in the menu “Analyse”, marks speech, music, faces, people, shot scales, animals and
vehicles. It all runs on your computer. Its marks are paler until you say that they are right.

The Lab makes mistakes, and so you should check what it finds. In five minutes of *Night of the Living
Dead*, a film that the method was adjusted on, about 97 of 100 cuts that it found were right. In one of the
fastest passages of *Man with a Movie Camera* it found only 20 of 34. [How far to trust it](docs/reference.md#the-lab-how-far-to-trust-it) has all figures.

## Take it with you

All of it is in the menu “Export”, at the top right.

| You want | Take |
| --- | --- |
| A picture of a volume | “Picture of This View” |
| A video | “Video or Camera Move…”, up to 4K, or “Record What I Do” |
| To go on in another 3D program | “3D File of This View…” (GLB or OBJ) |
| To go on in [Blender](https://www.blender.org/) | “For Blender…”, with the camera and its move |
| Something to hold | “For 3D Printing…” (STL or 3MF), or “Paper Model (PDF)…” to cut out and fold |
| Many results on one page | “Comparison Sheet…” |
| The numbers of the Lab | “Charts…”, “Tables…”, or “Everything as a Research Package…” |

A new result isn't saved until you press “Save Result”. “Results” lists all of this session, and when you
close the app, it asks about the others.

[KinoVolume in detail](docs/reference.md) has every setting, file format and limit, and says what to do
when a volume gets too large.

## Current limitations

- Shot detection finds hard cuts and fades to black. Dissolves, wipes and fades to white have to be marked by hand.
- AI segmentation depends on ONNX Runtime and downloaded model files.
- Cuboid Fill needs much room on the disk. The line above “Generate” says how much.
- Older versions of KinoVolume can't open a project of the Lab that was saved with this one.
- Signed distribution requires a valid Apple Developer identity and notarization credentials on the build machine.

## Work on the code

### Run it from the source

You need Python 3.11 or newer, macOS or Windows, and films that OpenCV can read (`.mp4`, `.avi`, `.mov`,
`.mkv`, `.webm`). The internet is needed only to install it, and when you first ask for one of the larger
networks.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python main.py
```

On Windows, activate the environment with `.venv\Scripts\activate`.

### Tests and where things are

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Begin with the [notes of the project](CLINE_MEMORY.md), which say how the parts hold together, and the
[page for people who work on the code](docs/reference.md#for-people-who-work-on-the-code), which also says
how to [build the app for macOS](docs/reference.md#build-the-app-for-macos). The pictures on this page are
made by [scripts/readme_pictures.py](scripts/readme_pictures.py),
[scripts/readme_movies.py](scripts/readme_movies.py) and the two scripts for the guides.

**Translations.** Each language is one file, [resources/language/es.json](resources/language/es.json), with one text per line; correcting a word is one edit. `python scripts/check_language.py es` says what is missing, and `KINOVOLUME_LANGUAGE=es python main.py` starts the app in that language once. File names, column names and stored values are English in every language, so that projects and tables can be shared.

## Credits and context

> **Abstract**  
> KinoVolume is research software for transforming video into spatial-temporal images, 3D exports, and printable artifacts. It supports slit-scan, orthogonal slice, cuboid, cylinder, rings, and slit-tear workflows, combining direct frame inspection with interactive 2D and 3D preview. The project is intended for artistic practice, media research, and technical experimentation around time-based image analysis and object-oriented video representation.

- **Developed by** Andrés Isaza-Giraldo, researcher at i2ADS in Porto. **Website:** https://isaza.xyz
- Parts of the codebase were developed with the aid of coding agents, especially Claude Opus 4.6.

### Interface inspiration

The interface direction and slit-scan workflow were informed by Andrew Ringler's [video-2-slit-scan](https://github.com/andrewringler/video-2-slit-scan).

### Research that shaped this project

KinoVolume draws on a body of work exploring video as a spatial and temporal object:

- **Fels, Sidney, Eric Lee, and Kenji Mase** — *Techniques for Interactive Video Cubism* (2000). One of the foundational papers on treating video as a navigable spatial volume. [https://doi.org/10.1145/354384.354535](https://doi.org/10.1145/354384.354535)
- **Ferguson, Kevin L.** — *Volumetric Cinema* (2015). A video essay exploring what it means to slice and re-spatialize cinematic time. [https://doi.org/10.16995/intransition.11331](https://doi.org/10.16995/intransition.11331)
- **Tang, Anthony, Saul Greenberg, and Sidney Fels** — *Exploring Video Streams Using Slit-Tear Visualizations* (2008). The direct inspiration for the slit-tear mode. [https://doi.org/10.1145/1385569.1385601](https://doi.org/10.1145/1385569.1385601)
- **Kitasenju Design** — *Structure of Slit-scan* (2022). A clear visual explanation of how slit-scan sampling works geometrically. [https://kitasenjudesign.com/slitscan/structure/](https://kitasenjudesign.com/slitscan/structure/)

## Citation

If you use this software in a research project, publication, artwork, or teaching context, please cite the software record in [CITATION.cff](CITATION.cff).

Suggested software citation:

```text
Isaza-Giraldo, A. (2026). KinoVolume (Version 0.1.0) [Computer software]. i2ADS. https://isaza.xyz
```

## License

This repository is released under the GNU General Public License v3.0. See [LICENSE](LICENSE).

GPL is a good fit for this project because it keeps the software open and requires redistributed modified versions to remain under the same license.

Like most GPL software, KinoVolume is distributed without warranty. Third-party dependencies keep their own licenses. So do the three small neural networks that come with the app; see [resources/models/LICENCES.txt](resources/models/LICENCES.txt).
