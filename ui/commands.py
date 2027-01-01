"""What one can do with a result and in the Lab, by name.

The bar above a view and the menu bar are both made from these lists, so that neither lacks what
the other has.  The views do it: ``do(name)``, and say with ``can(name)`` and ``is_on(name)``
how it stands.  Nothing is imported here, because the menus exist before the views.
"""

from dataclasses import dataclass

from utils.language import tr


@dataclass(frozen=True)
class Command:
    name: str
    text: str
    icon: str = ""              # of ui/icons.py
    tip: str = ""
    key: str = ""               # which the view itself listens for
    checks: bool = False        # it is on or off
    line: str = ""              # its text in a menu, where there is more room

    @property
    def hint(self):
        """The tip of its button: what it does, and its key."""
        words = self.tip or self.text
        return f"{words}  ({self.key})" if self.key else words


# -- a volume -------------------------------------------------------------------------

#: The named views, as ``Preview3D.show_view`` knows them
LOOK_FROM = (
    Command("front", tr("Front"), key="1"),
    Command("back", tr("Back"), key="2"),
    Command("left", tr("Left"), key="3"),
    Command("right", tr("Right"), key="4"),
    Command("top", tr("Top"), key="5"),
    Command("bottom", tr("Bottom"), key="6"),
    Command("home", tr("Three-quarter"), tip=tr("Back to the view from the beginning"), key="0"),
)
VIEWING = (
    Command("fit", tr("Fit"), "fit", tr("The whole volume fills the window"), "F"),
    Command("parallel", tr("Parallel View"), "",
            tr("Without perspective: equal lengths look equal wherever they are"), "P", True),
    Command("straighten", tr("Straighten"), "straighten",
            tr("Turn the volume back to its own axes, and stay where you are")),
)
TOOLS_3D = (
    Command("spin", tr("Spin"), "spin", tr("Spin the volume"), "", True),
    Command("clip", tr("Cut"), "cut", tr("Cut the volume open"), "", True),
    Command("scan", tr("Scan"), "scan", tr("Scan: one frame travels through the volume"), "", True),
    Command("moves", tr("Camera Moves"), "moves", tr("Camera moves and rendering a video"), "",
            True),
    Command("sound", tr("Sound"), "sound",
            tr("Sound: show how loud and how high the film sounds, beside the volume"), "", True),
)
OUT_3D = (
    Command("picture", tr("Picture"), "camera",
            tr("Take a snapshot of the current view\n"
               "(“Saving” in the settings says where it goes)")),
    Command("record", tr("Record"), "record",
            tr("Record this view as a video, while you use it"), "", True),
)
LOOK_3D = (
    Command("look", tr("Look and Time"), "panel_right",
            tr("Show or hide the panel at the right: how the volume looks, and the shape of its "
               "time"), "", True, tr("Look and Time at the Right")),
    Command("wireframe", tr("Wireframe"), "wireframe",
            tr("Only the edges of the volume, or its pictures"), "", True),
    Command("flip_time", tr("Flip Time"), "flip_time",
            tr("Invert time — flip the volume so the last frame\nbecomes the readable front")),
)
ZOOM = (
    Command("zoom_out", tr("Zoom Out"), "minus", tr("Zoom out  (–)")),
    Command("zoom_in", tr("Zoom In"), "plus", tr("Zoom in  (+)")),
)

# -- a picture ------------------------------------------------------------------------

PICTURE_2D = (
    Command("fit", tr("Fit"), "fit", tr("The whole picture"), "F", True),
    Command("actual", "1:1", "", tr("One pixel of the picture is one pixel of the screen"), "",
            True, tr("Original Size (1:1)")),
    Command("fill", tr("Fill", sense="view"), "",
            tr("The picture fills the window; drag to see the rest"), "", True,
            tr("Fill the Window")),
    Command("turn_left", tr("Turn Left"), "turn_left", tr("Rotate 90° counter-clockwise")),
    Command("turn_right", tr("Turn Right"), "turn_right", tr("Rotate 90° clockwise")),
)

_SIDE = tr("Only this side; click others to add them, or this one again for all four")
#: The sides of a cuboid that is laid flat
SIDES_2D = (
    Command("side_right", tr("Right"), "", _SIDE, "", True),
    Command("side_top", tr("Top"), "", _SIDE, "", True),
    Command("side_left", tr("Left"), "", _SIDE, "", True),
    Command("side_bottom", tr("Bottom"), "", _SIDE, "", True),
    Command("flip_sides", tr("Flip"), "",
            tr("Mirror the right and the bottom side, so that each side continues the one "
               "before"), "", True, tr("Mirror Right and Bottom")),
)

# -- the Lab --------------------------------------------------------------------------

#: The pages; the number is the one that projects keep
PAGES = (
    (0, Command("one_film", tr("One Film"), "film", tr("Look at one film and measure it"),
                checks=True)),
    (1, Command("films", tr("Films"), "films",
                tr("All films under each other, with the sections of the groups"), checks=True)),
    (2, Command("sections", tr("Sections"), "sections",
                tr("Sections of any films side by side, as volumes"), checks=True)),
    (4, Command("pictures", tr("Pictures"), "pictures",
                tr("One picture for each shot or section: a still, an average, or what moves. "
                   "Sorted by any measure"), checks=True)),
    (3, Command("charts", tr("Charts"), "charts",
                tr("Shot lengths, measures, colours and words, drawn for a text or a slide"),
                checks=True)),
)
PROJECT = (
    Command("new", tr("New Project"), "project"),
    Command("open", tr("Open Project…"), "folder"),
    Command("save", tr("Save Project"), "save"),
    Command("save_as", tr("Save Project As…")),
)
INTO_LAB = (
    Command("add_film", tr("Add Films…"), "plus", tr("Add films to the project")),
    Command("import", tr("Import Tables, Shot Lists or Subtitles…")),
)
ANALYSE = (
    Command("analyse", tr("Brightness, Colour and Cuts"), "analyse"),
    Command("analyse_motion", tr("Also Movement (Slower)")),
    Command("analyse_stretch", tr("Only the Stretch That Is Shown")),
    Command("listen", tr("Loudness and Pitch")),
    Command("find", tr("Find Automatically…")),
)
FROM_LAB = (
    Command("export_charts", tr("Charts…"), "charts"),
    Command("export_tables", tr("Tables…"), "table"),
    Command("export_pictures", tr("Pictures of the Shots…"), "pictures"),
    Command("export_view", tr("The 3D View as a Picture or Video…"), "volume"),
    Command("export_package", tr("Everything as a Research Package…"), "folder"),
)
LAB_HELP = (
    Command("lab_steps", tr("Show Me Around the Lab"), "info"),
    Command("numbers", tr("What the Numbers Mean")),
    Command("keys", tr("Keys of the Lab")),
)
