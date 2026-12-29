"""Listens for speech and music in a film, with YAMNet on this computer.

``find`` is the work of a job.  It gives the scores of the two kinds for each half second;
``lab.speech_music`` makes sections of them, so another sensitivity needs no second listening.
"""

import os
import zipfile

import numpy as np

from lab import speech_music
from lab.features import FeatureCache
from processing import models
from processing.sound_reader import NoSound, pieces
from utils.language import tr

RATE = 16_000                               # what the model was trained with
_STEP = round(speech_music.STEP * RATE)     # samples from one score to the next
_HEARS = 15_600                             # samples that one score needs
_AT_ONCE = 120                              # scores: about a minute
_FETCHING = 0.3                             # of the bar, while the model is fetched


def find(path, source, cache=None, progress=lambda done, total: None):
    """``(n, 2)`` scores of a film, speech and music; kept in *cache*, a ``ScoreCache``.

    The model is fetched first if it isn't here.  An exception in *progress* ends the work.
    Raises :class:`~processing.sound_reader.NoSound` for a silent file.
    """
    known = cache.load(source) if cache is not None else None
    if known is not None:
        return known
    before = 0.0
    if not models.is_here(models.YAMNET):
        before = _FETCHING
        models.fetch(models.YAMNET,
                     lambda done, total: progress(round(1000 * before * done / total), 1000))
    seconds = max(1.0, source.frame_count / float(source.fps))

    def heard(samples):
        share = min(1.0, samples / RATE / seconds)
        progress(round(1000 * (before + (1 - before) * share)), 1000)

    scores = listen(_mono(path), _model(), heard)
    if scores is None:
        raise NoSound(tr("This film has no sound"))
    if cache is not None:
        cache.save(source, scores)
    return scores


def listen(sound, model, heard=lambda samples: None):
    """The scores of *sound*, an iterable of samples, or None if it is empty.

    *model* takes samples and gives ``(n, 521)``.  The film goes through it in parts that
    overlap as its own windows do, so the parts leave no trace in the result.
    """
    size = _HEARS + (_AT_ONCE - 1) * _STEP
    waiting, count, done, found = [], 0, 0, []

    def take(samples):
        # The model pads what it gets, sometimes with a window that only hears silence
        full = (len(samples) - _HEARS) // _STEP + 1
        found.append(speech_music.columns(model(samples)[:full]))

    for samples in sound:
        waiting.append(samples)
        count += len(samples)
        while count >= size:
            joined = np.concatenate(waiting)
            take(joined[:size])
            waiting, count = [joined[_AT_ONCE * _STEP:]], count - _AT_ONCE * _STEP
            done += _AT_ONCE * _STEP
            heard(done)
    if not count and not found:
        return None
    rest = np.concatenate(waiting)
    if len(rest) >= _HEARS or not found:    # else its last bit was heard already
        take(np.pad(rest, (0, max(0, _HEARS - len(rest)))))
    return np.concatenate(found)


def _mono(path):
    first = True
    for start, samples in pieces(path, RATE):
        if first and start:                 # the sound begins after the picture
            yield np.zeros(start, np.float32)
        first = False
        yield samples.mean(axis=1, dtype=np.float32)


def _model():
    import onnxruntime
    session = onnxruntime.InferenceSession(models.path_of(models.YAMNET),
                                           providers=["CPUExecutionProvider"])
    name = session.get_inputs()[0].name
    return lambda samples: session.run(None, {name: samples.astype(np.float32)})[0]


class ScoreCache(FeatureCache):
    """Files with these scores, beside those with the features and found the same way."""

    @staticmethod
    def file_name(source):
        return f"{source.fingerprint[:16]}-{speech_music.METHOD.replace('/', '-')}.npz"

    def load(self, source):
        for folder in self.folders:
            try:
                with np.load(os.path.join(folder, self.file_name(source))) as file:
                    if str(file["fingerprint"]) == source.fingerprint:
                        return file["scores"]
            except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
                continue                    # not there, or damaged
        return None

    def save(self, source, scores):
        self._write(self.file_name(source), fingerprint=source.fingerprint, scores=scores)
