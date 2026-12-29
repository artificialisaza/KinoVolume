"""What each measure means, how it is calculated, and when it misleads.

One page for everything that has a number in the Lab.  A test checks that no measure,
statistic or chart is without one.  When a formula changes, so does its page.
"""

from dataclasses import dataclass

from config import APP_VERSION

# The same as in CITATION.cff, which the built app doesn't have; a test compares them
CITATION = (f"Isaza-Giraldo, A. (2026). KinoVolume (version {APP_VERSION}) [Computer software]. "
            "i2ADS. https://isaza.xyz")

_HASLER = ("Hasler, D. and Süsstrunk, S. (2003). Measuring colourfulness in natural images. "
           "Proc. SPIE 5007, 87–95. https://doi.org/10.1117/12.477378")
_FARNEBACK = ("Farnebäck, G. (2003). Two-frame motion estimation based on polynomial expansion. "
              "Image Analysis, LNCS 2749, 363–370. https://doi.org/10.1007/3-540-45103-X_50")
_CANNY = ("Canny, J. (1986). A computational approach to edge detection. IEEE Transactions on "
          "Pattern Analysis and Machine Intelligence 8(6), 679–698. "
          "https://doi.org/10.1109/TPAMI.1986.4767851")
_SALT = ("Salt, B. (1974). Statistical style analysis of motion pictures. Film Quarterly 28(1), "
         "13–22. https://doi.org/10.2307/1211438")
_SMALL = ("Pictures are first made 320 pixels wide, so that films of different sizes can be "
          "compared. ")
_EDIT = "Transfers, restorations and tinting change it: compare films from similar sources."


@dataclass(frozen=True)
class Page:
    title: str
    meaning: str
    formula: str
    misleads: str
    reference: str = ""

    def text(self):
        parts = [self.title.upper(), self.meaning, f"How: {self.formula}",
                 f"Careful: {self.misleads}"]
        return "\n".join(parts + ([f"Source: {self.reference}"] if self.reference else []))


