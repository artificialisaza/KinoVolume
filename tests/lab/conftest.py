import cv2
import numpy as np
import pytest

from models.video_source import VideoSource

SQUARE_SPEED = 3          # pixels per frame


def write_film(path, pictures, fps=25):
    """Pictures as a film file; returns the path as text."""
    pictures = list(pictures)
    height, width = pictures[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    for picture in pictures:
        writer.write(cv2.cvtColor(picture, cv2.COLOR_RGB2BGR))
    writer.release()
    return str(path)


@pytest.fixture
def square_film(tmp_path):
    """The frames of a film file in which a white square moves to the right."""
    pictures = np.zeros((100, 80, 320, 3), np.uint8)
    for index, picture in enumerate(pictures):
        left = SQUARE_SPEED * index
        picture[30:50, left:left + 20] = 255
    path = write_film(tmp_path / "square.mp4", pictures)
    with VideoSource(path) as video:
        return [picture for _, picture in video.get_frame_range(0, 99)]
