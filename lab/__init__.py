"""Research data about films: what was measured, labelled and compared.

Nothing here knows the interface.  See ``plans/LAB_DESIGN.md`` for the words and
the rules about units.
"""


class LabError(ValueError):
    """Something in the data can't be right; the text is meant for the researcher."""
