"""What is behind the small “i” buttons: each thing in a few sentences.

``part`` is a heading of the English guide; the guide in another language opens at the same
place.  A test checks that it exists, and that every “name” is one of the interface.
"""

from ui.widgets.info_button import Explanation
from utils.language import tr

EXPLANATIONS = {
    # -- setting up -------------------------------------------------------------------
    "kind": Explanation(
        tr("What to make"),
        tr("A film is a stack of pictures: width, height and time. Each kind cuts that block in "
           "another way.\n\n"
           "Volumes can be turned in 3D. Pictures are flat: time becomes one of their directions."),
        "app", "The seven kinds"),
    "cuboid_void": Explanation(
        tr("Cuboid Void"),
        tr("The border of the picture through time, as the six sides of a box. Quick and light, "
           "and it can be folded from paper.\n\n"
           "Drag the red frame on the film inwards to cut through its middle."),
        "app", "Void or fill"),
    "cuboid_fill": Explanation(
        tr("Cuboid Fill"),
        tr("Every picture of the part, one behind the other, so that you can look inside. Choose "
           "later what stays visible, for example only what moves.\n\n"
           "It needs far more room on the disk: the line above “Generate” says how much. Short "
           "parts are best to begin with."),
        "app", "Void or fill"),
    "cylinder": Explanation(
        tr("Cylinder"),
        tr("A circle of the picture through time becomes a tube. Its wall shows what crosses the "
           "circle, its ends are the first and the last picture.\n\n"
           "Drag the circle on the film, or its edge to make it larger."),
        "app", "The seven kinds"),
    "rings": Explanation(
        tr("Rings"),
        tr("Each frame becomes a ring, like those of a tree: the beginning is in the middle, the "
           "end outside. A whole film fits in one picture.\n\n"
           "“Equal-area” gives every frame the same amount of colour, so that the end doesn't "
           "outweigh the beginning."),
        "app", "The seven kinds"),
    "slice": Explanation(
        tr("Slice"),
        tr("One line of the picture, taken from every frame and set side by side. People who "
           "pass are whole, things that stand still become stripes, and cuts are straight "
           "edges.\n\n"
           "With “Orthogonal (two crossing slices)” there are two, upright and lying, and they "
           "cross each other in 3D."),
        "app", "The seven kinds"),
    "slit_scan": Explanation(
        tr("Slit-scan"),
        tr("A slanted cut through the block: while time passes, the line travels over the "
           "picture. Every place of the result shows another moment, so bodies and rooms bend."),
        "app", "The seven kinds"),
    "slit_tear": Explanation(
        tr("Slit-tear"),
        tr("Draw lines on the film. Each becomes a strip that shows what happened along it, from "
           "the first frame to the last. Good for one path, one door, one hand."),
        "app", "The seven kinds"),
    "area": Explanation(
        tr("Area"),
        tr("The part of the picture that is used: what is inside the red frame.\n\n"
           "Drag its sides and corners on the film, or type how much is left out at each side. "
           "A smaller area needs less room and is made sooner."),
        "app", "Choose a part of the film"),
    "cut_out": Explanation(
        tr("Cut something out"),
        tr("Takes the background away before the volume is made: one colour, everything without "
           "a clear outline, or everything except the main figure.\n\n"
           "Try it on one frame with “Preview Mask”. To see only what moves you don't need it: "
           "that is “Show” in the 3D view, and it can be changed at any time."),
        "app", "Cut something out"),
    "files": Explanation(
        tr("Files"),
        tr("The format and the folder of the next result. A result is kept until you decide: "
           "“Save Result” at the top keeps it, what you don't want goes to the Trash.\n\n"
           "Everything else about saving is in the settings."),
        "app", "Results are yours to keep"),

    # -- a volume ---------------------------------------------------------------------
    "look": Explanation(
        tr("How the volume looks"),
        tr("None of this changes the result, only how you see it. It is kept with the result, "
           "and it is in the pictures, videos and 3D files that you make.\n\n"
           "“Show” is the strongest one: it hides everything except, for example, what moves. A "
           "“Look” keeps all of it under a name, for other films."),
        "app", "Only what moves"),
    "time": Explanation(
        tr("The shape of time"),
        tr("The frames stand one behind the other. Here you choose how many are seen, how far "
           "apart they are, and along which line: straight, an arc, a spiral, or one that you "
           "draw.\n\n"
           "The scan follows the line, and so do the 3D files."),
        "app", "Bend time"),
    "spin": Explanation(
        tr("Spin"),
        tr("Turns the volume slowly by itself, to show it or to record it. It stops when you "
           "take it with the mouse."),
        "app", "Look at a volume"),
    "clip": Explanation(
        tr("Cut"),
        tr("Opens the volume along a plane, as with a knife, so that you see what is inside. "
           "“Axis” and “Position” say where. Nothing is lost: close it and the volume is whole "
           "again."),
        "app", "Look at a volume"),
    "scan": Explanation(
        tr("Scan"),
        tr("One frame travels through the volume, a little like in a hospital, and you see at "
           "which moment of the film you are. Drag it, or press the space bar."),
        "app", "Go through time"),
    "moves": Explanation(
        tr("Camera moves"),
        tr("A video in three steps: choose a ready-made move, or put the camera somewhere and "
           "press “Add keyframe” as often as you like; drag the points to other times; then "
           "render.\n\n"
           "Not only the camera can change from point to point, also the scan, the spacing and "
           "the opacity."),
        "app", "A video"),
    "sound": Explanation(
        tr("Sound"),
        tr("A picture of the sound beside the volume: the sound of a moment lies beside the "
           "frame of that moment.\n\n"
           "“Tones” shows everything that sounds, low tones near the volume. “Loudness” is a "
           "wave, wide where it is loud."),
        "app", "Hear the film"),
    "record": Explanation(
        tr("Record"),
        tr("Films what you do with the volume, as it happens. For a smooth film with a fixed "
           "length, use “Camera moves”."),
        "app", "A video"),

    # -- the Lab ------------------------------------------------------------------------
    "lab": Explanation(
        tr("The Lab"),
        tr("For studying films: you say what is where, and the Lab counts, compares and draws "
           "it.\n\n"
           "1. Add films.\n"
           "2. “Analyse” finds the shots and measures light and colour.\n"
           "3. Make a track and put words on shots.\n"
           "4. Look at the result in “Films” and “Charts”."),
        "lab", "In five minutes"),
    "one_film": Explanation(
        tr("One film"),
        tr("All views show the same moment: the picture, the volume, two slices through time and "
           "the timeline. Move the crosshair in one of them and the others follow.\n\n"
           "Here you correct cuts, put words on shots, and measure."),
        "lab", "The five pages"),
    "films": Explanation(
        tr("Films"),
        tr("Every film is a strip. What has the same word, label or group has the same colour, "
           "and is connected from film to film. The table below counts how often and how long."),
        "lab", "Films: the same topic from film to film"),
    "sections": Explanation(
        tr("Sections"),
        tr("Shots, words or whole films as small volumes, side by side. “Volumes of” says "
           "which, and the button beside it of which films."),
        "lab", "Sections: shots and words as small volumes"),
    "pictures": Explanation(
        tr("Pictures"),
        tr("One picture for each shot: a still, an average of all its frames, or where it moves. "
           "Sort them by any measure to see the darkest, the longest, the most restless."),
        "lab", "Pictures: every shot at a glance"),
    "charts": Explanation(
        tr("Charts"),
        tr("Your numbers and words as figures for a text or a slide. Choose what at the top left "
           "and how it looks at the side. “About this chart” says how each number is "
           "calculated, and when it misleads."),
        "lab", "Charts"),
    "tools": Explanation(
        tr("Tools"),
        tr("With “Select” you move the crosshair, and choose and change things. The others "
           "measure: take one, then click or drag in the picture or in a slice. The line beside "
           "it says how.\n\n"
           "Every measurement becomes a row in the tables. Escape brings “Select” back."),
        "lab", "Measure"),
    "stretch": Explanation(
        tr("The part that is shown"),
        tr("The timeline, the slices and the volume always show the same part of the film. "
           "“Whole film” and back again is the key W."),
        "lab", "See the part or the whole"),
    "tracks": Explanation(
        tr("Tracks and words"),
        tr("A track is a row of words of one kind, for example Themes or Shot scale. Choose a "
           "shot, or mark a stretch with I and O, and press the key of a word.\n\n"
           "A track holds one word at a time. For things that overlap, make another track."),
        "lab", "Words and marks"),
    "groups": Explanation(
        tr("Groups"),
        tr("A collection of sections from any films, for ideas that aren't in your words. Choose "
           "some and press G. Shift and the letter of the group puts more in."),
        "lab", "Collect the same thing from several films"),
    "details": Explanation(
        tr("Details"),
        tr("What you chose, with everything that is known about it. Here you name it, write a "
           "note, and check what a program found."),
        "lab", "The words of the Lab"),
    "tables": Explanation(
        tr("Tables"),
        tr("Everything in rows: shots, sections, measurements. Click a row to go there. What you "
           "choose here is chosen everywhere, and each table can be saved for a spreadsheet."),
        "lab", "Publish"),
    "volume_marks": Explanation(
        tr("What is drawn on the volume"),
        tr("Tracks, words, groups and measurements can be seen on the volume, each for itself. "
           "Tick what you need; the rest is only hidden, not deleted."),
        "lab", "The 3D volume"),
}
