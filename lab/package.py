"""The research package: a folder that can be published with an article or a thesis.

It holds the project, all tables, the charts with what they were drawn from, and what
the numbers mean.  It never holds the film, pictures from it, or places on this computer.
"""

import json
import os
import platform
import re
import shutil
from contextlib import contextmanager, suppress
from dataclasses import asdict, replace
from importlib import metadata

from config import APP_NAME, APP_VERSION
from lab import LabError, charts, methods, store, tables
from lab.features import FeatureCache
from lab.model import now
from lab.sound import MEASURES, SoundCache, SoundSettings
from lab.wording import unit_name
from utils.language import tr

CHART_FORMATS = ("svg", "pdf", "png")
_LIBRARIES = ("numpy", "opencv-python-headless", "opencv-python", "matplotlib")
_PATH = re.compile(r"/Users/[^/\s]+|/home/[^/\s]+|\b[A-Za-z]:\\\\?[^\s\\]+")
_TEXT = (".csv", ".tsv", ".json", ".txt", ".svg", store.SUFFIX)

FILES = {
    "observations": tr("Sections with their words and notes, and measurements. A measurement has "
                       "one row for each of its values; rows with the same item_id belong "
                       "together."),
    "shots": tr("All shots, with the mean of each measure."),
    "groups": tr("The sections of each group, across all films. A group is called a theme in the "
                 "names of the columns."),
    "topics": tr("Every section that has a word, a label or a group, under that name, in all "
                 "films. What has several names has several rows. The charts of words are drawn "
                 "from it."),
    "matrix": tr("One row for each {unit}, one column for each measure ({combine} of its frames), "
                 "word and group (the share of the row that it covers, 0 to 1). Words that aren't "
                 "coded in a row are blank, not 0."),
    "timeseries": tr("The measures of every single frame."),
    "films": tr("The films. The fingerprint tells whether another file is the same one."),
}

COLUMNS = {
    "source_id": tr("Film; the same in all tables"),
    "film_title": tr("Title of the film, or the name of its file"),
    "file_name": tr("Name of the file, without its folder"),
    "director": "", "year": "", "archive": tr("Where the copy comes from"),
    "fps": tr("Frames per second"), "frame_count": tr("Number of frames"),
    "width_px": tr("Width in pixels"), "height_px": tr("Height in pixels"),
    "pixel_aspect": tr("Width of a pixel divided by its height"),
    "times_are_approximate": tr("yes: the film has no steady frame rate"),
    "fingerprint": tr("Calculated from the content of the file"),
    "item_id": tr("Section, shot or measurement"), "shot_id": tr("Shot"),
    "unit_id": tr("Shot, section or stretch of time of this row"), "theme_id": tr("Group"),
    "track_id": tr("Track"),
    "category_id": tr("Word of a track"), "id": tr("Track, word or group"),
    "type": tr("annotation (a section with a word or text), or the kind of measurement"),
    "track": tr("Aspect that was followed, such as shot scale"),
    "category": tr("Word of the track"),
    "track_kind": tr("category (fixed words) or text"),
    "start_frame": tr("First frame, counted from 0"),
    "end_frame": tr("First frame that does not belong to it any more"),
    "start_s": tr("Beginning in seconds"), "end_s": tr("End in seconds"),
    "duration_s": tr("Length in seconds"),
    "start_timecode": tr("Beginning as hours:minutes:seconds:frames, without dropped frames"),
    "end_timecode": tr("End, in the same way"),
    "frame": tr("Frame, counted from 0"), "time_s": tr("Its time in seconds"),
    "measure": tr("What the value is"), "value": "", "unit": tr("Unit of the value"),
    "uncertainty": tr("The value can be so much higher or lower, from the pixels and layers it was "
                      "read from; not a statistical error"),
    "method": tr("Way of calculating, with its version"),
    "x": tr("Pixels from the left"), "y": tr("Pixels from the top"), "width": tr("In pixels"),
    "height": tr("In pixels"), "geometry": tr("Where it was measured, as JSON"),
    "number": tr("Place in the film, from 1"),
    "transition": tr("How the shot begins: cut or fade"),
    "origin": tr("auto (found by the program) or manual (made or confirmed by a person)"),
    "confidence": tr("How sure the program was of the section, or of the cut at the beginning of the "
                     "shot, 0 to 1. Not a probability"),
    "partial": tr("yes: it begins or ends where the film was not analysed, so it may be longer"),
    "found_at_frame": tr("Where the program saw the cut; blank: it did not"),
    "topic_id": tr("Word, label or group"), "topic": tr("Its name"),
    "theme": tr("Name of the group"), "code": tr("Short sign of the group"),
    "color": tr("Colour in the app"), "key": tr("Key in the app"),
    "member": tr("Number of the section in the group"),
    "member_type": tr("span (a stretch of its own), or what the section refers to"),
    "share_of_film_percent": tr("Length in percent of the whole film"),
    "kind": tr("track, category or group"), "name": "", "description": tr("What It Means"),
    "label": tr("Short text of the researcher"), "note": tr("Longer text of the researcher"),
    "tags": tr("Words, separated by semicolons"), "created": tr("When, in UTC"),
    "modified": tr("When it was last changed, in UTC"),
}


