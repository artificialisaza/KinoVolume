"""Menus made from the lists of ``ui/commands.py``."""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction


def ask(view, name):
    """Whether *view* can do that now, and the reason why not."""
    if view is None:
        return False, ""
    return view.can(name), view.why_not(name)


class StaysHere(QObject):
    """Keeps lines in the menu they were put in.

    A Mac judges by the first word: "Settings at the Left" would go to the menu of the program,
    and "Cut" would be the one of texts.  Lines that do belong there say so themselves.
    """

    def watch(self, menu):
        menu.installEventFilter(self)
        for action in menu.actions():
            self._keep(action)

    def eventFilter(self, _menu, event):
        if event.type() == QEvent.ActionAdded:
            self._keep(event.action())
        return False

    def _keep(self, action):
        if action.menuRole() == QAction.TextHeuristicRole:
            action.setMenuRole(QAction.NoRole)
        if action.menu() is not None:
            self.watch(action.menu())


class CommandMenu(QObject):
    """Fills one menu, and asks the views how things stand whenever it opens."""

    def __init__(self, menu):
        super().__init__(menu)          # so that it lasts as long
        self.menu = menu
        menu.setToolTipsVisible(True)
        self._fresh = []                # called before the menu is seen
        self._keyed = []
        menu.aboutToShow.connect(self.refresh)
        menu.aboutToHide.connect(self.free_keys)

    def refresh(self):
        for renew in self._fresh:
            renew()

    def free_keys(self):
        """A key has to work also when things changed since the menu was open.

        What can't be done is left alone by the button that its line stands for.
        """
        for action in self._keyed:
            action.setEnabled(True)

    def commands(self, commands, view, otherwise="", does=None):
        """Lines for *commands*.

        *view* returns who carries them out, or None while it isn't on screen; *otherwise* is the
        reason that is given then.  *does* goes on instead, from anywhere.
        """
        return [self._command(command, view, otherwise, does) for command in commands]

    def _command(self, command, view, otherwise, does):
        text = command.line or command.text
        text = f"{text}  ({command.key})" if command.key else text
        action = QAction(text, self.menu)
        action.setCheckable(command.checks)
        action.triggered.connect(
            lambda _=False: does(command.name) if does else view().do(command.name))
        self.menu.addAction(action)

        def renew():
            shown = view()
            able, reason = ask(shown, command.name)
            action.setEnabled(able or (does is not None and shown is None))
            action.setToolTip((command.tip or command.text) if action.isEnabled()
                              else reason or otherwise)
            if command.checks:
                action.setChecked(shown is not None and shown.is_on(command.name))
        self._fresh.append(renew)
        return action

    def add(self, text, does, able=None, checked=None, tip="", key=None):
        """A line of its own.  *able* returns ``(whether, why not)``."""
        action = QAction(text, self.menu)
        action.triggered.connect(lambda _=False: does())
        if key is not None:
            action.setShortcut(key)
            self._keyed.append(action)
        self.menu.addAction(action)
        if checked is not None:
            action.setCheckable(True)
            self._fresh.append(lambda: action.setChecked(checked()))
        if able is not None:
            def renew():
                on, reason = able()
                action.setEnabled(on)
                action.setToolTip(tip or text if on else reason)
            self._fresh.append(renew)
        elif tip:
            action.setToolTip(tip)
        return action

    def line(self):
        self.menu.addSeparator()
