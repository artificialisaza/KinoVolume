"""The strip below the 3D view where camera moves are made, played and rendered."""

import time
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from ui.preview import move_presets
from ui.preview.motion_timeline import EASINGS, Keyframe, Move, MoveShelf
from ui.preview.render_dialog import RenderDialog
from ui.preview.render_video import VideoSettings
from ui.widgets.allow import allow, hold
from ui.widgets.choice import Choice
from ui.widgets.info_button import InfoButton
from ui.widgets.move_timeline import MoveTimeline
from ui.widgets.number_field import NumberField
from ui.widgets.transport_bar import transport_icon
from ui.widgets.wrap_row import WrapRow, named
from utils.language import tr

#: name -> width by height
FRAMES = {"Wide 16:9": 16 / 9, "Square": 1.0, "Vertical 9:16": 9 / 16}

_TICK_MS = 16
_STEP = 2.5          # seconds from one new keyframe to the next
_SAME = 0.01         # seconds within which the line stands on a keyframe
_LONGEST = 600.0
_EMPTY = tr("Choose a ready-made move, or add a keyframe, turn the volume, and add the next.")


class MovesPanel(QWidget):
    """Edits one move.  The scene director puts it on screen."""

    def __init__(self, view, director, clock=time.perf_counter):
        super().__init__(view)
        self._view, self._director, self._clock = view, director, clock
        self._shelf = None           # read when first needed
        self.move_now = Move()
        self.t = 0.0
        self._chosen = -1            # keyframe
        self._preset = None          # name, while the move is just as it was made
        self._undo = []
        self._scene = None
        self._recording = False
        self._updating = False
        self.dialog = None           # while it's open
        self.settings = VideoSettings.at_start()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 6)
        layout.setSpacing(4)
        row = WrapRow()
        layout.addLayout(row)
        self.play_button = QToolButton()
        self.play_button.setCheckable(True)
        self.play_button.setAccessibleName(tr("Play the move"))
        self.play_button.setToolTip(tr("Play the move"))
        self.play_button.setFocusPolicy(Qt.TabFocus)
        self.play_button.clicked.connect(lambda on: self.play() if on else self.pause())
        row.addWidget(self.play_button)
        self.readout = QLabel()
        self.readout.setObjectName("infoLabel")
        self.readout.setMinimumWidth(90)
        row.addWidget(self.readout)
        self.presets_button = self._menu_button(row, tr("Ready-made"), self._fill_presets)
        self.saved_button = self._menu_button(row, tr("Saved"), self._fill_saved)
        self.title = QLabel()
        row.addWidget(self.title)
        row.addStretch(1)
        self.length = NumberField()
        self.length.setRange(0.5, _LONGEST)
        self.length.setDecimals(1)
        self.length.setSuffix(" s")
        self.length.setKeyboardTracking(False)
        self.length.setAccessibleName(tr("Length of the move"))
        self.length.setToolTip(tr("Makes the whole move faster or slower"))
        self.length.valueChanged.connect(self._on_length)
        row.addWidget(named(tr("Length:"), self.length))
        self.loop = QCheckBox(tr("Loop"))
        self.loop.setToolTip(tr("The end goes over into the start, for a video that repeats"))
        self.loop.toggled.connect(self._on_loop)
        row.addWidget(self.loop)
        self.frame = Choice(FRAMES)
        self.frame.setAccessibleName(tr("Shape of the video"))
        self.frame.setToolTip(tr("The thin frame shows what gets into the video"))
        self.frame.setFocusPolicy(Qt.TabFocus)
        self.frame.name_changed.connect(self._on_frame)
        row.addWidget(self.frame)
        self.render_button = QPushButton(tr("Render Video…"))
        self.render_button.setObjectName("rowButton")
        self.render_button.setFocusPolicy(Qt.TabFocus)
        self.render_button.clicked.connect(lambda: self.open_dialog())
        row.addWidget(self.render_button)
        row.addWidget(InfoButton("moves"))

        self.timeline = MoveTimeline()
        layout.addWidget(self.timeline)
        self.timeline.sought.connect(self.seek)
        self.timeline.chosen.connect(self.choose)
        self.timeline.drag_began.connect(self._begin_drag)
        self.timeline.dragged.connect(self._drag)
        self.timeline.delete_wanted.connect(self.delete_keyframe)

        row = WrapRow()
        layout.addLayout(row)
        self.add_button = self._button(row, tr("Add Keyframe"), self.add_keyframe,
                                       tr("Keep the view as it is now"))
        self.easing = Choice(EASINGS)
        for index, text in enumerate(EASINGS.values()):
            self.easing.setItemData(index, text, Qt.ToolTipRole)
        self.easing.setAccessibleName(tr("Way to the next keyframe"))
        self.easing.setFocusPolicy(Qt.TabFocus)
        self.easing.name_changed.connect(self._on_easing)
        self.easing_box = named(tr("Way to the next:"), self.easing)
        row.addWidget(self.easing_box)
        self.copy_button = self._button(
            row, tr("Copy"), self.copy_keyframe, tr("The same view once more, a little later"))
        self.delete_button = self._button(
            row, tr("Delete"), self.delete_keyframe, tr("Remove the chosen keyframe"))
        self.undo_button = self._button(
            row, tr("Undo"), self.undo, tr("Take back the last change  (⌘Z)"))
        undo = QShortcut(QKeySequence.Undo, self)
        undo.setContext(Qt.WidgetWithChildrenShortcut)
        undo.activated.connect(self.undo)
        self.hint = QLabel(_EMPTY)
        self.hint.setObjectName("infoLabel")
        self.hint.setWordWrap(True)
        self.hint.setMinimumWidth(200)
        self.hint.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addWidget(self.hint, 1)
        self._refresh()

    # --- building -------------------------------------------------------------------

    @staticmethod
    def _button(row, text, action, tip):
        button = QPushButton(text)
        button.setObjectName("rowButton")
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.TabFocus)
        button.clicked.connect(lambda: action())
        row.addWidget(button)
        return button

    def _menu_button(self, row, text, fill):
        button = QPushButton(text)
        button.setObjectName("rowButton")
        button.setProperty("menu", True)  # the theme leaves room for the arrow
        button.setFocusPolicy(Qt.TabFocus)
        menu = QMenu(button)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda: fill(menu))
        button.setMenu(menu)
        row.addWidget(button)
        return button

    def _fill_presets(self, menu):
        menu.clear()
        scene = self.scene()
        for name, preset in move_presets.PRESETS.items():
            missing = preset.missing(scene)
            action = menu.addAction(tr(name), lambda n=name: self.use_preset(n))
            action.setToolTip(missing or preset.use)
            action.setEnabled(not missing)

    def _fill_saved(self, menu):
        menu.clear()
        names = self.shelf().names()
        for name in names:
            menu.addAction(name, lambda n=name: self.load(n))
        if names:
            menu.addSeparator()
        save = menu.addAction(tr("Save This Move…"), self.ask_and_save)
        save.setEnabled(bool(self.move_now.keyframes))
        save.setToolTip(tr("Keep this move under a name") if save.isEnabled()
                        else tr("Add a keyframe first, or take a ready-made move"))
        if names:
            remove = menu.addMenu(tr("Delete"))
            for name in names:
                remove.addAction(name, lambda n=name: self.shelf().delete(n))

    def shelf(self):
        if self._shelf is None:
            self._shelf = MoveShelf()
        return self._shelf

    # --- the 3D view shows or hides the strip, or another volume -------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._on_frame()

    def leave(self):
        """Give the 3D view back as it was before the move."""
        self.pause()
        if self.dialog is not None:
            self.dialog.stop(tr("The view was closed."))
        self._director.release(pose=not self._director.camera_was_moved())
        self._director.aspect = None
        self._view.safe_frame.show(None)

    def leave_scene(self):
        """Another volume is about to come."""
        self.pause()
        if self.dialog is not None:
            self.dialog.stop(tr("Another volume came on screen."))
        self._director.release()

    def enter_scene(self, scene):
        """A volume is on screen, perhaps the same one drawn again."""
        if scene == self._scene:
            return
        self._scene = scene
        if self.move_now.keyframes:
            if self._preset and not move_presets.PRESETS[self._preset].missing(self.scene()):
                self.move_now = move_presets.make(self._preset, self.scene())
            else:
                self.move_now = self.move_now.fitted_to(self._view.dims())
            self._undo.clear()
            self.t, self._chosen = 0.0, -1
        self._refresh()

    def shape_changed(self):
        """The user gave the time of this volume another shape, and so another size."""
        self._director.shape_changed()
        if not self.move_now.keyframes:
            return
        if self._preset and not move_presets.PRESETS[self._preset].missing(self.scene()):
            self.pause()
            self.move_now = move_presets.make(self._preset, self.scene())
        elif not self.move_now.uses("bend"):
            self.move_now = self.move_now.fitted_to(self._view.dims())
        self._refresh()

    def set_recording(self, on):
        """While the view is being recorded nothing can be rendered."""
        self._recording = on
        self._refresh()

    def scene(self):
        """What a ready-made move must know, seen through the video's frame."""
        view = self._view
        return move_presets.Scene(
            view.dims(), self._director.pose_in_view(), FRAMES[self.frame.currentText()],
            view.scan.is_available(), view.spacing(), view.least(), view.bend(),
            view.dims_with, view.time_line if view.bend() else None, view.pictures())

    # --- choosing a move ---------------------------------------------------------------------

    def use_preset(self, name):
        self.pause()
        if self._director.active and not self._director.camera_was_moved():
            self._director.release()  # start from the user's view, not from a moment of a move
        self._change(move_presets.make(name, self.scene()), preset=name)
        self._start_over()

    def load(self, name):
        self.pause()
        self._change(self.shelf().get(name).fitted_to(self._view.dims()))
        self._start_over()

    def _start_over(self):
        self._chosen = -1
        self._show(0.0)

    def ask_and_save(self):
        name, wanted = QInputDialog.getText(
            self, tr("Save move"), tr("Name of the move:"), text=self.move_now.name)
        name = name.strip()
        if not wanted or not name:
            return
        if self.shelf().get(name) is not None and QMessageBox.question(
                self, tr("Save move"), tr("Replace the saved move “{name}”?",
                                      name=name)) != QMessageBox.Yes:
            return
        try:
            self.save(name)
        except OSError as error:
            QMessageBox.warning(self, tr("Save move"), tr("The move can't be saved: {error}",
                                                          error=error.strerror or error))

    def save(self, name):
        """Keep the move, with the look of the scan if it has one."""
        move = replace(self.move_now, name=name)
        if move.uses("scan"):
            move = replace(move, look={**vars(self._view.scan.look), **move.look})
        self.shelf().save(move)
        self.move_now = replace(self.move_now, name=name)
        self._refresh()

    # --- time --------------------------------------------------------------------------------------

    def play(self):
        if not self.move_now.keyframes:
            self._refresh()
            return
        if self.t >= self.move_now.length - 1e-6:
            self.t = 0.0
        self._director.follow(self.move_now)
        self._began = self._clock() - self.t
        self._timer.start()
        self._refresh()

    def pause(self):
        if self._timer.isActive():
            self._timer.stop()
            self._refresh()

    def is_playing(self):
        return self._timer.isActive()

    def _tick(self):
        t = self._clock() - self._began
        if self.move_now.loop:
            t %= self.move_now.length
        elif t >= self.move_now.length:
            t = self.move_now.length
            self._timer.stop()
            self._refresh()
        self._show(t)

    def seek(self, t):
        """Look at a moment.

        After the last keyframe a view that was placed by hand stays: it's waiting
        to become the next one.
        """
        self.pause()
        self._chosen = self._keyframe_near(t)
        keyframes = self.move_now.keyframes
        if keyframes and (t <= keyframes[-1].t + _SAME
                          or not self._director.camera_was_moved()):
            self._show(t)
        else:
            self.t = t
            self._refresh()

    def choose(self, index):
        self.pause()
        self._chosen = index
        self._show(self.move_now.keyframes[index].t)

    def _show(self, t):
        self.t = t
        if self.move_now.keyframes:
            self._director.follow(self.move_now)
            self._director.show(t)
        if self._timer.isActive():
            self._chosen = self._keyframe_near(t) if self._chosen >= 0 else -1
            self._show_time()
        else:
            self._refresh()

    def _keyframe_near(self, t):
        return next((i for i, k in enumerate(self.move_now.keyframes)
                     if abs(k.t - t) <= _SAME), -1)

    # --- changing the move ----------------------------------------------------------------------------

    def _change(self, move, preset=None, remember=True):
        if remember:
            self._undo.append((self.move_now, self._preset))
            del self._undo[:-100]
        self.move_now, self._preset = move, preset

    def undo(self):
        if not self._undo:
            return
        self.pause()
        self.move_now, self._preset = self._undo.pop()
        self._chosen = -1
        self._show(min(self.t, self.move_now.length))

    def add_keyframe(self):
        """The view as it is now, at the line; then on to the next place."""
        self.pause()
        view, move = self._view, self.move_now
        self.t = t = round(self.t, 3)
        at = self._keyframe_near(t)
        if at >= 0:
            t = move.keyframes[at].t
        if move.dims is None:
            move = replace(move, dims=tuple(map(float, view.dims())))
        if t > move.length:
            move = replace(move, length=t)
        fill = view.spacing() is not None
        move = move.with_keyframe(Keyframe(
            t, self._director.pose_in_view(move.dims),
            view.scan.part() if view.scan.on else None,
            view.spacing(), view.opacity() if fill else None,
            move.keyframes[at].easing if at >= 0 else "Smooth", view.least(),
            view.bend()))
        self._change(move)
        if at < 0 and t >= move.keyframes[-1].t:
            self._director.follow(move)
            self._director.show(t)  # from here on we know whether the camera was moved
            self.t = min(t + _STEP, _LONGEST)
            if self.t > move.length:
                self.move_now = replace(move, length=self.t)
            self._chosen = -1
        else:
            self._chosen = self._keyframe_near(t)
        self._refresh()

    def copy_keyframe(self):
        if self._chosen < 0:
            return
        keyframe = self.move_now.keyframes[self._chosen]
        later = [k.t for k in self.move_now.keyframes if k.t > keyframe.t]
        end = later[0] if later else self.move_now.length
        t = keyframe.t + min(1.0, (end - keyframe.t) / 2)
        move = self.move_now
        if end - keyframe.t < 0.05:
            t = keyframe.t + 1.0
            move = replace(move, length=max(move.length, t))
        self._change(move.with_keyframe(replace(keyframe, t=t)))
        self.choose(self._keyframe_near(t))

    def delete_keyframe(self):
        if self._chosen < 0:
            return
        self.pause()
        self._change(self.move_now.without(self._chosen))
        self._chosen = -1
        self._refresh()

    def _begin_drag(self, copy):
        self._change(self.move_now)
        self._copying = copy
        self._drag_from = self.move_now
        self._drag_index = self._chosen

    def _drag(self, t):
        before, index = self._drag_from, self._drag_index
        if self._copying:
            if self._keyframe_time_taken(before, t):
                return
            move = before.with_keyframe(replace(before.keyframes[index], t=t))
        else:
            move = before.moved(index, t)
            if move is before:
                return
        self._change(move, remember=False)
        self._chosen = self._keyframe_near(round(t, 3))
        self._show(move.keyframes[self._chosen].t)

    @staticmethod
    def _keyframe_time_taken(move, t):
        return any(abs(k.t - t) < 2 * _SAME for k in move.keyframes)

    def _on_easing(self, name):
        if not self._updating and self._chosen >= 0:
            self._change(self.move_now.eased(self._chosen, name))
            self._show(self.t)

    def _on_length(self, seconds):
        if not self._updating:
            share = self.t / self.move_now.length
            self.pause()
            self._change(self.move_now.stretched(seconds))
            self.t = share * self.move_now.length
            self._refresh()

    def _on_loop(self, on):
        if not self._updating:
            self._change(replace(self.move_now, loop=on))
            self._refresh()

    def _on_frame(self, *_):
        """Another shape: a ready-made move has to keep the volume inside."""
        aspect = FRAMES[self.frame.currentText()]
        moment = self._director.active and not self._director.camera_was_moved()
        self._director.aspect = aspect
        self._view.safe_frame.show(aspect)
        if self.isVisible() and moment and not self.is_playing():
            if self._preset:
                self._director.release()
                self.move_now = move_presets.make(self._preset, self.scene())
            self._show(min(self.t, self.move_now.length))

    # --- showing it --------------------------------------------------------------------------------------

    def _refresh(self):
        move, some = self.move_now, bool(self.move_now.keyframes)
        self._updating = True
        self.title.setText(move.name if some else "")
        self.length.setValue(move.length)
        self.loop.setChecked(move.loop)
        allow(self.play_button, some, tr("Add a keyframe first, or take a ready-made move"))
        self.play_button.setChecked(self.is_playing())
        self.play_button.setIcon(transport_icon("pause" if self.is_playing() else "play"))
        chosen = 0 <= self._chosen < len(move.keyframes)
        first = tr("Click a keyframe on the line first")
        hold(self.easing_box, chosen, first)
        for button in (self.copy_button, self.delete_button):
            allow(button, chosen, first)
        if chosen:
            self.easing.setCurrentText(move.keyframes[self._chosen].easing)
        self.add_button.setText(tr("Replace Keyframe") if self._keyframe_near(self.t) >= 0
                                else tr("Add Keyframe"))
        allow(self.undo_button, bool(self._undo), tr("Nothing to undo"))
        self.render_button.setEnabled(not self._recording)
        self.render_button.setToolTip(
            tr("Stop the recording first") if self._recording
            else tr("Save a video of any size, without missing a picture"))
        self.hint.setVisible(not some)
        self._updating = False
        self._show_time()

    def _show_time(self):
        self.readout.setText(f"{self.t:.1f} / {self.move_now.length:.1f} s")
        self.timeline.show_move(self.move_now, self.t, self._chosen)

    # --- video ------------------------------------------------------------------------------------------------

    def open_dialog(self, kind=None):
        """Ask what to render; *kind* is a kind of file to begin with."""
        spinning, scanning = self._view.camera.is_spinning(), self._view.scan.player.is_playing()
        self.pause()
        self.dialog = RenderDialog(self._view, self._director, self, spinning, scanning,
                                   kind)
        self.dialog.finished.connect(self._dialog_closed)
        self.dialog.open()  # the timers behind it go on

    def _dialog_closed(self, _result):
        self.dialog.deleteLater()
        self.dialog = None

    def set_shape(self, aspect):
        """Show the frame of a video with this width by height."""
        self.frame.setCurrentText(min(FRAMES, key=lambda name: abs(FRAMES[name] - aspect)))

    def show_again(self, pose):
        """After a video: the moment that was in the view, seen from *pose*."""
        if self._director.active and self.isVisible():
            self._show(min(self.t, self.move_now.length))
            self._view.camera.jump(pose)
