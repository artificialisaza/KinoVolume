"""The first steps: a strip above the picture that leads to a first volume and into the Lab.

It never blocks anything.  Each step says what to do and draws a frame around the place, notices
when it is done, and can do it itself.
"""

from collections import namedtuple

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from models.result import result_kind
from processing.visible_parts import Show
from ui.preview import camera_math
from utils.language import tr
from utils.paths import resource_path
from utils.settings import load_setting, save_setting

_SEEN = "first_steps_seen"
_LOOK_MS = 150
_COLOR = "#e07050"
_THICK = 2
_STYLE = f"""
QFrame#tour {{ background: #2b2422; border: none; border-left: 4px solid {_COLOR}; }}
QLabel#tourStep {{ color: #b8a49c; font-size: 12px; }}
QLabel#tourTitle {{ color: #f4ece8; font-size: 16px; font-weight: 600; }}
QLabel#tourText {{ color: #dcd4d0; font-size: 13px; }}
QPushButton#tourNow {{ background: #7a2f2f; border-color: #a04a40; color: #ffffff; }}
QPushButton#tourNow:hover {{ background: #8c3838; }}
QLabel#tourDone {{ color: #9fce9f; font-size: 13px; font-weight: 600; }}
"""

#: *view* is where the step takes place, *where* gives the widget to point at, *done* says
#: whether it was done and *do* does it.  Without *must* one can go on anyway.
Step = namedtuple("Step", "title text view where done do must", defaults=(None, None, None, False))


def example_film():
    return resource_path("example", "Moving pictures 1894-1897.mp4")


def was_seen():
    return bool(load_setting(_SEEN, False))


class Pointer:
    """Four lines around a widget.

    They are put into the parent of that widget: then they scroll with it, and it doesn't
    matter whether the graphics card draws beside it.
    """

    def __init__(self):
        self._lines = []
        self.target = None

    def show(self, target):
        if target is not self.target:
            self.hide()
            self.target = target
            if target is not None and target.parentWidget() is not None:
                self._lines = [QWidget(target.parentWidget()) for _ in range(4)]
                for line in self._lines:
                    line.setStyleSheet(f"background: {_COLOR};")
                    line.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.follow()

    def follow(self):
        """The widget may have moved, or be gone."""
        if not self._lines:
            return
        try:
            box = self.target.geometry().adjusted(-3, -3, 3, 3)
            box &= self.target.parentWidget().rect()
            x, y, wide, high = box.getRect()
            for line, place in zip(self._lines, (
                    (x, y, wide, _THICK), (x, y + high - _THICK, wide, _THICK),
                    (x, y, _THICK, high), (x + wide - _THICK, y, _THICK, high))):
                line.setGeometry(*place)
                line.setVisible(not self.target.isHidden())
                line.raise_()
        except RuntimeError:            # deleted by Qt together with what was around it
            self._lines, self.target = [], None

    def hide(self):
        for line in self._lines:
            try:
                line.hide()
                line.deleteLater()
            except RuntimeError:
                pass
        self._lines, self.target = [], None


class TourStrip(QFrame):
    """Only shows; :class:`Tour` knows what comes when."""

    back = Signal()
    onward = Signal()
    do = Signal()
    leave = Signal()
    guide = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tour")
        self.setStyleSheet(_STYLE)
        self.step = self._label("tourStep")
        self.title = self._label("tourTitle")
        self.text = self._label("tourText")
        self.text.setWordWrap(True)
        self.text.setMinimumHeight(54)              # three lines: the view below stays put
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.done = self._label("tourDone")
        self.back_button = self._button(tr("Back"), self.back)
        self.do_button = self._button(tr("Do It for Me"), self.do)
        self.do_button.setToolTip(tr("You can also do it yourself, at the place with the frame"))
        self.guide_button = self._button(tr("Open the Guide"), self.guide)
        self.next_button = self._button(tr("Next"), self.onward)
        self.leave_button = self._button(tr("Leave"), self.leave)
        self.leave_button.setToolTip(tr("Come back at any time with “First Steps” in the menu "
                                        "“Help”"))
        head = QHBoxLayout()
        head.setSpacing(12)
        for label in (self.title, self.step, self.done):
            head.addWidget(label)
        head.addStretch(1)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addLayout(head)
        words.addWidget(self.text)
        words.addStretch(1)
        buttons = QGridLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self.do_button, 0, 0)
        buttons.addWidget(self.guide_button, 0, 0)
        buttons.addWidget(self.next_button, 0, 1)
        buttons.addWidget(self.back_button, 1, 0)
        buttons.addWidget(self.leave_button, 1, 1)
        across = QHBoxLayout(self)
        across.setContentsMargins(16, 8, 10, 8)
        across.setSpacing(18)
        across.addLayout(words, 1)
        across.addLayout(buttons)

    @staticmethod
    def _label(name):
        label = QLabel()
        label.setObjectName(name)
        return label

    @staticmethod
    def _button(text, signal):
        button = QPushButton(text)
        button.setFocusPolicy(Qt.TabFocus)          # the space bar goes on playing the film
        button.clicked.connect(lambda _=False: signal.emit())
        return button


