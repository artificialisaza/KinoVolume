"""What each measure means, how it is calculated, and when it misleads.

One page for everything that has a number in the Lab.  A test checks that no measure,
statistic or chart is without one.  When a formula changes, so does its page.
"""

from dataclasses import dataclass

from config import APP_VERSION
from utils.language import tr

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
_LOUDNESS = ("ITU-R (2023). Recommendation BS.1770-5: Algorithms to measure audio programme "
             "loudness and true-peak audio level. https://www.itu.int/rec/R-REC-BS.1770-5-202311-I")
_MCLEOD = ("McLeod, P. and Wyvill, G. (2005). A smarter way to find pitch. Proc. International "
           "Computer Music Conference, 138–141. https://hdl.handle.net/2027/spo.bbp2372.2005.107")
_YAMNET = ("Plakal, M. and Ellis, D. (2020). YAMNet [neural network, Apache 2.0]. "
           "https://github.com/tensorflow/models/tree/master/research/audioset/yamnet")
_YUNET = ("Wu, W., Peng, H. and Yu, S. (2023). YuNet: A tiny millisecond-level face detector. "
          "Machine Intelligence Research 20, 656–665. https://doi.org/10.1007/s11633-023-1423-y. "
          "RangiLyu (2021). NanoDet-Plus [neural network, Apache 2.0]. "
          "https://github.com/RangiLyu/nanodet")
_YOLOX = ("Ge, Z., Liu, S., Wang, F., Li, Z. and Sun, J. (2021). YOLOX: Exceeding YOLO series in "
          "2021. https://arxiv.org/abs/2107.08430")
_SMALL = (tr("Pictures are first made 320 pixels wide, so that films of different sizes can be "
             "compared. "))
_EDIT = tr("Transfers, restorations and tinting change it: compare films from similar sources.")


@dataclass(frozen=True)
class Page:
    title: str
    meaning: str
    formula: str
    misleads: str
    reference: str = ""

    def text(self):
        parts = [self.title.upper(), self.meaning, tr("How: {formula}", formula=self.formula),
                 tr("Careful: {misleads}", misleads=self.misleads)]
        return "\n".join(parts + ([tr("Source: {reference}",
                                      reference=self.reference)] if self.reference else []))