def snapshot(project):
    """A copy for work in the background, during which the project may change."""
    return store.from_document(json.loads(json.dumps(store.to_document(project))))


def write_charts(project, series, specs, folder, formats=CHART_FORMATS, dpi=300, sounds=None,
                 progress=lambda done, total: None):
    """Save charts in *folder* and return the paths.  *specs*: ``(title, spec)``.

    A file that is there already keeps its name; the new one gets a number.
    """
    from lab import figures
    steps = _Steps(progress, len(specs) * len(formats))
    with _all_or_nothing() as saved:
        for title, spec in specs:
            drawn = figures.figure(spec, charts.tables_for(project, series, spec, sounds))
            for ending in formats:
                steps.next()
                path = _free(folder, file_name(title), f".{ending}")
                figures.save(drawn, path, dpi)
                saved.append(path)
    return saved


def write_tables(project, series, names, folder, ending="csv", unit="shot", combine="mean",
                 scale="none", yes_no=False, progress=lambda done, total: None):
    """Save the tables called *names* in *folder* and return the paths."""
    makers = tables_of(project, series, unit, combine)
    makers["matrix"] = lambda: tables.scaled(tables.matrix(
        project, unit, series, yes_no, combine=combine), scale)
    steps = _Steps(progress, len(names))
    with _all_or_nothing() as saved:
        for name in names:
            steps.next()
            path = _free(folder, name, f".{ending}")
            tables.write(makers[name](), path)
            saved.append(path)
    return saved


@contextmanager
def _all_or_nothing():
    """A list for the paths of what was saved; if the work ends early they are deleted."""
    saved = []
    try:
        yield saved
    except BaseException:
        for path in saved:
            with suppress(OSError):
                os.remove(path)
        raise


