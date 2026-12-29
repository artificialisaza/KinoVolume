"""Lists of words for tracks, kept as files so that films are described alike."""

import json
import os

from lab import LabError
from lab.coding import PALETTE
from lab.model import Category, Track
from utils.language import tr

FORMAT = "kinovolume-codebook"
VERSION = 1
SUFFIX = ".kvcodebook"

# (track, how it is meant, ((word, key, description), ...)).  Every word can be changed.
STARTER = (
    (tr("Shot scale"), tr("How much of the person or place the picture shows"), (
        (tr("Close-up"), "1", tr("A face or one object fills the picture")),
        (tr("Medium", sense="shot"), "2", tr("A person from about the waist up")),
        (tr("Long"), "3", tr("The whole person with the surroundings")),
        (tr("Extreme long"), "4", tr("The place; people are small or absent")),
        (tr("Extreme close-up"), "5", tr("A part of a face or object")))),
    (tr("Camera movement"), tr("What the camera does during the section"), (
        (tr("Still"), "1", tr("The camera doesn't move")),
        (tr("Pan or tilt"), "2", tr("It turns on the spot")),
        (tr("Travelling"), "3", tr("It moves through the place")),
        (tr("Zoom"), "4", tr("Only the lens changes")),
        (tr("Handheld"), "5", tr("It moves with the person who carries it")))),
)


def starter():
    """The codebook that comes with the app, as a document."""
    return {"format": FORMAT, "version": VERSION, "tracks": [
        {"name": name, "kind": "category", "description": about, "categories": [
            {"name": word, "key": key, "color": PALETTE[index % len(PALETTE)],
             "description": text} for index, (word, key, text) in enumerate(words)]}
        for name, about, words in STARTER]}


def to_document(project, track_ids=None):
    """The tracks of a project with their words, without any section of a film."""
    tracks = [track for track in project.tracks.values()
              if track.kind != "shots" and (track_ids is None or track.id in track_ids)]
    return {"format": FORMAT, "version": VERSION, "tracks": [
        {"name": track.name, "kind": track.kind, "description": track.note, "categories": [
            {"name": word.name, "key": word.key, "color": word.color, "description": word.note}
            for word in (project.categories[entry] for entry in track.categories)]}
        for track in tracks]}


def save(project, path, track_ids=None):
    document = to_document(project, track_ids)
    if not document["tracks"]:
        raise LabError(tr("There is no track to save yet"))
    partial = path + ".partial"
    try:
        with open(partial, "w", encoding="utf-8") as file:
            json.dump(document, file, ensure_ascii=False, indent=1)
        os.replace(partial, path)
    except OSError as error:
        raise LabError(tr("The codebook can't be saved: {value}",
                          value=error.strerror or error)) from None
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def load(path):
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
    except OSError as error:
        raise LabError(tr("The codebook can't be opened: {value}",
                          value=error.strerror or error)) from None
    except ValueError:
        document = None
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise LabError(tr("This isn't a KinoVolume codebook"))
    if document.get("version") != VERSION:
        raise LabError(tr("This codebook was saved by a newer KinoVolume"))
    return document


def add(history, document):
    """Put the tracks of a codebook in the project.

    A track with a name that is there already only gets the words it doesn't have yet:
    what was labelled stays as it is.  Returns the tracks.
    """
    result = []
    project = history.project
    try:
        with history.group(tr("Add codebook")):
            for entry in document["tracks"]:
                known = next((track for track in project.tracks.values()
                              if track.name == entry["name"]), None)
                if known is None:
                    known = Track(name=entry["name"], kind=entry.get("kind", "category"),
                                  note=entry.get("description", ""))
                    history.add(known)
                if known.kind == "category":
                    _add_words(history, known, entry.get("categories", ()))
                result.append(project.tracks[known.id])
    except (KeyError, TypeError, AttributeError) as error:
        raise LabError(tr("The codebook is incomplete ({error})", error=error)) from None
    return result


def _add_words(history, track, words):
    project = history.project
    known = {project.categories[entry].name for entry in track.categories}
    keys = {project.categories[entry].key for entry in track.categories}
    new = [Category(name=word["name"], color=word.get("color", ""),
                    key="" if word.get("key", "") in keys else word.get("key", ""),
                    note=word.get("description", ""))
           for word in words if word["name"] not in known]
    if new:
        history.add(*new)
        history.change(track.id, categories=(*track.categories, *(word.id for word in new)))
