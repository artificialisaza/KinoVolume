"""The background of the 3D view as one word, for looks and files, and how it's drawn.

``"#rrggbb"`` is one colour, ``"#rrggbb-#rrggbb"`` goes from the first at the top to the second
at the bottom, ``"clear"`` leaves it out of pictures, and None is the colour of the interface.
"""

CLEAR = "clear"
INTERFACE = "#1e1e1e"


def two(top, bottom):
    """The background that goes from *top* to *bottom*, both ``#rrggbb``."""
    return f"{top}-{bottom}"


#: Ready-made: a little light from below, and paper in daylight
DARK = two("#0b0c0f", "#3d424b")
LIGHT = two("#ffffff", "#c3c8d0")


def read(value):
    """*value* if it says a background; ValueError if not."""
    if value in (None, CLEAR):
        return value
    if not isinstance(value, str) or value.count("-") > 1:
        raise ValueError(value)
    for color in value.split("-"):
        parts(color)
    return value


def colors(name):
    """``(top, bottom)`` as ``#rrggbb``; twice the same if there is only one."""
    # A clear one is black on screen; pictures leave it out
    top, _, bottom = {None: INTERFACE, CLEAR: "#000000"}.get(name, name).partition("-")
    return top, bottom or top


def is_gradient(name):
    top, bottom = colors(name)
    return top != bottom


def middle(name):
    """The colour halfway, for what can have only one."""
    top, bottom = colors(name)
    if top == bottom:
        return top
    return "#%02x%02x%02x" % tuple(
        (one + other + 1) // 2 for one, other in zip(parts(top), parts(bottom)))


def is_light(name):
    """Whether dark things are easier to see on it than light ones."""
    red, green, blue = parts(middle(name))
    return 0.299 * red + 0.587 * green + 0.114 * blue > 128


def paint(plotter, name):
    """Give the pyvista *plotter* this background, without drawing."""
    top, bottom = colors(name)
    plotter.set_background(bottom, top=None if top == bottom else top)


def parts(color):
    """Red, green and blue from 0 to 255."""
    if len(color) != 7 or color[0] != "#":
        raise ValueError(color)
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