#: Heading -> name -> page
SECTIONS = {
    "Shots": {
        "shots": Page(
            "Finding cuts",
            "The first frame of each new shot. A dot or list of cuts is a proposal: what you "
            "correct is never changed by looking again.",
            "Two neighbouring frames are made equally bright and subtracted. The average "
            "difference of a pixel (0 to 1), plus a quarter of the difference in brightness, is "
            "the change. A cut changes at least 3 times as much as the 2 frames on each side, "
            "and at least 0.05; “Fewer cuts” and “More cuts” move both limits. Flashes of one or "
            "two frames are left out. Frames that only show the one before again, as in silent "
            "films converted to 25 pictures per second, are passed over; next to them 2.4 times "
            "is enough if the change is also 1.4 times that of each frame beside it. If one or "
            "two frames at a cut mix both shots, their changes count together when the change "
            "across them is at least 0.95 of their sum, or 0.9 if it is twice what a cut needs. "
            "A fade is a stretch with brightness and contrast below 0.06. The certainty is "
            "r / (r + 3), where r is how many times more it changed.",
            "Dissolves, wipes and fades to white are not found: add them by hand. Fast camera "
            "moves, explosions and damaged film can look like cuts. Shots under 4 frames are "
            "missed. Check the cuts before you publish numbers about them."),
        "duration_s": Page(
            "Length of a shot or section",
            "How long it is on the screen, in seconds.",
            "(end − start) / frame rate, where end is the first frame that no longer belongs to "
            "it. Lengths read from a volume can be off by the distance between its layers; that "
            "is the number after ±.",
            "Silent films were shown at different speeds. The seconds are those of this file, "
            "not of a screening in 1920."),
        "asl": Page(
            "Average shot length (ASL)",
            "The usual number for the pace of editing.",
            "The sum of the lengths / the number of shots. Shots that the section cuts off, or "
            "whose beginning or end was not analysed, do not count.",
            "A few very long shots raise it a lot, so most shots of a film are shorter than its "
            "ASL. Give the median too. Credits and leaders count unless you leave them out.",
            _SALT),
        "msl": Page(
            "Median shot length (MSL)",
            "Half of the shots are shorter, half are longer.",
            "The middle one of the lengths in order; with an even number, the average of the two "
            "in the middle.",
            "It does not notice how long the longest shots are. Two films with the same median "
            "can feel very different."),
        "sd": Page(
            "Standard deviation of the lengths",
            "How far shot lengths typically lie from their average, in seconds.",
            "The root of the average squared distance from the ASL, over all shots (divided by "
            "n, not by n − 1, because these are all the shots there are).",
            "Lengths are rarely spread evenly around their average, so “average ± deviation” "
            "does not hold two thirds of them, as it would for a bell curve."),
        "variation": Page(
            "Variation of the lengths",
            "How irregular the editing is, whatever its pace: 0 is as regular as a clock.",
            "Standard deviation / ASL.",
            "One very long shot can double it. Look at the chart of lengths beside it."),
        "spread": Page(
            "Shortest, longest and range",
            "The two extremes, and the seconds between them.",
            "Longest − shortest.",
            "It depends on two shots only, and grows with the number of shots. One missed cut "
            "changes it."),
        "quartiles": Page(
            "Quartiles",
            "A quarter of the shots is shorter than the first, a quarter longer than the third.",
            "The lengths in order at 25% and 75%, with values in between interpolated linearly, "
            "as R (type 7) and NumPy do.",
            "Spreadsheets have several other rules, which give slightly different values for "
            "few shots."),
        "per_minute": Page(
            "Shots per minute",
            "The pace as a rate. It is another way to write the ASL.",
            "60 × number of shots / their seconds together.",
            "In a short section one shot more or less changes it a lot."),
        "moving_average": Page(
            "Moving average",
            "The pace around each shot, without the jumps from one shot to the next.",
            "The average length of an odd number of neighbouring shots; fewer at both ends.",
            "The window is a number of shots, not of seconds. A large one hides short sequences, "
            "a small one shows chance."),
        "trend": Page(
            "Trend",
            "The large movement of the pace, as in the graphs of Cinemetrics.",
            "The polynomial that comes closest to the lengths (least squares), at the middle of "
            "each shot. R² says which part of the differences between shots it explains, "
            "from 0 to 1.",
            "A curve can be drawn through anything. With an R² near 0 it says little about the "
            "film. At both ends it swings: do not read those."),
    },
    "Light and colour of each frame": {
        "brightness": Page(
            "Brightness",
            "How light the picture is on average: 0 is black, 1 is white.",
            _SMALL + "The average of 0.2126 R + 0.7152 G + 0.0722 B (ITU-R BT.709), with R, G "
            "and B from 0 to 1 as they are in the file.",
            "It follows the values in the file, not light on a screen. Black bars darken it. "
            + _EDIT),
        "contrast": Page(
            "Contrast",
            "How much light and dark parts of one picture differ.",
            "The standard deviation of the brightness of its pixels, from 0 to 0.5.",
            "It does not know where the light and dark parts are: a chessboard and a horizon can "
            "have the same contrast. Black bars raise it."),
        "lightness": Page(
            "Lightness (L*)",
            "Brightness in steps that look equal to the eye: 0 is black, 100 is white.",
            "The average L* of the pixels in CIELAB, from sRGB with white point D65.",
            "The eye also adapts to a dark cinema and to the shot before; this does not. "
            + _EDIT),
        "green_red": Page(
            "Green to red (a*)",
            "Below 0 the picture is greenish, above 0 reddish.",
            "The average a* of the pixels in CIELAB, from sRGB with white point D65.",
            "Red and green parts of one picture cancel each other: 0 can be grey or both. Look "
            "at the colourfulness too. " + _EDIT),
        "blue_yellow": Page(
            "Blue to yellow (b*)",
            "Below 0 the picture is bluish, above 0 yellowish.",
            "The average b* of the pixels in CIELAB, from sRGB with white point D65.",
            "Blue and yellow parts of one picture cancel each other. Faded prints turn yellow or "
            "magenta. " + _EDIT),
        "colorfulness": Page(
            "Colourfulness (M)",
            "How vivid the colours are: 0 is grey, above 80 very vivid.",
            "With rg = R − G and yb = (R + G) / 2 − B, from 0 to 255: the root of the sum of "
            "their variances + 0.3 × the root of the sum of their squared averages.",
            "It was fitted to what people said about photographs, not films. A tinted "
            "black-and-white film counts as colourful.",
            _HASLER),
        "edges": Page(
            "Edges",
            "How much of the picture is a sharp edge: detail, texture, writing.",
            _SMALL + "The share of pixels that Canny's method marks, with the limits 100 and 200.",
            "Film grain and compression make edges, soft focus and motion blur take them away. A "
            "sharper copy of the same film has more.",
            _CANNY),
    },
    "Change from frame to frame": {
        "change_brightness": Page(
            "Change of brightness",
            "How much light changes at each place in the picture.",
            "The average, over all pixels, of the difference in brightness from the frame "
            "before (0 to 1).",
            "Flicker and grain count as change. At a cut there is no value, because two shots "
            "are compared. Films with more frames per second change less each time."),
        "change_saturation": Page(
            "Change of saturation",
            "How much the strength of the colours changes at each place.",
            "The average difference in saturation (HSV) from the frame before, multiplied by the "
            "brighter value of the two, so that dark pixels count less.",
            "Compression changes colours in blocks. At a cut there is no value. Films with more "
            "frames per second change less each time."),
        "change_hue": Page(
            "Change of hue",
            "How much the kind of colour changes at each place.",
            "The average distance around the colour wheel from the frame before, as a part of "
            "half the wheel, multiplied by the lower saturation and the higher value of the two.",
            "In grey and dark parts hue means nothing, so they hardly count; a grey film has "
            "values near 0 whatever happens in it. At a cut there is no value."),
        "motion": Page(
            "Movement",
            "The average speed in the picture, in % of its width per second.",
            _SMALL + "Farnebäck's optical flow finds where each part of a frame came from; the "
            "average length of these arrows × frame rate / width.",
            "It is speed in the picture, not in the world. A pan moves everything and counts as "
            "much as a running crowd. Even surfaces show no movement; very fast ones are missed. "
            "At a cut there is no value.",
            _FARNEBACK),
    },
    "Pictures of a section": {
        "stills": Page(
            "Still of a shot or section",
            "One frame that stands for the whole.",
            "The middle one is frame start + (length − 1) / 2, rounded down; the others are the "
            "first and the last frame of the section.",
            "The middle of a shot is not always its most typical moment. In a fade or dissolve "
            "the first and last frames show two pictures or none."),
        "average": Page(
            "Average picture",
            "All frames laid over each other. What stays in place is sharp, what moves is a "
            "veil: the composition, light and colour that remain.",
            "The average of the values in the file, for each point and each of red, green and "
            "blue. On screen up to 48 frames at equal distances are used, for a file up to 1500 "
            "(300 on a sheet).",
            "Over many shots nearly everything becomes a grey-brown mist: compare films by the "
            "differences between their mists. White titles remain visible for a long time. "
            "Because the file's values aren't amounts of light, it is a little darker than a "
            "photograph with a long exposure."),
        "brightest": Page(
            "Brightest of each place",
            "Everything that was bright at some time: lights, flames and white clothes draw "
            "their path.",
            "The highest value of each point in each of red, green and blue, of the same frames "
            "as the average.",
            "One white frame, a flash or a scratch is enough to make it white. A colour can be "
            "put together from different moments."),
        "difference": Page(
            "Difference between the first and the last frame",
            "What is not the same at the end as at the beginning. Black is what is equal.",
            "|last − first| for each point and each of red, green and blue.",
            "If the camera moves, everything is different. Something that goes and comes back "
            "leaves nothing. What was there first and what came later look alike."),
        "movement": Page(
            "Where it moves",
            "How much each place changes on average from one moment to the next, as colours over "
            "a dark still.",
            "Pictures of at most 480 pixels, slightly softened, 1/12 s apart, are made equally "
            "bright (at most ×1.25) and subtracted; the largest difference in red, green or blue "
            "counts. Twice the usual difference, at most 8 of 255, is taken off as grain. The "
            "average of all pairs / 255 is the number: 1 would be a change from black to white "
            "each time. On screen up to 24 pairs are used, for a file up to 750. Pairs across a "
            "cut are left out. The end of the common scale is a round number that covers at "
            "least four in five sections; the others go beyond it. Below 30 % of the scale the "
            "still shows through.",
            "It shows change, not speed: a dark coat before a dark wall can run without a trace, "
            "a flickering lamp does not move. A moving camera lights up every edge. Dissolves "
            "count as movement."),
        "movement_steady": Page(
            "Where it moves, without the camera",
            "The same after turning, shifting and enlarging one picture so that it lies on the "
            "other.",
            "About 200 corners are followed from one picture to the other, and the shift, turn "
            "and size that fits most of them is taken back. Then as for the movement. Pairs for "
            "which none is found are left out.",
            "A camera that goes forward or to the side moves near things more than far ones; "
            "that part remains. If a person fills the picture, the person can be taken for the "
            "background. A picture without clear corners gives nothing."),
        "hue": Page(
            "Hue of the average colour",
            "For putting sections in the order of the rainbow: 0° is red, 90° yellow, 180° green, "
            "270° blue.",
            "The angle of the averages of a* and b* (CIELAB) of all frames: atan2(b*, a*). If the "
            "distance from grey is below 3 there is no hue, and the section comes last.",
            "The average of a blue sky and yellow corn is grey: one number cannot tell both. "
            "Red is at both ends of the order. " + _EDIT),
    },
    "What you measure by hand": {
        "time_span": Page(
            "Time span",
            "How long something lasts.",
            "(end − start) / frame rate; ± is the distance between the layers it was read from.",
            "Where something begins is your decision. Write it in the note, so that others can "
            "decide the same."),
        "point": Page(
            "Point",
            "The colour and brightness at one place in one frame.",
            "The average of the 3 × 3 pixels around it. Brightness as above; red, green and blue "
            "from 0 to 255.",
            "One place in one frame is easily a grain or a reflection."),
        "line": Page(
            "Line",
            "A distance and a direction in the picture.",
            "The root of Δx² + Δy² in pixels, where pixels that are not square get the width "
            "they are shown with. The angle goes counter-clockwise from the right. ± comes from "
            "half a pixel at each end.",
            "It is a length in the picture. What is twice as far away is half as long."),
        "angle": Page(
            "Angle",
            "The angle between two lines that meet, 0 to 180°.",
            "From the directions of both arms, with the shape of the pixels. ± is what half a "
            "pixel at each point can turn them; it is large for short arms.",
            "Perspective changes angles: a right angle in the world is rarely 90° in a picture."),
        "region": Page(
            "Region",
            "Brightness, contrast and colour of a rectangle in one frame.",
            "As for the whole picture, but in the full size of the film.",
            "The numbers belong to the rectangle, not to the thing in it. If the camera moves, "
            "the same rectangle shows something else a second later."),
        "box": Page(
            "Box, and region through time",
            "A rectangle that is measured in every frame of a stretch of time.",
            "Brightness, contrast and colour of each frame, then their average, lowest and "
            "highest. Activity is the average change of brightness of a pixel from the frame "
            "before.",
            "The rectangle stays where it is while people and camera move through it. A cut "
            "inside the time counts as activity."),
        "motion_slope": Page(
            "Motion slope",
            "The speed of an edge, read from its slant in a slice.",
            "Distance along the slice / time between the two points. ± comes from half a pixel "
            "and half a layer at each point.",
            "Only movement along the slice is seen: left and right in the top one, up and down in "
            "the side one. It is speed in the picture, not in the world, and the camera counts "
            "too."),
        "coverage": Page(
            "Screen time",
            "How long a word or a group applies, and which share of the film that is.",
            "The frames in any of its sections, each counted once / frame rate.",
            "It counts what was coded. If half of the film is not coded yet, the share is too "
            "low; blank cells in the matrix show where."),
        "count": Page(
            "Rate",
            "How often something happens, per minute.",
            "Number of events / minutes.",
            "In short sections one event more changes it a lot."),
        "overlap": Page(
            "Time together",
            "How long two words or groups apply at the same time.",
            "The frames in both / frame rate; also as a share of the first, of the second, and "
            "of the time of either.",
            "Two long sections overlap by chance alone. The shares of the first and of the "
            "second can be very different: say which one you mean."),
    },
    "Tables": {
        "matrix": Page(
            "Matrix",
            "One row for each shot, section or stretch of time, one column for each measure, "
            "word and group. For statistics programs.",
            "Measures: the mean, median, lowest, highest or standard deviation of the frames in "
            "the row. Words and groups: the share of the row that they cover, 0 to 1. "
            "“0 to 1” is (x − lowest) / (highest − lowest) of the column, “z” is (x − mean) / "
            "standard deviation.",
            "Blank means not known, never 0. A word is blank where its track has nothing at all "
            "in that row: nobody has coded it. Scaled numbers depend on the other rows, so they "
            "cannot be compared with those of another project."),
        "difference": Page(
            "Difference between groups",
            "What the second group has more or less than the first.",
            "Second − first; for the ASL also in % of the first.",
            "It describes these shots. It does not say whether the difference is chance, and the "
            "Lab makes no test of that."),
    },
    "Charts": {
        "shot_lengths": Page(
            "Shot lengths over time",
            "Each bar is a shot: its width is when it is seen, its height how long. A film that "
            "speeds up gets lower to the right.",
            "Bars from the shot list, with the moving average and trend described under Shots.",
            "Long shots take more room on both axes, so they look more important than their "
            "number. “Number of the shot” gives each the same width."),
        "lengths": Page(
            "How long shots are",
            "How often each length occurs, and below it a box for each film.",
            "The number of bars follows NumPy's automatic rule unless you choose it. The box "
            "holds the middle half, its line is the median; lines reach to the last shot within "
            "1.5 boxes.",
            "The number of bars changes the impression: try another one before you describe a "
            "shape. A logarithmic scale is clearer when a few shots are very long."),
        "groups": Page(
            "Groups compared",
            "A dot for each shot or section, a line at the median of each group.",
            "Shots count when they lie wholly inside a section of the group. Dots are moved "
            "sideways only to be seen.",
            "With few dots the median jumps when one is added. The axis need not begin at 0."),
        "feature": Page(
            "Measure over time",
            "One of the measures of each frame along the film, with the shots behind it.",
            "In a long film a value is the average of some neighbouring frames, at most 2000 "
            "values for a film. Measures of change have no value at a cut.",
            "Averaging hides single frames: choose a shorter stretch to see them. The axis need "
            "not begin at 0."),
        "ribbon": Page(
            "Colour ribbon",
            "The average colour of the picture from the beginning to the end.",
            "The averages of L*, a* and b* in CIELAB, for each moment or each shot, shown as "
            "sRGB.",
            "The average of a picture is duller than the colours in it: red beside green becomes "
            "grey-brown. No single pixel need have the colour that is shown."),
        "categories": Page(
            "Words over time, and their totals",
            "When each word of a track applies, and for how long altogether.",
            "The sections as they are; totals count each frame once.",
            "What is not coded looks the same as what does not occur."),
        "together": Page(
            "Words that occur together",
            "How long two words apply at the same time.",
            "The seconds in both, or their share of the time of the word in the row. The "
            "diagonal has the time of the word itself.",
            "Read rows: “sky with close-up” and “close-up with sky” have different percentages. "
            "Common words occur together by chance."),
        "amounts": Page(
            "Bars of words, labels and groups",
            "How much there is of each word, label or group, film by film or in all together.",
            "A section is a shot or a stretch of time with the word. How often: the sections; "
            "one that the ends cut off counts too. Time: the seconds with the word, each once "
            "even if two of its sections overlap. Share: that time / the time that is drawn. "
            "Mean length: only of sections that are whole. Parts of 100 %: of the sum of all "
            "words, not of the film.",
            "“How often” depends on how finely you coded: one long section or five short ones. "
            "Compare films of different length by share or per minute. No bar means “not "
            "coded”, which is not always “does not occur”."),
        "connected": Page(
            "The same words, connected",
            "Each film is a strip; bands go from a section to the one with the same name in the "
            "next film.",
            "In order: the first section with the first, the second with the second, and so on; "
            "what one film has more of has no band. Every one: each with each. Between two films "
            "that both have it, a film without it is passed by.",
            "A band says that you gave both the same name, not that the pictures are alike. "
            "“In order” does not claim that the films follow each other in the story."),
        "values": Page(
            "A measure of the same word in several films",
            "Whether the sections with a word are longer, darker, calmer … in one film than in "
            "another.",
            "A dot for each whole section, with the average of its frames, and the median of "
            "each film. Long and short sections weigh the same.",
            "Few dots prove little: read n. " + _EDIT),
        "scatter": Page(
            "Two measures against each other",
            "A dot for each shot or section, to see whether two measures go together.",
            "The averages of the matrix. The rank correlation (Spearman) is 1 if one always "
            "rises with the other, −1 if it always falls, about 0 if neither.",
            "Going together does not mean that one causes the other. Dots of several films "
            "together can show a relation that no single film has."),
        "rhythm": Page(
            "Rhythm of films of any length",
            "The pace of films or sections, laid over each other from 0 to 100% of their time.",
            "Each is divided into equal parts. The ASL of a part is its time / its shots, where "
            "a shot across a border counts in both with its share. “Relative” divides by the ASL "
            "of the whole.",
            "The same place on the axis is a different moment in each film. With few shots in a "
            "part, one long shot makes a peak."),
    },
}

#: Names that are explained on the page of another
_SAME = {"region_time": "box", "shortest": "spread", "longest": "spread", "quartile_1": "quartiles",
         "quartile_3": "quartiles", "asl_percent": "difference", "equal_parts": "rhythm",
         "rank_correlation": "scatter", "timeseries": "feature"}


def page(name):
    """The :class:`Page` of a measure, statistic, table or chart; None if there is none."""
    name = _SAME.get(name, name)
    return next((pages[name] for pages in SECTIONS.values() if name in pages), None)


def text():
    """All pages, for a file."""
    parts = []
    for heading, pages in SECTIONS.items():
        parts.append(f"{heading}\n{'=' * len(heading)}")
        parts += [entry.text() for entry in pages.values()]
    parts.append(f"To cite KinoVolume: {CITATION}")
    return "\n\n".join(parts) + "\n"