#: Heading -> name -> page
SECTIONS = {
    "Shots": {
        "shots": Page(
            tr("Finding cuts"),
            tr("The first frame of each new shot. A dot or list of cuts is a proposal: what you "
               "correct is never changed by looking again."),
            tr("Two neighbouring frames are made equally bright and subtracted. The average "
               "difference of a pixel (0 to 1), plus a quarter of the difference in brightness, "
               "is the change. A cut changes at least 3 times as much as the 2 frames on each "
               "side, and at least 0.05; “Fewer cuts” and “More cuts” move both limits. Flashes "
               "of one or two frames are left out. Frames that only show the one before again, "
               "as in silent films converted to 25 pictures per second, are passed over; next to "
               "them 2.4 times is enough if the change is also 1.4 times that of each frame "
               "beside it. If one or two frames at a cut mix both shots, their changes count "
               "together when the change across them is at least 0.95 of their sum, or 0.9 if it "
               "is twice what a cut needs. A fade is a stretch with brightness and contrast "
               "below 0.06. The certainty is r / (r + 3), where r is how many times more it "
               "changed."),
            tr("Dissolves, wipes and fades to white are not found: add them by hand. Fast camera "
               "moves, explosions and damaged film can look like cuts. Shots under 4 frames are "
               "missed. Check the cuts before you publish numbers about them.")),
        "duration_s": Page(
            tr("Length of a shot or section"),
            tr("How long it is on the screen, in seconds."),
            tr("(end − start) / frame rate, where end is the first frame that no longer belongs to "
               "it. Lengths read from a volume can be off by the distance between its layers; that "
               "is the number after ±."),
            tr("Silent films were shown at different speeds. The seconds are those of this file, "
               "not of a screening in 1920.")),
        "asl": Page(
            tr("Average shot length (ASL)"),
            tr("The usual number for the pace of editing."),
            tr("The sum of the lengths / the number of shots. Shots that the section cuts off, or "
               "whose beginning or end was not analysed, do not count."),
            tr("A few very long shots raise it a lot, so most shots of a film are shorter than its "
               "ASL. Give the median too. Credits and leaders count unless you leave them out."),
            _SALT),
        "msl": Page(
            tr("Median shot length (MSL)"),
            tr("Half of the shots are shorter, half are longer."),
            tr("The middle one of the lengths in order; with an even number, the average of the "
               "two in the middle."),
            tr("It does not notice how long the longest shots are. Two films with the same median "
               "can feel very different.")),
        "sd": Page(
            tr("Standard deviation of the lengths"),
            tr("How far shot lengths typically lie from their average, in seconds."),
            tr("The root of the average squared distance from the ASL, over all shots (divided by "
               "n, not by n − 1, because these are all the shots there are)."),
            tr("Lengths are rarely spread evenly around their average, so “average ± deviation” "
               "does not hold two thirds of them, as it would for a bell curve.")),
        "variation": Page(
            tr("Variation of the lengths"),
            tr("How irregular the editing is, whatever its pace: 0 is as regular as a clock."),
            tr("Standard deviation / ASL."),
            tr("One very long shot can double it. Look at the chart of lengths beside it.")),
        "spread": Page(
            tr("Shortest, longest and range"),
            tr("The two extremes, and the seconds between them."),
            tr("Longest − shortest."),
            tr("It depends on two shots only, and grows with the number of shots. One missed cut "
               "changes it.")),
        "quartiles": Page(
            tr("Quartiles"),
            tr("A quarter of the shots is shorter than the first, a quarter longer than the "
               "third."),
            tr("The lengths in order at 25% and 75%, with values in between interpolated linearly, "
               "as R (type 7) and NumPy do."),
            tr("Spreadsheets have several other rules, which give slightly different values for "
               "few shots.")),
        "per_minute": Page(
            tr("Shots per minute"),
            tr("The pace as a rate. It is another way to write the ASL."),
            tr("60 × number of shots / their seconds together."),
            tr("In a short section one shot more or less changes it a lot.")),
        "moving_average": Page(
            tr("Moving average"),
            tr("The pace around each shot, without the jumps from one shot to the next."),
            tr("The average length of an odd number of neighbouring shots; fewer at both ends."),
            tr("The window is a number of shots, not of seconds. A large one hides short "
               "sequences, a small one shows chance.")),
        "trend": Page(
            tr("Trend"),
            tr("The large movement of the pace, as in the graphs of Cinemetrics."),
            tr("The polynomial that comes closest to the lengths (least squares), at the middle of "
               "each shot. R² says which part of the differences between shots it explains, "
               "from 0 to 1."),
            tr("A curve can be drawn through anything. With an R² near 0 it says little about the "
               "film. At both ends it swings: do not read those.")),
    },
    "Light and colour of each frame": {
        "brightness": Page(
            tr("Brightness"),
            tr("How light the picture is on average: 0 is black, 1 is white."),
            _SMALL + tr("The average of 0.2126 R + 0.7152 G + 0.0722 B (ITU-R BT.709), with R, G "
                        "and B from 0 to 1 as they are in the file."),
            tr("It follows the values in the file, not light on a screen. Black bars darken it. ")
            + _EDIT),
        "contrast": Page(
            tr("Contrast"),
            tr("How much light and dark parts of one picture differ."),
            tr("The standard deviation of the brightness of its pixels, from 0 to 0.5."),
            tr("It does not know where the light and dark parts are: a chessboard and a horizon "
               "can have the same contrast. Black bars raise it.")),
        "lightness": Page(
            tr("Lightness (L*)"),
            tr("Brightness in steps that look equal to the eye: 0 is black, 100 is white."),
            tr("The average L* of the pixels in CIELAB, from sRGB with white point D65."),
            tr("The eye also adapts to a dark cinema and to the shot before; this does not. ")
            + _EDIT),
        "green_red": Page(
            tr("Green to red (a*)"),
            tr("Below 0 the picture is greenish, above 0 reddish."),
            tr("The average a* of the pixels in CIELAB, from sRGB with white point D65."),
            tr("Red and green parts of one picture cancel each other: 0 can be grey or both. Look "
               "at the colourfulness too. ") + _EDIT),
        "blue_yellow": Page(
            tr("Blue to yellow (b*)"),
            tr("Below 0 the picture is bluish, above 0 yellowish."),
            tr("The average b* of the pixels in CIELAB, from sRGB with white point D65."),
            tr("Blue and yellow parts of one picture cancel each other. Faded prints turn yellow "
               "or magenta. ") + _EDIT),
        "colorfulness": Page(
            tr("Colourfulness (M)"),
            tr("How vivid the colours are: 0 is grey, above 80 very vivid."),
            tr("With rg = R − G and yb = (R + G) / 2 − B, from 0 to 255: the root of the sum of "
               "their variances + 0.3 × the root of the sum of their squared averages."),
            tr("It was fitted to what people said about photographs, not films. A tinted "
               "black-and-white film counts as colourful."),
            _HASLER),
        "edges": Page(
            tr("Edges"),
            tr("How much of the picture is a sharp edge: detail, texture, writing."),
            _SMALL + tr("The share of pixels that Canny's method marks, with the limits 100 and "
                        "200."),
            tr("Film grain and compression make edges, soft focus and motion blur take them "
               "away. A sharper copy of the same film has more."),
            _CANNY),
    },
    "Change from frame to frame": {
        "change_brightness": Page(
            tr("Change of brightness"),
            tr("How much light changes at each place in the picture."),
            tr("The average, over all pixels, of the difference in brightness from the frame "
               "before (0 to 1)."),
            tr("Flicker and grain count as change. At a cut there is no value, because two shots "
               "are compared. Films with more frames per second change less each time.")),
        "change_saturation": Page(
            tr("Change of saturation"),
            tr("How much the strength of the colours changes at each place."),
            tr("The average difference in saturation (HSV) from the frame before, multiplied by "
               "the brighter value of the two, so that dark pixels count less."),
            tr("Compression changes colours in blocks. At a cut there is no value. Films with more "
               "frames per second change less each time.")),
        "change_hue": Page(
            tr("Change of hue"),
            tr("How much the kind of colour changes at each place."),
            tr("The average distance around the colour wheel from the frame before, as a part of "
               "half the wheel, multiplied by the lower saturation and the higher value of the "
               "two."),
            tr("In grey and dark parts hue means nothing, so they hardly count; a grey film has "
               "values near 0 whatever happens in it. At a cut there is no value.")),
        "motion": Page(
            tr("Movement"),
            tr("The average speed in the picture, in % of its width per second."),
            _SMALL + tr("Farnebäck's optical flow finds where each part of a frame came from; "
                        "the average length of these arrows × frame rate / width."),
            tr("It is speed in the picture, not in the world. A pan moves everything and counts "
               "as much as a running crowd. Even surfaces show no movement; very fast ones are "
               "missed. At a cut there is no value."),
            _FARNEBACK),
    },
    "Sound at each frame": {
        "loudness": Page(
            tr("Loudness"),
            tr("How loud the film is at this moment, the way broadcasters measure it. 0 LUFS is as "
               "loud as a file can be, −70 is silence; 10 more sounds about twice as loud."),
            tr("The channels are filtered as the ear hears them, high tones more and rumble less. "
               "Their powers over the 0.4 seconds around the middle of the frame are added, those "
               "behind the listener times 1.41 and without the channel for deep effects: "
               "−0.691 + 10 · log₁₀(sum). What is quieter than −70 counts as −70."),
            tr("It says how loud the file is, not the scene or the cinema: each transfer and each "
               "video site sets its own level. Compare how it changes inside a film. The average "
               "of a section is that of its moments; it is not the “integrated loudness” of a "
               "broadcaster, which leaves out quiet parts and averages powers. The hiss of an old "
               "print keeps silence above −70."),
            _LOUDNESS),
        "pitch": Page(
            tr("Pitch"),
            tr("How high the clearest tone is, in Hertz: an octave higher is twice as many. Blank "
               "where nothing repeats clearly, as in noise, chords and silence."),
            tr("In the 0.064 seconds around the middle of the frame, the sound of all channels is "
               "moved along itself. The pitch is that of the shortest delay that fits at least 0.9 "
               "times as well as the best one. It is blank if the best fits less than 0.75 (1 is "
               "perfect), if the loudness is below −50 LUFS, and outside 60 to 4000 Hz."),
            tr("It follows one voice or instrument. With several at once it jumps between them, or "
               "an octave up or down. It doesn't know who sounds: music under speech is measured "
               "too. The average of a section is only of the frames where it is known."),
            _MCLEOD),
        "sound_brightness": Page(
            tr("Brightness of the sound"),
            tr("Whether the sound is dull or sharp: the frequency around which its tones lie, in "
               "Hertz."),
            tr("The average of all frequencies up to 12 000 Hz in the 0.17 seconds around the "
               "middle of the frame, each weighted by its power (the spectral centroid). Blank in "
               "silence."),
            tr("Old optical sound tracks have little above 6000 Hz, so films of different age "
               "can't be compared by it. Hiss raises it in quiet places. It has nothing to do with "
               "the brightness of the picture.")),
    },
    "Found automatically": {
        "sound_found": Page(
            tr("Speech and music"),
            tr("Where somebody speaks and where there is music, as a program hears it. Both can "
               "be there at once. These sections are marked as found automatically until you say "
               "that they are right or change them."),
            tr("YAMNet, a neural network that Google trained with sounds from YouTube, listens to "
               "0.96 seconds at a time, every 0.48 seconds, and scores 521 kinds of sound from 0 "
               "to 1. Speech is the highest score among speaking, whispering and shouting; music "
               "that among all music and instruments. A section begins where the score reaches "
               "0.3 (0.5 for “Only what is clear”, 0.15 for “Also what is doubtful”) and lasts "
               "until it is below half of that. Pauses under 1.5 seconds are passed over, sections "
               "under 1 second left out. How sure it is: the average score."),
            tr("It is a help to begin with, not a measurement. In two films of 1956 and 1968 it "
               "found 4 and 6 of every 10 seconds with a caption; 8 and 4 of every 10 seconds that "
               "it marked had one (captions that a computer made, with mistakes of their own). It "
               "misses singing and speech under music, and takes some effects and noise for "
               "either. Its scores aren't chances. Check the sections before you count them."),
            _YAMNET),
        "people_found": Page(
            tr("Faces, shot scale and people"),
            tr("Where faces and people are in the picture, how many faces there are, and whether a "
               "shot shows people from near or far. The program doesn't know who they are: it "
               "compares no faces and keeps none. These sections are marked as found automatically "
               "until you say that they are right or change them."),
            tr("Two neural networks look at two pictures of each second: YuNet finds faces and "
               "NanoDet people. A face counts from a score of 0.7 (0.8 for “Only what is clear”, "
               "0.55 for “Also what is doubtful”), a person from 0.4 (0.5, 0.3); it stays until "
               "the score is below three quarters of that. Gaps of one or two pictures inside a "
               "shot are passed over, and what is in a single picture is left out, unless the shot "
               "has no other. Whoever has a face counts as a person. The shot scale is one word "
               "for each shot, from the largest face: “Close-up” if it is at least 30 % as high as "
               "the picture, “Medium” from 10 %, else “Long”. Without a face, a person at least "
               "45 % as wide as the picture is high is “Medium”, else “Long”. The middle value of "
               "all pictures of the shot counts. Shots without people get none."),
            tr("It is a help to begin with, not a measurement. 120 pictures of films of 1929, 1956 "
               "and 1968 were looked at one by one to check it. People were found in 71 of the 75 "
               "that had some, and in 7 of the 35 that had none. The number of faces was right in "
               "59 of 75, and mostly too small in the others; the shot scale in 59 of 72. It "
               "misses dark faces, profiles, backs, people far away, and close-ups of eyes or "
               "hands. A camera that moves in or out changes the scale inside a shot, but the shot "
               "has one word. The three words are coarser than those of film studies. Networks like "
               "these learned from photographs of our time and don't find all people equally well. "
               "Check the sections before you count them."),
            _YUNET),
        "things_found": Page(
            tr("Animals and vehicles"),
            tr("Where there is an animal, or a vehicle: bicycle, car, motorcycle, aeroplane, bus, "
               "train, lorry or boat. These sections are marked as found automatically until you "
               "say that they are right or change them."),
            tr("YOLOX-S, a neural network that learned 80 kinds of things from photographs, looks "
               "at two pictures of each second. A vehicle counts from a score of 0.5 (0.65 for "
               "“Only what is clear”, 0.35 for “Also what is doubtful”), an animal from 0.75 "
               "(0.85, 0.6); it stays until the score is below three quarters of that. Gaps of one "
               "or two pictures inside a shot are passed over, and what is in a single picture is "
               "left out, unless the shot has no other. Animals are birds, cats, dogs, horses, "
               "sheep, cows, elephants, bears, zebras and giraffes."),
            tr("It is a help to begin with, not a measurement: it says where to look. In films of "
               "1929, 1956 and 1968 about 46 of the 58 sections with vehicles were right, but a "
               "vehicle was found in only 12 of 21 pictures that had one. Trams, carriages and "
               "other old vehicles, parts of a car, and what is small or blurred are often missed; "
               "machines are taken for vehicles. Of 5 sections with animals in the same films 2 "
               "were right. In a film about cats, of 1947, it found one in 87 of 212 shots: whole "
               "animals mostly, seldom close-ups or kittens in a heap. Check the sections before "
               "you count them."),
            _YOLOX),
    },
    "Pictures of a section": {
        "stills": Page(
            tr("Still of a shot or section"),
            tr("One frame that stands for the whole."),
            tr("The middle one is frame start + (length − 1) / 2, rounded down; the others are the "
               "first and the last frame of the section."),
            tr("The middle of a shot is not always its most typical moment. In a fade or dissolve "
               "the first and last frames show two pictures or none.")),
        "average": Page(
            tr("Average picture"),
            tr("All frames laid over each other. What stays in place is sharp, what moves is a "
               "veil: the composition, light and colour that remain."),
            tr("The average of the values in the file, for each point and each of red, green and "
               "blue. On screen up to 48 frames at equal distances are used, for a file up to 1500 "
               "(300 on a sheet)."),
            tr("Over many shots nearly everything becomes a grey-brown mist: compare films by the "
               "differences between their mists. White titles remain visible for a long time. "
               "Because the file's values aren't amounts of light, it is a little darker than a "
               "photograph with a long exposure.")),
        "brightest": Page(
            tr("Brightest of each place"),
            tr("Everything that was bright at some time: lights, flames and white clothes draw "
               "their path."),
            tr("The highest value of each point in each of red, green and blue, of the same frames "
               "as the average."),
            tr("One white frame, a flash or a scratch is enough to make it white. A colour can be "
               "put together from different moments.")),
        "difference": Page(
            tr("Difference between the first and the last frame"),
            tr("What is not the same at the end as at the beginning. Black is what is equal."),
            tr("|last − first| for each point and each of red, green and blue."),
            tr("If the camera moves, everything is different. Something that goes and comes back "
               "leaves nothing. What was there first and what came later look alike.")),
        "movement": Page(
            tr("Where it moves"),
            tr("How much each place changes on average from one moment to the next, as colours "
               "over a dark still."),
            tr("Pictures of at most 480 pixels, slightly softened, 1/12 s apart, are made "
               "equally bright (at most ×1.25) and subtracted; the largest difference in red, "
               "green or blue counts. Twice the usual difference, at most 8 of 255, is taken off "
               "as grain. The average of all pairs / 255 is the number: 1 would be a change from "
               "black to white each time. On screen up to 24 pairs are used, for a file up to "
               "750. Pairs across a cut are left out. The end of the common scale is a round "
               "number that covers at least four in five sections; the others go beyond it. "
               "Below 30 % of the scale the still shows through."),
            tr("It shows change, not speed: a dark coat before a dark wall can run without a "
               "trace, a flickering lamp does not move. A moving camera lights up every edge. "
               "Dissolves count as movement.")),
        "movement_steady": Page(
            tr("Where it moves, without the camera"),
            tr("The same after turning, shifting and enlarging one picture so that it lies on the "
               "other."),
            tr("About 200 corners are followed from one picture to the other, and the shift, turn "
               "and size that fits most of them is taken back. Then as for the movement. Pairs for "
               "which none is found are left out."),
            tr("A camera that goes forward or to the side moves near things more than far ones; "
               "that part remains. If a person fills the picture, the person can be taken for the "
               "background. A picture without clear corners gives nothing.")),
        "hue": Page(
            tr("Hue of the average colour"),
            tr("For putting sections in the order of the rainbow: 0° is red, 90° yellow, 180° "
               "green, 270° blue."),
            tr("The angle of the averages of a* and b* (CIELAB) of all frames: atan2(b*, a*). If "
               "the distance from grey is below 3 there is no hue, and the section comes last."),
            tr("The average of a blue sky and yellow corn is grey: one number cannot tell both. "
               "Red is at both ends of the order. ") + _EDIT),
    },
    "What you measure by hand": {
        "time_span": Page(
            tr("Time span"),
            tr("How long something lasts."),
            tr("(end − start) / frame rate; ± is the distance between the layers it was read "
               "from."),
            tr("Where something begins is your decision. Write it in the note, so that others can "
               "decide the same.")),
        "point": Page(
            tr("Point"),
            tr("The colour and brightness at one place in one frame."),
            tr("The average of the 3 × 3 pixels around it. Brightness as above; red, green and "
               "blue from 0 to 255."),
            tr("One place in one frame is easily a grain or a reflection.")),
        "line": Page(
            tr("Line"),
            tr("A distance and a direction in the picture."),
            tr("The root of Δx² + Δy² in pixels, where pixels that are not square get the width "
               "they are shown with. The angle goes counter-clockwise from the right. ± comes from "
               "half a pixel at each end."),
            tr("It is a length in the picture. What is twice as far away is half as long.")),
        "angle": Page(
            tr("Angle"),
            tr("The angle between two lines that meet, 0 to 180°."),
            tr("From the directions of both arms, with the shape of the pixels. ± is what half a "
               "pixel at each point can turn them; it is large for short arms."),
            tr("Perspective changes angles: a right angle in the world is rarely 90° in a "
               "picture.")),
        "region": Page(
            tr("Region"),
            tr("Brightness, contrast and colour of a rectangle in one frame."),
            tr("As for the whole picture, but in the full size of the film."),
            tr("The numbers belong to the rectangle, not to the thing in it. If the camera moves, "
               "the same rectangle shows something else a second later.")),
        "box": Page(
            tr("Box, and region through time"),
            tr("A rectangle that is measured in every frame of a stretch of time."),
            tr("Brightness, contrast and colour of each frame, then their average, lowest and "
               "highest. Activity is the average change of brightness of a pixel from the frame "
               "before."),
            tr("The rectangle stays where it is while people and camera move through it. A cut "
               "inside the time counts as activity.")),
        "motion_slope": Page(
            tr("Motion slope"),
            tr("The speed of an edge, read from its slant in a slice."),
            tr("Distance along the slice / time between the two points. ± comes from half a pixel "
               "and half a layer at each point."),
            tr("Only movement along the slice is seen: left and right in the top one, up and "
               "down in the side one. It is speed in the picture, not in the world, and the "
               "camera counts too.")),
        "coverage": Page(
            tr("Screen time"),
            tr("How long a word or a group applies, and which share of the film that is."),
            tr("The frames in any of its sections, each counted once / frame rate."),
            tr("It counts what was coded. If half of the film is not coded yet, the share is too "
               "low; blank cells in the matrix show where.")),
        "count": Page(
            tr("Rate"),
            tr("How often something happens, per minute."),
            tr("Number of events / minutes."),
            tr("In short sections one event more changes it a lot.")),
        "overlap": Page(
            tr("Time together"),
            tr("How long two words or groups apply at the same time."),
            tr("The frames in both / frame rate; also as a share of the first, of the second, and "
               "of the time of either."),
            tr("Two long sections overlap by chance alone. The shares of the first and of the "
               "second can be very different: say which one you mean.")),
    },
    "Tables": {
        "matrix": Page(
            tr("Matrix"),
            tr("One row for each shot, section or stretch of time, one column for each measure, "
               "word and group. For statistics programs."),
            tr("Measures: the mean, median, lowest, highest or standard deviation of the frames in "
               "the row. Words and groups: the share of the row that they cover, 0 to 1. “0 to 1” "
               "is (x − lowest) / (highest − lowest) of the column, “z” is (x − mean) / standard "
               "deviation."),
            tr("Blank means not known, never 0. A word is blank where its track has nothing at all "
               "in that row: nobody has coded it. Scaled numbers depend on the other rows, so they "
               "cannot be compared with those of another project.")),
        "difference": Page(
            tr("Difference between groups"),
            tr("What the second group has more or less than the first."),
            tr("Second − first; for the ASL also in % of the first."),
            tr("It describes these shots. It does not say whether the difference is chance, and "
               "the Lab makes no test of that.")),
    },
    "Charts": {
        "shot_lengths": Page(
            tr("Shot lengths over time"),
            tr("Each bar is a shot: its width is when it is seen, its height how long. A film that "
               "speeds up gets lower to the right."),
            tr("Bars from the shot list, with the moving average and trend described under Shots."),
            tr("Long shots take more room on both axes, so they look more important than their "
               "number. “Number of the shot” gives each the same width.")),
        "lengths": Page(
            tr("How long shots are"),
            tr("How often each length occurs, and below it a box for each film."),
            tr("The number of bars follows NumPy's automatic rule unless you choose it. The box "
               "holds the middle half, its line is the median; lines reach to the last shot within "
               "1.5 boxes."),
            tr("The number of bars changes the impression: try another one before you describe a "
               "shape. A logarithmic scale is clearer when a few shots are very long.")),
        "groups": Page(
            tr("Groups compared"),
            tr("A dot for each shot or section, a line at the median of each group."),
            tr("Shots count when they lie wholly inside a section of the group. Dots are moved "
               "sideways only to be seen."),
            tr("With few dots the median jumps when one is added. The axis need not begin at 0.")),
        "feature": Page(
            tr("Measure over time"),
            tr("One of the measures of each frame along the film, with the shots behind it."),
            tr("In a long film a value is the average of some neighbouring frames, at most 2000 "
               "values for a film. Measures of change have no value at a cut."),
            tr("Averaging hides single frames: choose a shorter stretch to see them. The axis need "
               "not begin at 0.")),
        "tones": Page(
            tr("Tones over time"),
            tr("What the film sounds like: time from left to right, low tones at the bottom, high "
               "ones at the top, bright where they are strong. Speech looks like short curls, "
               "music like level lines, a bang like an upright stripe, silence is dark."),
            tr("One row for each of the 84 semitones from 65 to 7902 Hz, from the 0.17 seconds "
               "around the middle of each frame. The colour is the power of a tone in decibels: "
               "from 50 decibels under the strongest tones of the film (the 99.9th percentile) up "
               "to them. The loudness below begins at −60 LUFS."),
            tr("The colours are set for each film, so the same colour in two films isn't the same "
               "strength; the loudness is on one scale. In a long film each column is the average "
               "of many frames, and short sounds disappear: choose a shorter stretch to see "
               "them. The lowest rows can't be told apart well.")),
        "ribbon": Page(
            tr("Colour ribbon"),
            tr("The average colour of the picture from the beginning to the end."),
            tr("The averages of L*, a* and b* in CIELAB, for each moment or each shot, shown as "
               "sRGB."),
            tr("The average of a picture is duller than the colours in it: red beside green "
               "becomes grey-brown. No single pixel need have the colour that is shown.")),
        "categories": Page(
            tr("Words over time, and their totals"),
            tr("When each word of a track applies, and for how long altogether."),
            tr("The sections as they are; totals count each frame once."),
            tr("What is not coded looks the same as what does not occur.")),
        "together": Page(
            tr("Words that occur together"),
            tr("How long two words apply at the same time."),
            tr("The seconds in both, or their share of the time of the word in the row. The "
               "diagonal has the time of the word itself."),
            tr("Read rows: “sky with close-up” and “close-up with sky” have different percentages. "
               "Common words occur together by chance.")),
        "amounts": Page(
            tr("Bars of words, labels and groups"),
            tr("How much there is of each word, label or group, film by film or in all together."),
            tr("A section is a shot or a stretch of time with the word. How often: the sections; "
               "one that the ends cut off counts too. Time: the seconds with the word, each once "
               "even if two of its sections overlap. Share: that time / the time that is drawn. "
               "Mean length: only of sections that are whole. Parts of 100 %: of the sum of all "
               "words, not of the film."),
            tr("“How often” depends on how finely you coded: one long section or five short ones. "
               "Compare films of different length by share or per minute. No bar means “not "
               "coded”, which is not always “does not occur”.")),
        "connected": Page(
            tr("The same words, connected"),
            tr("Each film is a strip; bands go from a section to the one with the same name in the "
               "next film."),
            tr("In order: the first section with the first, the second with the second, and so "
               "on; what one film has more of has no band. Every one: each with each. Between "
               "two films that both have it, a film without it is passed by."),
            tr("A band says that you gave both the same name, not that the pictures are alike. "
               "“In order” does not claim that the films follow each other in the story.")),
        "values": Page(
            tr("A measure of the same word in several films"),
            tr("Whether the sections with a word are longer, darker, calmer … in one film than in "
               "another."),
            tr("A dot for each whole section, with the average of its frames, and the median of "
               "each film. Long and short sections weigh the same."),
            tr("Few dots prove little: read n. ") + _EDIT),
        "scatter": Page(
            tr("Two measures against each other"),
            tr("A dot for each shot or section, to see whether two measures go together."),
            tr("The averages of the matrix. The rank correlation (Spearman) is 1 if one always "
               "rises with the other, −1 if it always falls, about 0 if neither."),
            tr("Going together does not mean that one causes the other. Dots of several films "
               "together can show a relation that no single film has.")),
        "rhythm": Page(
            tr("Rhythm of films of any length"),
            tr("The pace of films or sections, laid over each other from 0 to 100% of their time."),
            tr("Each is divided into equal parts. The ASL of a part is its time / its shots, "
               "where a shot across a border counts in both with its share. “Relative” divides "
               "by the ASL of the whole."),
            tr("The same place on the axis is a different moment in each film. With few shots in a "
               "part, one long shot makes a peak.")),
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
    parts.append(tr("To cite KinoVolume: {citation}", citation=CITATION))
    return "\n\n".join(parts) + "\n"
