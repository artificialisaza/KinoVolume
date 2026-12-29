"""Saves the pictures of the page “Pictures”: all on one sheet, or each as a file.

Works from plain data, beside the window, and reads the films again with many more frames.
"""

import csv
import os
from dataclasses import dataclass, replace

import cv2
from PIL import Image, PngImagePlugin

from config import APP_NAME, APP_VERSION
from export import comparison_sheet
from export.comparison_sheet import GRID, Entry, Sheet
from lab import LabError, pictures
from lab.package import file_name
from lab.units import clock
from models.video_source import VideoSource
from ui.lab.picture_loader import Wanted
from utils.language import counted, tr

SHEET_FRAMES = 300              # of each section, for a sheet
_COLUMNS = "file", "film", "name", "words", "start_frame", "end_frame", "start", "length_s"


@dataclass(frozen=True)
class Part:
    """A section to save; *wanted* says how its picture is made, with no limit of width."""

    wanted: Wanted
    film: str
    name: str
    size: tuple                 # width and height of the film
    words: tuple = ()
    details: str = ""           # for under the picture
    values: tuple = ()          # ``(name of the column, value)`` for the table


def make_all(parts, width, most, progress):
    """``(Part, Made)`` one after the other, reading each film as few times as possible."""
    source, path, done = None, None, 0
    total = sum(len(part.wanted.making(most).frames) for part in parts)
    try:
        for part in parts:
            work = replace(part.wanted, width=width).making(most)
            if part.wanted.path != path:
                if source is not None:
                    source.close()
                source, path = None, part.wanted.path
                source = VideoSource(path)
            for frame in work.frames:
                progress(done, total)
                work.take(frame, source.get_frame(frame))
                done += 1
            made = work.result()
            if made is None:
                raise LabError(tr("“{name}” can't be read from “{basename}”", name=part.name,
                                  basename=os.path.basename(path)))
            yield part, made
    finally:
        if source is not None:
            source.close()


def save_sheet(parts, path, sheet, width, own_scale=False, progress=lambda done, total: None):
    """All on one page.  *sheet* has the title and what else is set, but no entries."""
    empty = replace(sheet, layout=GRID, entries=tuple(Entry(part.name) for part in parts))
    columns = comparison_sheet.grid_columns(empty)
    wide = max(16, round(width / columns))
    found = [(part, _light(made, wide)) for part, made in make_all(
        parts, wide, SHEET_FRAMES, lambda done, total: progress(done, total + 1))]
    top = None
    if found[0][1].heat is not None and not own_scale:
        top = pictures.scale_end([made.strongest() for _, made in found])
    entries = []
    for part, made in found:
        details = part.details
        if made.heat is not None and top is None:
            end = pictures.percent(pictures.scale_end([made.strongest()]))
            details = " · ".join(filter(None, (details, tr("colours to {end}", end=end))))
        entries.append(Entry(part.name, details, picture=made.painted(top)))
    bar = None if top is None else (pictures.scale_colors(16), "0", pictures.shared_end(top))
    return comparison_sheet.save(
        replace(sheet, layout=GRID, entries=tuple(entries), bar=bar), path, width)


def _light(made, width):
    """The same with a map that is no larger than it will be drawn: there can be many."""
    if made.heat is None or made.heat.shape[1] <= width:
        return made
    high = max(1, round(made.heat.shape[0] * width / made.heat.shape[1]))
    return replace(made, heat=cv2.resize(made.heat, (width, high), interpolation=cv2.INTER_AREA))


def save_each(parts, folder, name, own_scale=False, progress=lambda done, total: None):
    """A folder with a picture of each section, as large as the film, and one table."""
    target = os.path.join(folder, name)
    number = 1
    while os.path.exists(target):
        number += 1
        target = os.path.join(folder, f"{name} {number}")
    partial = os.path.join(folder, f".{os.path.basename(target)}.partial")
    try:
        os.makedirs(partial)
        _write_all(parts, partial, own_scale, progress)
        os.rename(partial, target)
    except BaseException:           # also when it was cancelled
        _remove(partial)
        raise
    return target


def _write_all(parts, folder, own_scale, progress):
    moving = parts[0].wanted.kind in pictures.MAPS
    top = None
    if moving and not own_scale:    # it must be known before the first is painted
        top = pictures.scale_end([made.strongest() for _, made in make_all(
            parts, 320, pictures.QUICK, lambda done, total: progress(done, 10 * total))])
    names = _names(parts)
    rows = []
    for (part, made), file in zip(make_all(parts, None, pictures.THOROUGH, progress), names,
                                  strict=True):
        end = None if not moving else top or pictures.scale_end([made.strongest()])
        info = PngImagePlugin.PngInfo()
        info.add_itxt("Description", _about(part, made, end))
        info.add_text("Software", f"{APP_NAME} {APP_VERSION}")
        Image.fromarray(made.painted(end)).save(os.path.join(folder, file), "PNG", pnginfo=info)
        wanted = part.wanted
        row = {"file": file, "film": part.film, "name": part.name, "words": "; ".join(part.words),
               "start_frame": wanted.start, "end_frame": wanted.end - 1,
               "start": clock(wanted.start, wanted.fps),
               "length_s": round((wanted.end - wanted.start) / wanted.fps, 3),
               **dict(part.values)}
        if moving:
            row |= {"scale_end": end, "strongest_change": round(made.strongest(), 5),
                    "mean_change": round(float(made.heat.mean()), 5)}
        rows.append(row)
    columns = [*_COLUMNS, *(name for name in rows[0] if name not in _COLUMNS)]
    with open(os.path.join(folder, "pictures.csv"), "w", newline="", encoding="utf-8-sig") as out:
        table = csv.DictWriter(out, columns, restval="")
        table.writeheader()
        table.writerows(rows)


def _names(parts):
    """A file name for each, in the order that is shown."""
    digits = max(2, len(str(len(parts))))
    return [f"{number:0{digits}d} {file_name(part.name)}.png"
            for number, part in enumerate(parts, 1)]


def _about(part, made, end):
    wanted = part.wanted
    text = (tr("{title}. {film}, frames {start} to {value}. ",
               title=pictures.KINDS[wanted.kind].title, film=part.film, start=wanted.start,
               value=wanted.end - 1))
    if made.heat is None:
        return text + counted(made.looked_at, "Made from 1 frame.", "Made from {n} frames.")
    return text + (tr("Average change in 1/12 s of {looked_at} pairs of frames; the brightest "
                      "colour is {percent} of the way from black to white.",
                      looked_at=made.looked_at, percent=pictures.percent(end)))


def _remove(folder):
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            os.remove(os.path.join(folder, name))
        os.rmdir(folder)
