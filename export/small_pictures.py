"""Small copies of the pictures of a result.  No Qt here."""

import cv2
import numpy as np
from PIL import Image


def read_clear(path):
    """The picture at *path* as an RGB array, or as RGBA if parts of it are transparent.

    Its colours are multiplied by the opacity then: made smaller, the edges stay clean.
    """
    with Image.open(path) as image:
        if image.mode not in ("RGBA", "LA", "PA"):
            return np.array(image.convert("RGB"))
        picture = np.array(image.convert("RGBA"))
    for channel in range(3):
        picture[:, :, channel] = cv2.multiply(picture[:, :, channel], picture[:, :, 3],
                                              scale=1 / 255)
    return picture


def small_picture(path, width, height, keep_shape=True, keep_clear=False):
    """The picture at *path* as an array, no larger than *width* × *height*.

    Without *keep_shape* each side is made smaller by itself, for pictures that are thousands of
    moments long but have to be shown with another scale of time anyway.  With *keep_clear*
    transparent parts stay transparent, see :func:`read_clear`; otherwise the picture is RGB.
    """
    if keep_clear:
        picture = read_clear(path)
    else:
        with Image.open(path) as image:
            picture = np.array(image.convert("RGB"))
    high, wide = picture.shape[:2]
    across, down = min(1.0, width / wide), min(1.0, height / high)
    if keep_shape:
        across = down = min(across, down)
    size = max(1, round(wide * across)), max(1, round(high * down))
    if size == (wide, high):
        return picture
    return cv2.resize(picture, size, interpolation=cv2.INTER_AREA)
