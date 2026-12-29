"""Writes pictures to a video file or to a folder, on a thread of its own.

Nothing appears under the final name until everything is written.  Until then the
data has a hidden name, which :meth:`VideoRecorder.cancel` and errors remove.

MP4 files are H.264, written by the encoder that comes with Qt.  OpenCV's is only
the fallback: it can't be told how good the picture should be, and turns grey
slightly green.  Either way the file says how its colours are meant; without that
note players guess, and QuickTime guesses wrong.
"""

import os
import queue
import shutil
import struct
import subprocess
import threading

import cv2
import numpy as np

from utils.language import tr

MP4 = "MP4 video"
FRAMES = "PNG frames"
CLEAR_FRAMES = "PNG frames, transparent background"
PRORES = "ProRes 4444 video, transparent background"

_WAITING = 8                      # pictures; more would only fill the memory
_BITS_PER_PIXEL = 0.4             # of the MP4 file, for each picture
_MOST_BITS = 160_000_000          # per second
_SPARE_BYTES = 200 * 1024 * 1024  # left free on the disk
_FFMPEG_PLACES = ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/local/bin/ffmpeg")


class RecorderError(Exception):
    """Says in plain words why there is no video."""


def is_transparent(kind):
    return kind in (CLEAR_FRAMES, PRORES)


def find_ffmpeg():
    """The user's own ffmpeg, or None.  Kinovolume doesn't come with one."""
    found = shutil.which("ffmpeg")
    return found or next((p for p in _FFMPEG_PLACES if os.access(p, os.X_OK)), None)