class Tour(QObject):
    """Works for one main window, which has the strip in its layout."""

    ended = Signal()

    def __init__(self, window, strip):
        super().__init__(window)
        self._window = window
        self.strip = strip
        self.pointer = Pointer()
        self.steps = self._steps()
        self.number = None                          # of the step, while it runs
        self._done = set()
        self._before = None                         # what was there when the step began
        self._clock = QTimer(self, interval=_LOOK_MS)
        self._clock.timeout.connect(self.look)
        strip.back.connect(lambda: self.go(self.number - 1))
        strip.onward.connect(self._onward)
        strip.do.connect(self._do)
        strip.leave.connect(self.end)
        strip.guide.connect(lambda: window.show_guide("app"))
        strip.hide()

    def is_running(self):
        return self.number is not None

    def start(self):
        """From the beginning, with the example film."""
        save_setting(_SEEN, True)
        self._window.video_panel.open_path(example_film())
        self._done.clear()
        self.strip.show()
        self.go(0)
        self._clock.start()

    def end(self):
        self._clock.stop()
        self.pointer.hide()
        self.strip.hide()
        self.number = None
        self.ended.emit()

    def go(self, number):
        self.number = min(max(0, number), len(self.steps) - 1)
        step, strip = self.steps[self.number], self.strip
        self._to_view(step.view)
        self._before = self._now()
        last = self.number == len(self.steps) - 1
        strip.title.setText(step.title)
        strip.step.setText(tr("{number} of {steps}", number=self.number + 1,
                              steps=len(self.steps)))
        strip.text.setText(step.text)
        strip.back_button.setEnabled(self.number > 0)
        strip.next_button.setText(tr("Finish") if last else tr("Next"))
        strip.guide_button.setVisible(last)
        strip.do_button.setVisible(not last)
        self.look()
        target = self.pointer.target
        side = self._window._sidebar_scroll
        if target is not None and side.isAncestorOf(target):
            QTimer.singleShot(0, self, lambda: side.ensureWidgetVisible(target, 0, 40))

    def _to_view(self, view):
        window = self._window
        button = {"frame": window._btn_mask, "3d": window._btn_3d, "lab": window._btn_lab}.get(view)
        if button is not None and button.isEnabled() and (
                window.current_view() != view or view == "frame"):
            button.click()

    def _now(self):
        view = self._window._preview_3d
        return {"result": self._window._last_result,
                "pose": view.camera.goal() if view is not None else None}

    def look(self):
        """What was done meanwhile, and where the place is now."""
        step, strip = self.steps[self.number], self.strip
        busy = self._window.is_generating()
        if step.done is not None and not busy and step.done():
            self._done.add(self.number)
        done = self.number in self._done
        self.pointer.show(step.where() if step.where is not None and not done else None)
        strip.done.setText(tr("Done.") if done else tr("Working…") if busy else "")
        strip.do_button.setEnabled(not done and not busy)
        strip.next_button.setEnabled(not busy and (done or not step.must))
        name = "tourNow" if done or step.do is None else ""
        if strip.next_button.objectName() != name:              # what to press now stands out
            strip.next_button.setObjectName(name)
            strip.next_button.style().unpolish(strip.next_button)
            strip.next_button.style().polish(strip.next_button)

    def _do(self):
        self.steps[self.number].do()
        self.look()

    def _onward(self):
        if self.number == len(self.steps) - 1:
            self.end()
        else:
            self.go(self.number + 1)

    # -- the steps ----------------------------------------------------------------------

    def _steps(self):
        window = self._window
        scrubber, cuboid = window.frame_scrubber, window.cuboid_controls
        return (
            Step(tr("A film is a stack of pictures"),
                 tr("This short film comes with KinoVolume: four moments, filmed between 1894 and "
                    "1897. Put its 615 pictures one behind the other and you get a block: width, "
                    "height and time. KinoVolume cuts that block and lets you look inside. First "
                    "press the space bar to play it."),
                 "frame", lambda: scrubber.transport.buttons["play"],
                 lambda: scrubber.playhead() > 0, lambda: window.playback.play(1)),
            Step(tr("Choose a part"),
                 tr("The first shot, a dancer with long veils, ends at frame 199. Drag the red "
                    "mark at the right end of the line to that place. Or play until there and "
                    "press O. Or write 199 at “End”."),
                 "frame", lambda: scrubber.slider, self._is_part, self._choose_part),
            Step(tr("Choose how to cut it"),
                 tr("“Mode” is what KinoVolume makes of the film. Take “Cuboid”, and as “Fill "
                    "Mode” take “Fill (all pixels)”: all pictures of the part are put one behind "
                    "the other. The other modes are for later."),
                 "frame", lambda: cuboid.fill_combo if self._mode() == "Cuboid"
                 else window.mode_selector.combo,
                 lambda: self._mode() == "Cuboid" and window.state.cuboid_fill_mode == "Fill",
                 self._choose_fill),
            Step(tr("Make the volume"),
                 tr("“Generate” does the work. It takes a moment. The film itself is never "
                    "changed."),
                 "frame", lambda: window.generate_panel.generate_btn, self._is_made,
                 window._on_generate, must=True),
            Step(tr("Go around it"),
                 tr("This is the dance as a body. Its depth is time. Drag with the mouse to turn "
                    "it, use the wheel to come closer. The small buttons at the top right have "
                    "fixed views, colours, scans through time and videos."),
                 "3d", None, self._is_turned, self._turn),
            Step(tr("Show only the light"),
                 tr("The black background hides the inside. Choose “Bright parts” under “Show”, "
                    "and only the veils stay. With other films “What moves” often works best. "
                    "More “Frames” make the body denser."),
                 "3d", lambda: window._preview_3d._visible_controls.what,
                 lambda: window._preview_3d.visible_parts().on, self._show_light),
            Step(tr("Keep what you like"),
                 tr("Results don't pile up by themselves. “Save Result” keeps this one; about the "
                    "others you are asked before they go. The camera at the top right makes a "
                    "picture of the view, in the folder “Captures”."),
                 "3d", lambda: window._btn_save, self._is_kept,
                 lambda: window._save_results([window.shelf.current])),
            Step(tr("Look closer"),
                 tr("The “Lab” is for studying films. It finds the shots and measures light, "
                    "colour and movement. You can put your own words on any stretch, compare "
                    "films and draw charts."),
                 None, lambda: window._btn_lab, lambda: window.current_view() == "lab",
                 lambda: window._btn_lab.click()),
            Step(tr("Find the shots"),
                 tr("Choose “Analyse”, then “Brightness, colour and cuts”. “Whole film”, above the "
                    "line below the picture, then shows all four shots. The Lab has a guide of its "
                    "own, under its “Help”."),
                 "lab", lambda: window._lab.analyse_button if window._lab else None,
                 lambda: window._lab is not None and bool(window._lab.session.cut_frames()),
                 lambda: window._lab.analyse()),
            Step(tr("Now your own film"),
                 tr("Choose “Open Film…”, or drop a film on the window, and begin with a short "
                    "part. “Presets” are good beginnings for each mode, and settings can be "
                    "undone. The guide explains everything; it is in the menu “Help”."),
                 None),
        )

    def _mode(self):
        return self._window.state.current_mode

    def _is_part(self):
        film, state = self._window.state.video_source, self._window.state
        return film is not None and state.last_frame - state.initial_frame < film.frame_count - 1

    def _choose_part(self):
        scrubber = self._window.frame_scrubber
        self._window.playback.pause()
        scrubber.go_to(0)
        scrubber.mark_in()
        scrubber.go_to(199)
        scrubber.mark_out()

    def _choose_fill(self):
        self._window.mode_selector.combo.setCurrentText("Cuboid")
        self._window.cuboid_controls.fill_combo.setCurrentIndex(1)

    def _is_made(self):
        result = self._window._last_result
        return (bool(result) and result is not self._before["result"]
                and result_kind(result) == "cuboid_fill")

    def _is_turned(self):
        view, before = self._window._preview_3d, self._before["pose"]
        return view is not None and before is not None and not camera_math.is_close(
            before, view.camera.goal(), 0.05)

    def _turn(self):
        camera = self._window._preview_3d.camera
        camera.move_to(camera_math.orbit(camera.goal(), 75, 12), 2.5)

    def _show_light(self):
        view = self._window._preview_3d
        controls = view._visible_controls
        controls.set_value(Show.of("bright"))
        controls.changed.emit(controls.value())

    def _is_kept(self):
        item = self._window.shelf.current
        return item is not None and item.saved
