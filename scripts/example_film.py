"""Makes the small example film that comes with KinoVolume.

    python scripts/example_film.py

It joins parts of four films by the Edison Manufacturing Company, made between 1894 and 1897 by
W. K. L. Dickson (died 1935), William Heise (died 1910) and James H. White (died 1944), so they
are in the public domain wherever that begins 80 years after an author's death, or earlier.  The
copies are those of the Library of Congress, kept at the Internet Archive.  Run it again only to
change the film; look at the result before you commit it.
"""

import os
import sys
import tempfile
import urllib.request

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "resources", "example", "Moving pictures 1894-1897.mp4")

from ui.preview import video_recorder

SOURCE = ("https://archive.org/download/"
          "EdisonMotionPicturesCollectionPartOne1891-1898/{}.mpg")
#: file, first frame, frame after the last
PARTS = [
    ("1897Crissie_Sheridan", 240, 440), ("1896Black_Diamond_Express", 640, 800),
    ("1894Carmencita", 430, 555), ("1894Caicedowith_pole", 290, 420)]
SIZE, FPS = (480, 360), 25


def main(folder):
    video_recorder._BITS_PER_PIXEL = 0.2
    if os.path.exists(OUT):
        os.remove(OUT)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    film = video_recorder.VideoRecorder(OUT, SIZE, FPS)
    for name, start, end in PARTS:
        path = os.path.join(folder, f"{name}.mpg")
        if not os.path.exists(path):
            print("fetching", name)
            urllib.request.urlretrieve(SOURCE.format(name), path)
        source = cv2.VideoCapture(path)
        for index in range(end):
            ok, picture = source.read()
            assert ok, (name, index)
            if index >= start:
                grey = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)    # the copies have a tint
                grey = cv2.resize(grey, SIZE, interpolation=cv2.INTER_CUBIC)
                film.add(cv2.cvtColor(grey, cv2.COLOR_GRAY2RGB))
        source.release()
    film.finish()
    print(OUT, os.path.getsize(OUT) // 1024, "KB")


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    main(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