def even(size):
    """Video needs even sides; one pixel less is better than a refusal."""
    return tuple(max(2, int(side) // 2 * 2) for side in size)


def free_name(path):
    """*path*, or the same name with a number if there is one already."""
    stem, ending = os.path.splitext(path)
    number, name = 2, path
    while os.path.lexists(name):
        name = f"{stem} {number}{ending}"
        number += 1
    return name


class VideoRecorder:
    """Takes RGB pictures of *size* (RGBA for transparent kinds), in order.

    *path* ends in ``.mp4`` or ``.mov``; for PNG frames it names a folder.  Its
    methods never wait for the disk, except :meth:`add` with a full queue.
    """

    def __init__(self, path, size, fps, kind=MP4):
        self.size = even(size)
        self.fps = float(fps)
        self.kind = kind
        self.path = free_name(path)
        self.written = 0
        folder, name = os.path.split(self.path)
        stem, ending = os.path.splitext(name)
        self._partial = free_name(os.path.join(folder, f".{stem}.partial{ending}"))
        self._pictures = queue.Queue(_WAITING)
        self._error = None
        self._cancelled = threading.Event()
        try:
            os.makedirs(folder or ".", exist_ok=True)
        except OSError as error:
            raise RecorderError(tr("The folder can't be made: {strerror}",
                                   strerror=error.strerror)) from error
        self._thread = threading.Thread(target=self._run, name="video-writer", daemon=True)
        self._thread.start()

    # --- giving it pictures ----------------------------------------------------

    def is_full(self):
        return self._pictures.full()

    def add(self, picture, times=1):
        """The next picture, shown for *times* frames.  Waits if the queue is full.

        The picture must not be changed afterwards.
        """
        width, height = self.size
        channels = 4 if is_transparent(self.kind) else 3
        if picture.shape != (height, width, channels) or picture.dtype != np.uint8:
            raise ValueError(f"Expected {width} x {height} x {channels}, got {picture.shape}")
        while True:
            self._check()
            try:
                self._pictures.put((picture, times), timeout=0.1)
                return
            except queue.Full:
                pass

    def end(self):
        """No more pictures.  :meth:`is_over` says when the file is ready."""
        threading.Thread(target=self._put_end, daemon=True).start()

    def _put_end(self):
        while self._thread.is_alive():
            try:
                self._pictures.put(None, timeout=0.1)
                return
            except queue.Full:
                pass

    def is_over(self):
        return not self._thread.is_alive()

    def finish(self):
        """Write what is left and return the path.  Raises RecorderError."""
        self.end()
        self._thread.join()
        self._check()
        return self.path

    def cancel(self):
        """Stop and leave nothing behind."""
        self._cancelled.set()
        self._thread.join()

    def _check(self):
        if self._error is not None:
            raise RecorderError(self._error)

    # --- on the thread -----------------------------------------------------------

    def _run(self):
        writer = None
        done = False
        try:
            writer = self._open()
            done = self._write_all(writer)
            writer.close(done)
            if done:
                if not self.written:
                    raise RecorderError(tr("There was no picture to save"))
                self._verify()
                os.rename(self._partial, self.path)
        except RecorderError as error:
            done, self._error = False, str(error)
        except OSError as error:
            done, self._error = False, tr("The video can't be written: {value}",
                                          value=error.strerror or error)
        except Exception as error:  # the interface must hear of it, not hang
            done, self._error = False, tr("The video can't be written: {error}", error=error)
        if not done:
            if writer is not None:
                try:
                    writer.close(False)
                except Exception:
                    pass
            self._remove()
        while self._error or self._cancelled.is_set():
            try:
                self._pictures.get_nowait()
            except queue.Empty:
                return

    def _open(self):
        if self.kind == PRORES:
            return _ProRes(self._partial, self.size, self.fps)
        if self.kind != MP4:
            return _Frames(self._partial)
        try:
            return _QtVideo(self._partial, self.size, self.fps)
        except Exception:  # Qt without its media plugin, or no encoder
            self._remove()
            return _OpenCvVideo(self._partial, self.size, self.fps)

    def _write_all(self, writer):
        """Whether everything up to the end was written."""
        while not self._cancelled.is_set():
            try:
                item = self._pictures.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                return True
            picture, times = item
            free = shutil.disk_usage(os.path.dirname(self._partial) or ".").free
            if free < _SPARE_BYTES + picture.nbytes:
                raise RecorderError(tr("The disk is full. Free some space and try again."))
            for _ in range(times):
                writer.write(picture)
                self.written += 1
        return False

    def _verify(self):
        """Encoders can fail quietly, so count what is really in the file."""
        if self.kind != MP4:
            return
        film = cv2.VideoCapture(self._partial, cv2.CAP_FFMPEG)
        found = int(film.get(cv2.CAP_PROP_FRAME_COUNT)) if film.isOpened() else 0
        readable = found > 0 and film.read()[0]
        film.release()
        if not readable or found != self.written:
            raise RecorderError(
                tr("The encoder wrote {found} of {written} pictures. Save as {frames} instead.",
                   found=found, written=self.written, frames=FRAMES))

    def _remove(self):
        try:
            if os.path.isdir(self._partial):
                shutil.rmtree(self._partial)
            elif os.path.lexists(self._partial):
                os.remove(self._partial)
        except OSError:
            pass


# --- the kinds -------------------------------------------------------------------

class _Frames:
    def __init__(self, folder):
        os.mkdir(folder)
        self._folder, self._count = folder, 0

    def write(self, picture):
        code = cv2.COLOR_RGBA2BGRA if picture.shape[2] == 4 else cv2.COLOR_RGB2BGR
        done, data = cv2.imencode(".png", cv2.cvtColor(picture, code),
                                  [cv2.IMWRITE_PNG_COMPRESSION, 3])
        if not done:
            raise RecorderError(tr("A picture can't be turned into a PNG file"))
        # Written here and not by OpenCV, which doesn't say when a disk is full
        with open(os.path.join(self._folder, f"frame_{self._count:06d}.png"), "wb") as f:
            f.write(data)
        self._count += 1

    def close(self, _complete):
        pass


#: RGB to Y, Cb and Cr of BT.709 with the usual video range, for cv2.transform
_R, _G, _B = 0.2126, 0.7152, 0.0722
_TO_YCC = np.array([
    [_R * 219 / 255, _G * 219 / 255, _B * 219 / 255, 16],
    [-_R / 1.8556 * 224 / 255, -_G / 1.8556 * 224 / 255, 0.5 * 224 / 255, 128],
    [0.5 * 224 / 255, -_G / 1.5748 * 224 / 255, -_B / 1.5748 * 224 / 255, 128],
], np.float32)


class _QtVideo:
    """H.264 through Qt, which runs its own event loop on this thread."""

    _PATIENCE = 20000  # ms without any progress

    def __init__(self, path, size, fps):
        # Only here: the plugin takes a moment, and not everybody records
        from PySide6.QtCore import QEventLoop, QSize, QTimer, QUrl
        from PySide6.QtMultimedia import (
            QMediaCaptureSession, QMediaFormat, QMediaRecorder, QVideoFrame,
            QVideoFrameFormat, QVideoFrameInput)
        self._Frame, self._map = QVideoFrame, QVideoFrame.MapMode.WriteOnly
        self._stopped = QMediaRecorder.RecorderState.StoppedState
        self._path, self._fps, self._count = path, fps, 0
        width, height = size

        self._format = QVideoFrameFormat(
            QSize(width, height), QVideoFrameFormat.PixelFormat.Format_NV12)
        self._format.setStreamFrameRate(fps)
        self._format.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
        self._format.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video)
        self._input = QVideoFrameInput(self._format)
        self._recorder = QMediaRecorder()
        self._session = QMediaCaptureSession()
        self._session.setVideoFrameInput(self._input)
        self._session.setRecorder(self._recorder)
        kind = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        kind.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if not kind.isSupported(QMediaFormat.ConversionMode.Encode):
            raise RecorderError(tr("No H.264 encoder"))
        recorder = self._recorder
        recorder.setMediaFormat(kind)
        recorder.setVideoFrameRate(fps)
        recorder.setVideoResolution(width, height)
        recorder.setEncodingMode(QMediaRecorder.EncodingMode.AverageBitRateEncoding)
        recorder.setVideoBitRate(
            int(min(_MOST_BITS, width * height * fps * _BITS_PER_PIXEL)))
        recorder.setOutputLocation(QUrl.fromLocalFile(os.path.abspath(path)))
        recorder.setAutoStop(True)
        self._error = None
        self._loop = QEventLoop()
        self._timeout = QTimer()
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._loop.quit)
        self._input.readyToSendVideoFrame.connect(self._loop.quit)
        recorder.recorderStateChanged.connect(self._loop.quit)
        recorder.errorOccurred.connect(self._on_error)
        self._ended = False
        self._picture = self._planes = None  # the last one, and what became of it
        recorder.record()
        if self._error or recorder.recorderState() == self._stopped:
            raise RecorderError(self._error or tr("The encoder doesn't start"))

    def _on_error(self, _code, text):
        self._error = text or tr("The encoder failed")
        self._loop.quit()

    def _send(self, frame):
        while not self._input.sendVideoFrame(frame):
            self._wait()

    def _wait(self):
        self._timeout.start(self._PATIENCE)
        self._loop.exec()
        waited_too_long = not self._timeout.isActive()
        self._timeout.stop()
        if self._error or waited_too_long:
            raise RecorderError(self._error or tr("The encoder doesn't answer"))

    def write(self, picture):
        if picture is not self._picture:  # a live recording repeats many
            height, width = picture.shape[:2]
            half = cv2.resize(picture, (width // 2, height // 2), interpolation=cv2.INTER_AREA)
            self._planes = (cv2.transform(picture, _TO_YCC[:1]),
                            cv2.transform(half, _TO_YCC[1:]))
            self._picture = picture
        frame = self._Frame(self._format)
        if not frame.map(self._map):
            raise RecorderError(tr("No memory for a video frame"))
        for plane, data in enumerate(self._planes):
            data = data.reshape(data.shape[0], -1)
            stride = frame.bytesPerLine(plane)
            target = np.frombuffer(frame.bits(plane), np.uint8)[:stride * len(data)]
            target.reshape(len(data), stride)[:, :data.shape[1]] = data
        frame.unmap()
        frame.setStartTime(round(self._count * 1e6 / self._fps))
        self._count += 1
        frame.setEndTime(round(self._count * 1e6 / self._fps))
        self._send(frame)

    def close(self, complete):
        if self._ended:
            return
        self._ended = True
        if complete and self._count:
            self._send(self._Frame())  # an empty one says that it's the end
        else:
            self._recorder.stop()
        while self._recorder.recorderState() != self._stopped:
            self._wait()
        if self._error:
            raise RecorderError(self._error)
        if complete and self._count:
            tag_colors(self._path, matrix=1)


class _OpenCvVideo:
    def __init__(self, path, size, fps):
        self._path = path
        self._writer = cv2.VideoWriter(
            path, cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"avc1"), fps, size)
        if not self._writer.isOpened():
            raise RecorderError(
                tr("This computer can't write H.264 video. Save as {frames} instead.",
                   frames=FRAMES))

    def write(self, picture):
        self._writer.write(cv2.cvtColor(picture, cv2.COLOR_RGB2BGR))

    def close(self, complete):
        self._writer.release()
        if complete:
            tag_colors(self._path, matrix=6)


class _ProRes:
    """Through an ffmpeg that the user has installed."""

    def __init__(self, path, size, fps):
        program = find_ffmpeg()
        if program is None:
            raise RecorderError(tr("ProRes needs ffmpeg, which isn't installed"))
        self._process = subprocess.Popen(
            [program, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
             "-s", "{}x{}".format(*size), "-r", f"{fps:g}", "-i", "-",
             "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "prores_ks",
             "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-vendor", "apl0",
             "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
             "-f", "mov", path],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        # Read all along: a full pipe would make ffmpeg stand still
        self._messages = []
        self._reader = threading.Thread(
            target=lambda: self._messages.extend(self._process.stderr), daemon=True)
        self._reader.start()

    def _failure(self):
        self._reader.join(1)
        last = self._messages[-1].decode(errors="replace").strip() if self._messages else ""
        return RecorderError(tr("ffmpeg failed: {value}", value=last or tr('no reason given')))

    def write(self, picture):
        try:
            self._process.stdin.write(memoryview(np.ascontiguousarray(picture)))
        except OSError as error:
            raise self._failure() from error

    def close(self, complete):
        if self._process.returncode is not None:
            return
        if not complete:
            self._process.kill()
            self._process.wait()
            return
        try:
            self._process.stdin.close()
        except OSError:
            pass
        if self._process.wait() != 0:
            raise self._failure()


# --- how colours are meant ----------------------------------------------------------

def tag_colors(path, matrix):
    """Note in an MP4 file that its colours are BT.709, or coded with *matrix*.

    Adds the small ``colr`` box that QuickTime and browsers look for.  A file
    built in an unexpected way is left as it is: it plays, with guessed colours.
    """
    note = struct.pack(">I4s4sHHHB", 19, b"colr", b"nclx", 1, 1, matrix, 0)
    with open(path, "r+b") as f:
        end = f.seek(0, os.SEEK_END)
        place = 0
        while place + 8 <= end:
            f.seek(place)
            size, kind = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            elif size == 0:
                size = end - place
            if size < 8:
                return False
            if kind == b"moov":
                break
            place += size
        else:
            return False
        if place + size != end:
            return False  # pictures come after it; their addresses would change
        f.seek(place)
        moov = bytearray(f.read(size))
        parents, low, high = [0], 8, len(moov)
        for wanted in (b"trak", b"mdia", b"minf", b"stbl", b"stsd", b"avc1"):
            found = next((box for box in _boxes(moov, low, high) if box[2] == wanted), None)
            if found is None:
                return False
            begin, length, _ = found
            parents.append(begin)
            low, high = begin + (16 if wanted == b"stsd" else 8), begin + length
        if any(kind == b"colr" for _, _, kind in _boxes(moov, low + 78, high)):
            return False
        moov[high:high] = note
        for begin in parents:
            old = struct.unpack_from(">I", moov, begin)[0]
            struct.pack_into(">I", moov, begin, old + len(note))
        f.seek(place)
        f.write(moov)
    return True


def _boxes(data, place, end):
    """``(begin, length, kind)`` of each box between two places."""
    while place + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, place)
        if size < 8 or place + size > end:
            return
        yield place, size, kind
        place += size