def write_package(project, features, folder, view_state=None, series=None, formats=CHART_FORMATS,
                  dpi=300, unit="shot", combine="mean", sounds=None,
                  progress=lambda done, total: None):
    """Make the package in *folder* and return where it is.

    *features* is film -> :class:`~lab.features.Features`, *sounds* is film ->
    :class:`~lab.sound.Sound`, *series* is both as the tables take it.  Nothing incomplete
    stays behind if it is cancelled or fails.
    """
    from lab import figures             # with matplotlib
    project = snapshot(project)
    for volume in list(project.volumes.values()):
        project.volumes[volume.id] = replace(volume, result_folder="")
    if view_state is not None:
        project.view_state = view_state
    series, sounds = series or {}, sounds or {}
    name = file_name(project.title or tr("Lab project"))
    path = _free(folder, tr("{name} package", name=name))
    partial = path + ".partial"
    steps = _Steps(progress, len(tables_of(project, {}, unit, combine)) + len(formats)
                   * len(project.charts) + 2)
    try:
        shutil.rmtree(partial, ignore_errors=True)
        for inside in ("tables", "charts"):
            os.makedirs(os.path.join(partial, inside))
        found = tables_of(project, series, unit, combine)
        for table_name, make in found.items():
            steps.next()
            place = "" if table_name == "codebook" else "tables"
            tables.write(make(), os.path.join(partial, place, f"{table_name}.csv"))
        listed = []
        for number, chart in enumerate(project.charts.values(), 1):
            stem = f"{number:02d} {file_name(charts.title_of(chart))}"
            listed.append((stem, charts.title_of(chart)))
            _write_json(chart.spec, os.path.join(partial, "charts", stem + ".json"))
            drawn = figures.figure(
                chart.spec, charts.tables_for(project, series, chart.spec, sounds))
            for ending in formats:
                steps.next()
                figures.save(drawn, os.path.join(partial, "charts", f"{stem}.{ending}"), dpi)
        steps.next()
        own = os.path.join(partial, name + store.SUFFIX)
        store.save(project, own)
        cache, heard = FeatureCache(own), SoundCache(own)
        cache.folders = heard.folders = cache.folders[1:]       # only the one beside the project
        for source in project.sources.values():
            if source.id in features and features[source.id].done.any():
                cache.save(source, features[source.id])
            if source.id in sounds:
                heard.save(source, sounds[source.id])
        _write_json(versions(project, features, unit, combine, sounds),
                    os.path.join(partial, "versions.json"))
        _write_text(methods.text(), os.path.join(partial, "method notes.txt"))
        _write_text(readme(project, name, listed, unit, combine),
                    os.path.join(partial, "README.txt"))
        steps.next()
        os.replace(partial, path)
    except OSError as error:
        raise LabError(tr("The package can't be saved: {value}",
                          value=error.strerror or error)) from None
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return path


class _Steps:
    def __init__(self, progress, total):
        self._progress, self._total, self._done = progress, total, 0

    def next(self):
        self._progress(self._done, self._total)
        self._done += 1


def tables_of(project, series, unit="shot", combine="mean"):
    """Name of the file -> a function that makes the table."""
    return {
        "observations": lambda: tables.observations(project),
        "shots": lambda: tables.shots(project, series),
        "groups": lambda: tables.themes(project, series),
        "topics": lambda: tables.topics(project, features=series),
        "matrix": lambda: tables.matrix(project, unit, series, combine=combine),
        "timeseries": lambda: tables.timeseries(project, series),
        "films": lambda: tables.films(project),
        "codebook": lambda: tables.codebook(project),
    }


def _unit(project, unit):
    """The same for programs: what the file calls it, whatever language is spoken."""
    if unit in project.tracks:
        return f"section of “{project.tracks[unit].name}”"
    return "shot" if unit == "shot" else f"{unit:g} seconds"


def unit_title(project, unit):
    """What a row of the matrix is."""
    if unit in project.tracks:
        return tr("section of “{name}”", name=project.tracks[unit].name)
    return tr("shot") if unit == "shot" else tr("{unit:g} seconds", unit=unit)


