"""Models that find things in sound and pictures: where they come from, and fetching them.

Small ones come with the app, in ``resources/models``.  A larger one is fetched when somebody
asks for what it does, once, and then stays in the cache folder; nothing of the film is sent
anywhere.  Each is pinned to one version, and what arrives must have its exact contents.
"""

import hashlib
import logging
import os
import tempfile
from contextlib import closing
from dataclasses import dataclass

from config import DETECTION_MODEL_CACHE_DIR
from lab import LabError
from utils.language import tr
from utils.paths import resource_path

logger = logging.getLogger(__name__)

_QUIET_FOR = 30_000             # ms without a byte before it gives up
_BEAT = 200                     # ms
_FAST = ("CoreMLExecutionProvider", "CUDAExecutionProvider", "DmlExecutionProvider")


@dataclass(frozen=True)
class Model:
    """One file.  *page* is where people can read about it."""

    name: str
    file: str
    url: str
    page: str
    sha256: str
    size: int                   # bytes
    licence: str

    @property
    def host(self):
        return self.page.split("/")[2]

    @property
    def megabytes(self):
        return max(0.1, round(self.size / 1e6, 1))


_REMBG = "https://github.com/danielgatis/rembg"

U2NETP = Model(
    "u2netp", "u2netp.onnx", f"{_REMBG}/releases/download/v0.0.0/u2netp.onnx", _REMBG,
    "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8", 4_574_861, "Apache 2.0")
U2NET = Model(
    "u2net", "u2net.onnx", f"{_REMBG}/releases/download/v0.0.0/u2net.onnx", _REMBG,
    "8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491", 175_997_641, "Apache 2.0")
YAMNET = Model(
    "YAMNet", "yamnet-f25b741c.onnx",
    "https://huggingface.co/audiomagic/yamnet-onnx/resolve/"
    "f25b741c2f0bdc6d7e6db24b5fddda23347dbafd/yamnet.onnx",
    "https://huggingface.co/audiomagic/yamnet-onnx",
    "d3835ffbbd4a1bb3e777f0ca217b5007907f5171dd5d17c4236b95b2af8f908e", 16_093_355, "Apache 2.0")

_ZOO = "https://github.com/opencv/opencv_zoo"

YUNET = Model(
    "YuNet", "yunet_2023mar.onnx",
    f"{_ZOO}/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    f"{_ZOO}/tree/main/models/face_detection_yunet",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232_589, "MIT")
NANODET = Model(
    "NanoDet", "nanodet_2022nov.onnx",
    f"{_ZOO}/raw/main/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx",
    f"{_ZOO}/tree/main/models/object_detection_nanodet",
    "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186", 3_800_954, "Apache 2.0")
YOLOX = Model(
    "YOLOX-S", "yolox_s_2022nov.onnx",
    f"{_ZOO}/raw/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx",
    f"{_ZOO}/tree/main/models/object_detection_yolox",
    "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063", 35_858_002, "Apache 2.0")


def path_of(model):
    """Where a model is, or where it would be put."""
    inside = resource_path("models", model.file)
    if os.path.isfile(inside):
        return inside
    return os.path.join(os.path.expanduser(DETECTION_MODEL_CACHE_DIR), model.file)


def is_here(model):
    return os.path.isfile(path_of(model))


def is_fetched(model):
    """Whether it lies in the cache folder: only then it can be deleted."""
    return is_here(model) and path_of(model) != resource_path("models", model.file)


def delete(model):
    """Take a fetched model away; it can be fetched again.  Those of the app stay."""
    if is_fetched(model):
        try:
            os.unlink(path_of(model))
        except OSError:
            logger.warning("Could not delete %s", path_of(model))


def fetch(model, progress=lambda done, total: None):
    """The path of a model, fetched first if it isn't here.

    Belongs in a thread of its own: it waits with a small event loop.  An exception in
    *progress* ends it, and nothing half-fetched stays behind.
    """
    path = path_of(model)
    if os.path.isfile(path):
        return path
    logger.info("Fetching %s from %s", model.name, model.url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, partial = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".part")
    try:
        found = hashlib.sha256()
        with os.fdopen(handle, "wb") as file, closing(download(model.url)) as pieces:
            for piece, done, total in pieces:
                file.write(piece)
                found.update(piece)
                progress(min(done, model.size), total or model.size)
        if found.hexdigest() != model.sha256:
            raise LabError(tr("What arrived isn't {name}, so it wasn't kept. Try again, or fetch "
                              "it by hand from {page}", name=model.name, page=model.page))
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.unlink(partial)
    return path


def ready(model, progress, share=0.3):
    """Fetch a model that isn't here yet; gives the *progress* for the work that follows.

    *share* is the part of the bar that the fetching takes.
    """
    if is_here(model):
        return progress
    fetch(model, lambda done, total: progress(round(1000 * share * done / total), 1000))
    return lambda done, total: progress(
        round(1000 * (share + (1 - share) * done / total)), 1000)


def network(model, fast=False):
    """What runs a model.  *fast*: on the graphics or neural part of the computer, if it can."""
    import onnxruntime
    quiet = onnxruntime.SessionOptions()
    quiet.log_severity_level = 3            # else some write pages about how they were made
    here = onnxruntime.get_available_providers()
    providers = [name for name in _FAST if name in here] if fast else []
    return onnxruntime.InferenceSession(path_of(model), quiet,
                                        providers=[*providers, "CPUExecutionProvider"])


def download(url):
    """Yields ``(bytes, how many so far, how many in all or 0)``, a few times a second.

    Qt fetches it: it knows the certificates of the system, also in the packaged app.
    """
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

    manager, loop = QNetworkAccessManager(), QEventLoop()
    request = QNetworkRequest(QUrl(url))
    request.setTransferTimeout(_QUIET_FOR)
    reply = manager.get(request)
    reply.readyRead.connect(loop.quit)
    reply.finished.connect(loop.quit)
    beat = QTimer(interval=_BEAT)           # so that it can be cancelled while nothing comes
    beat.timeout.connect(loop.quit)
    beat.start()
    done = total = 0
    try:
        while True:
            piece = bytes(reply.readAll())
            if not piece and reply.isFinished():
                break
            done += len(piece)
            total = total or int(reply.header(QNetworkRequest.ContentLengthHeader) or 0)
            yield piece, done, total
            if not reply.isFinished():
                loop.exec()
        if reply.error() != QNetworkReply.NoError:
            raise LabError(tr("It couldn't be fetched: {reason}", reason=reply.errorString()))
    finally:
        beat.stop()
        if not reply.isFinished():
            reply.abort()
