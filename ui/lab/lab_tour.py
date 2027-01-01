"""A walk through the Lab: the strip of the first steps, at the places of the real window."""

from collections import namedtuple

from PySide6.QtCore import QObject, QTimer

from ui.tour import Pointer, TourStrip
from utils.language import tr

_LOOK_MS = 150
#: *page* and *panel* are opened for the step, *where* gives the widget to point at
Step = namedtuple("Step", "title text page panel where")


class LabTour(QObject):
    """Shows and points.  It changes nothing in the project, and leaves the window as it was."""

    def __init__(self, lab):
        super().__init__(lab)
        self._lab = lab
        self.strip = strip = TourStrip()
        self.pointer = Pointer()
        self.steps = self._steps()
        self.number = None              # of the step, while it runs
        self._before = None
        self._clock = QTimer(self, interval=_LOOK_MS)
        self._clock.timeout.connect(self.look)
        strip.do_button.hide()
        strip.leave_button.setToolTip(
            tr("Come back at any time with “Show Me Around the Lab” in the help menu"))
        strip.back.connect(lambda: self.go(self.number - 1))
        strip.onward.connect(self._onward)
        strip.leave.connect(self.end)
        strip.guide.connect(lambda: lab.show_guide())
        strip.hide()

    def is_running(self):
        return self.number is not None

    def start(self):
        if not self.is_running():
            self._before = self._lab.places()
        self.strip.show()
        self.go(0)
        self._clock.start()

    def end(self):
        if not self.is_running():
            return
        self._clock.stop()
        self.pointer.hide()
        self.strip.hide()
        self.number = None
        self._lab.put_places(self._before)

    def go(self, number):
        self.number = min(max(0, number), len(self.steps) - 1)
        step, strip = self.steps[self.number], self.strip
        self._lab.show_place(step.page, step.panel)
        last = self.number == len(self.steps) - 1
        strip.title.setText(step.title)
        strip.step.setText(tr("{number} of {steps}", number=self.number + 1,
                              steps=len(self.steps)))
        strip.text.setText(step.text)
        strip.back_button.setEnabled(self.number > 0)
        strip.next_button.setText(tr("Finish") if last else tr("Next"))
        strip.guide_button.setVisible(last)
        self.look()

    def look(self):
        """The place may have moved."""
        self.pointer.show(self.steps[self.number].where())

    def _onward(self):
        if self.number == len(self.steps) - 1:
            self.end()
        else:
            self.go(self.number + 1)

    def _steps(self):
        lab = self._lab
        return (
            Step(tr("Everything begins with a film"),
                 tr("The films of your project are in this list. “Add Film…” puts one in, or you "
                    "drop it on the window. A film is only read, never changed."),
                 0, "left", lambda: lab.films.tree),
            Step(tr("Let the Lab look at it"),
                 tr("“Analyse” finds the shots and measures light and colour. Movement, sound and "
                    "things to look for are in the same menu."),
                 0, "", lambda: lab.analyse_button),
            Step(tr("One film, seen from all sides"),
                 tr("The picture, the film as a volume, and two slices through time belong "
                    "together: what you move in one moves in all. This menu has the tools to mark "
                    "a point, a line or a region, and the line beside it says how each one works."),
                 0, "", lambda: lab.page.tool_button),
            Step(tr("The line of time"),
                 tr("Here are the shots and your words, one under the other. These buttons choose "
                    "how much of the film you see. I and O mark a beginning and an end."),
                 0, "", lambda: lab.page.stretch),
            Step(tr("Your own words"),
                 tr("Choose a shot and press the key of a word, or drag the word to the line of "
                    "time. Begin with “+ Word”. Words of one kind are in one track."),
                 0, "left", lambda: lab.tracks.tree),
            Step(tr("Compare"),
                 tr("These five pages show the same project in other ways: films as strips, shots "
                    "as volumes or as pictures, and charts."),
                 1, "", lambda: lab.bar.pages),
            Step(tr("Keep it"),
                 tr("“Project” saves your work. “Export”, at the top of the window, makes files of "
                    "your tables, charts and pictures. The guide, in the help menu, explains "
                    "everything with examples."),
                 0, "", lambda: lab.bar.buttons["project"]))