def readme(project, name, listed, unit="shot", combine="mean"):
    """What is in the package, and every column with its unit."""
    lines = [project.title or tr("Lab project"), "=" * len(project.title or tr("Lab project")), ""]
    if project.researcher:
        lines.append(tr("By {researcher}", researcher=project.researcher))
    lines += [tr("Made with {app_name} {app_version}, {value}", app_name=APP_NAME,
                 app_version=APP_VERSION, value=now()[:10]), "",
              tr("The films themselves are not in this folder:")]
    for source in project.sources.values():
        about = ", ".join(filter(None, (source.director, str(source.year or ""), source.archive)))
        lines.append(tr("  - {title}{value}: {name}, {width} x {height}, {float:.6g} frames per "
                        "second, {frame_count} frames", title=source.title,
                        value=f' ({about})' if about else '', name=source.name, width=source.width,
                        height=source.height, float=float(source.fps),
                        frame_count=source.frame_count))
    lines += ["", tr("FILES"), "",
              f"{name}{store.SUFFIX}", tr("    The project. KinoVolume opens it with everything "
                                          "in it, also without the films."),
              f"{name} analysis/", tr("    The measures of each frame, for KinoVolume."),
              "codebook.csv", tr("    What each track, word and group means."),
              "method notes.txt", tr("    How each number is calculated, and when it misleads."),
              "versions.json", tr("    Versions and settings that the numbers depend on.")]
    for table_name, words in FILES.items():
        lines += [f"tables/{table_name}.csv", "    " + words.format(
            unit=unit_title(project, unit), combine=tr(combine, sense="combine"))]
    for stem, title in listed:
        lines += [f"charts/{stem}", tr("    {title}. The .json file says how it was drawn.",
                                       title=title)]
    lines += ["", tr("ABOUT THE TABLES"), "",
              tr("UTF-8 text, separated by commas, with a point in decimal numbers."),
              tr("A blank cell means “not known”. It never means 0."),
              tr("Texts that begin with = + - or @ have a ' before them, so that a spreadsheet "
                 "does not"), tr("calculate them."), "", tr("COLUMNS"), ""]
    for column, words in COLUMNS.items():
        lines.append(f"{column}: {words}" if words else column)
    for feature_name, feature in MEASURES.items():
        lines.append(tr("{feature_name}: {label}, {unit}. See the method notes",
                        feature_name=feature_name, label=feature.label,
                        unit=unit_name(feature.unit)))
    lines += [tr("track=word: Share of the row in which the word applies, 0 to 1"),
              tr("theme=group: Share of the row that is in the group, 0 to 1"), "",
              tr("TO CITE"), "", methods.CITATION, ""]
    return "\n".join(lines)


def versions(project, features, unit="shot", combine="mean", sounds=()):
    """What the numbers depend on, apart from the films."""
    found = {}
    for library in _LIBRARIES:
        try:
            found[library] = metadata.version(library)
        except metadata.PackageNotFoundError:   # not part of this build
            continue
    return {
        "program": APP_NAME, "version": APP_VERSION, "made": now(),
        "format_of_the_project": store.VERSION, "format_of_the_charts": charts.VERSION,
        "python": platform.python_version(), "system": platform.system(), "libraries": found,
        "matrix": {"one_row_for": _unit(project, unit), "values_are": combine},
        "analysis": {source.title: {**asdict(features[source.id].settings),
                                    "frames_analysed": int(features[source.id].done.sum()),
                                    "frames": source.frame_count}
                     for source in project.sources.values() if source.id in features},
        "analysis_of_the_sound": {source.title: asdict(SoundSettings())
                                  for source in project.sources.values() if source.id in sounds},
        "settings_of_the_project": project.analysis_settings,
        "ways_of_measuring": sorted({item.method for item in project.measurements.values()
                                     if item.method}),
    }


def personal_paths(folder):
    """Places on a computer that are named in the files, such as in a note.

    The program writes none.  ``[(file, the place)]``, for the user to look at.
    """
    found = []
    for place, _, names in os.walk(folder):
        for name in sorted(names):
            if name.endswith(_TEXT):
                path = os.path.join(place, name)
                with open(path, encoding="utf-8") as file:
                    found += [(os.path.relpath(path, folder), match)
                              for match in sorted(set(_PATH.findall(file.read())))]
    return sorted(found)


def file_name(title):
    """The title as a name that every system takes."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    return re.sub(r"\s+", " ", name).strip(" .")[:60].strip(" .") or tr("Untitled")


def _free(folder, name, ending=""):
    number, path = 1, os.path.join(folder, name + ending)
    while os.path.exists(path):
        number += 1
        path = os.path.join(folder, f"{name} {number}{ending}")
    return path


def _write_json(content, path):
    _write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", path)


def _write_text(text, path):
    with open(path, "w", encoding="utf-8", newline="\n") as file:
        file.write(text)
