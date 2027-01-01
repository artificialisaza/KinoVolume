"""Asks the user where the film of a result is."""

import os

from PySide6.QtWidgets import QFileDialog, QMessageBox

from utils.find_video import differences
from utils.language import tr


def ask_for_video(parent, info, folder):
    """Returns ``(path, note)``; the path is None if no film was chosen."""
    path, _ = QFileDialog.getOpenFileName(
        parent, tr("Locate {value}", value=info.get('filename') or tr('the video')), folder)
    if not path:
        return None, ""
    try:
        serious, other = differences(info, path)
    except ValueError:
        QMessageBox.warning(parent, tr("Video not opened"),
                            tr("{name} can't be opened as a video.",
                               name=os.path.basename(path)))
        return None, ""
    if serious and not confirm_other_film(parent, path, serious):
        return None, ""
    note = ", ".join(serious + other)
    return path, f"{os.path.basename(path)}: {note}" if note else ""


def confirm_other_film(parent, path, reasons):
    """Whether to use a film that seems to be another one."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setText(tr("{basename} isn't the same film.", basename=os.path.basename(path)))
    box.setInformativeText(
        tr("Compared with the film of this result, {join}. The frames may not belong to the "
           "places where they are shown.", join=' and '.join(reasons)))
    cancel = box.addButton(QMessageBox.Cancel)
    use = box.addButton(tr("Use Anyway"), QMessageBox.AcceptRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is use
