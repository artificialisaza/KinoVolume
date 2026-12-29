"""Reads the sound of a film and hands it to the Lab.

Qt decodes it, with the FFmpeg that comes with PySide6.  ``listen`` is the work of a job and
belongs in a thread of its own: it waits for the decoder with a small event loop.
"""

import logging

import numpy as np

from lab import LabError
from lab.sound import RATE, Listener
from utils.language import tr

logger = logging.getLogger(__name__)

_MOST_CHANNELS = 8


class NoSound(LabError):
    """The film has no sound track, as a silent film."""


def listen(path, source, cache=None, progress=lambda done, total: None):
    """The :class:`~lab.sound.Sound` of a film; kept in *cache*, a ``SoundCache``.

    An exception in *progress* ends the work.  Raises :class:`NoSound` for a silent file.
    """
    known = cache.load(source) if cache is not None else None
    if known is not None:
        return known
    listener, total = None, max(1, round(source.frame_count / float(source.fps)))
    for start, samples in pieces(path):
        if listener is None:
            listener = Listener(source.frame_count, source.fps, samples.shape[1])
            if start > 0:                       # the sound begins after the picture
                listener.hear(np.zeros((start, samples.shape[1]), np.float32))
        listener.hear(samples)
        progress(min(total, (start + len(samples)) // RATE), total)
    if listener is None:
        raise NoSound(tr("This film has no sound"))
    sound = listener.finish()
    if cache is not None:
        cache.save(source, sound)
    return sound


def pieces(path, rate=RATE):
    """Yields ``(first sample, samples)``, *rate* a second, ``(n, channels)`` from -1 to 1."""
    from PySide6.QtCore import QEventLoop, QUrl
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat

    def decoder(channels=None):
        made = QAudioDecoder()
        if channels is not None:
            wanted = QAudioFormat()
            wanted.setSampleRate(rate)
            wanted.setChannelCount(channels)
            wanted.setSampleFormat(QAudioFormat.Float)
            made.setAudioFormat(wanted)
        made.setSource(QUrl.fromLocalFile(str(path)))
        ended = []
        loop = QEventLoop()
        made.bufferReady.connect(loop.quit)
        made.finished.connect(lambda: (ended.append(None), loop.quit()))
        made.error.connect(lambda error: (ended.append(error), loop.quit()))
        made.start()
        try:
            while True:
                if made.bufferAvailable():
                    yield made.read()
                elif ended:
                    break
                else:
                    loop.exec()
        finally:
            made.stop()
        if ended[0] is not None:
            logger.info("The sound of %s ends with: %s", path, made.errorString())
            if ended[0] == QAudioDecoder.FormatError:
                raise NoSound(tr("This film has no sound"))
            raise LabError(tr("The sound can't be read: {reason}", reason=made.errorString()))

    first = decoder()
    channels = next((piece.format().channelCount() for piece in first), 0)
    first.close()
    if not channels:
        return
    at = None
    for piece in decoder(min(channels, _MOST_CHANNELS)):
        shape = piece.format().channelCount()
        samples = np.frombuffer(bytes(piece.constData()), np.float32).reshape(-1, shape)
        if at is None:
            at = max(0, round(piece.startTime() * rate / 1e6))
        if len(samples):
            yield at, samples
            at += len(samples)
