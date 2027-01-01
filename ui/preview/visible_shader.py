"""Turns strengths into opacity on the graphics card.

The pictures of the planes carry the strength of each part where the opacity
would be.  All planes share one set of numbers, so a slider changes hundreds of
them at once and nothing is read or sent again.

The same sum as ``processing.visible_parts.Show.opacity``, which the exported
files use; a test compares the two.
"""

from vtkmodules.vtkRenderingOpenGL2 import vtkOpenGLShaderProperty

_PLACE = "//VTK::TCoord::Impl"

# Whatever stands at _PLACE multiplies the opacity of the plane by the fourth
# channel of the picture.
_CODE = _PLACE + """
  {
    float strength = clamp(gl_FragData[0].a / max(opacity, 1e-6), 0.0, 1.0);
    if (kinoShow.z > 0.5) { strength = 1.0 - strength; }
    float x = clamp((strength - kinoShow.x) / (kinoShow.y - kinoShow.x), 0.0, 1.0);
    gl_FragData[0].a = opacity * x * x * (3.0 - 2.0 * x);
    if (gl_FragData[0].a < 0.002) { discard; }
  }
"""


class VisibleShader:
    """What the planes of one volume need to show only some of their parts."""

    def __init__(self):
        self.parts = self._property()    # for planes that show only parts
        self.whole = self._property()    # for planes that carry strengths but show all
        self.plain = vtkOpenGLShaderProperty()  # for ordinary pictures
        self.whole.GetFragmentCustomUniforms().SetUniform3f("kinoShow", [-1.0, 0.0, 0.0])

    @staticmethod
    def _property():
        prop = vtkOpenGLShaderProperty()
        prop.AddFragmentShaderReplacement(_PLACE, True, _CODE, False)
        prop.GetFragmentCustomUniforms().SetUniform3f("kinoShow", [0.0, 1.0, 0.0])
        return prop

    def use(self, show):
        """Take the numbers of a ``Show``."""
        begins, complete = show.edges()
        self.parts.GetFragmentCustomUniforms().SetUniform3f(
            "kinoShow", [begins, complete, float(show.inverted)])
