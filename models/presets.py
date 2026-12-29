"""Settings of one mode under a name: some built in, the others the user's own."""

from models import recipe
from utils.named_store import NamedStore

STANDARD = "Standard settings"


def _built_in(mode, **values):
    """Places are parts of a frame of 1000 × 1000; :func:`~models.recipe.fit` does the rest."""
    return {"version": recipe.VERSION, "mode": mode, "size": [1000, 1000], "settings": values}


_CUBOID = dict(
    cuboid_border_left=0, cuboid_border_right=0, cuboid_border_top=0, cuboid_border_bottom=0,
    cuboid_fill_mode="Void", cuboid_preview_enabled=True, fill_count=0, fill_spacing=1.0,
    fill_lock_length=True, extraction_mode="none", chroma_color=[0, 0, 0], chroma_tolerance=0.1,
    chroma_fade=0.05, edge_canny_low=50, edge_canny_high=150, edge_dilate=2, ai_model="u2netp",
    ai_confidence=0.5, extraction_prompt_point=None, extraction_invert=False)
_CYLINDER = dict(cylinder_center_x=500, cylinder_center_y=500, cylinder_radius=250,
                 cylinder_preview_quality="High")
_RINGS = dict(rings_center_x=500, rings_center_y=500, rings_sampling_mode="All frames (scaled)",
              rings_max_output=3072, rings_reverse_time=False)
_SLICE = dict(slit_orientation="Vertical", orthogonal_enabled=False, slit_width=1,
              slit_position=500, slice_reverse_time=False, ortho_width=1, ortho_position=500)
_SCAN = dict(slitscan_mask_type="Vertical", slitscan_sampling_mode="Planar cut (3D)",
             slitscan_scan_direction="L→R", slitscan_slit_width=1, slitscan_border_left=0,
             slitscan_border_right=0, slitscan_border_top=0, slitscan_border_bottom=0,
             slitscan_reverse_time=False, slitscan_plane_position=500)

BUILT_IN = {
    "Cuboid": {
        STANDARD: _built_in("Cuboid", **_CUBOID, edge_min_area=500),
        "The middle of the frame": _built_in("Cuboid", **{
            **_CUBOID, "cuboid_border_left": 250, "cuboid_border_right": 250,
            "cuboid_border_top": 250, "cuboid_border_bottom": 250}),
        "A thin wall through the film": _built_in("Cuboid", **{
            **_CUBOID, "cuboid_border_left": 480, "cuboid_border_right": 480}),
        "Filled, planes far apart": _built_in("Cuboid", **{
            **_CUBOID, "cuboid_fill_mode": "Fill", "fill_count": 24, "fill_spacing": 4.0,
            "fill_lock_length": False}),
        "Filled, without the dark parts": _built_in("Cuboid", **{
            **_CUBOID, "cuboid_fill_mode": "Fill", "extraction_mode": "chroma",
            "chroma_tolerance": 0.25, "chroma_fade": 0.15}),
        "Filled, only outlined things": _built_in("Cuboid", **{
            **_CUBOID, "cuboid_fill_mode": "Fill", "extraction_mode": "edge_detect"}),
    },
    "Cylinder": {
        STANDARD: _built_in("Cylinder", **_CYLINDER),
        "As wide as the frame": _built_in("Cylinder", **{**_CYLINDER, "cylinder_radius": 500}),
        "Thin core": _built_in("Cylinder", **{**_CYLINDER, "cylinder_radius": 100}),
    },
    "Rings": {
        STANDARD: _built_in("Rings", **_RINGS),
        "Every moment the same area": _built_in("Rings", **{
            **_RINGS, "rings_sampling_mode": "Equal-area"}),
        "From the outside in": _built_in("Rings", **{**_RINGS, "rings_reverse_time": True}),
    },
    "Slice": {
        STANDARD: _built_in("Slice", **_SLICE),
        "Lying slit in the middle": _built_in("Slice", **{
            **_SLICE, "slit_orientation": "Horizontal"}),
        "Broad strips": _built_in("Slice", **{**_SLICE, "slit_width": 8}),
        "Crossed slices": _built_in("Slice", **{**_SLICE, "orthogonal_enabled": True}),
    },
    "Slit-scan": {
        STANDARD: _built_in("Slit-scan", **_SCAN),
        "From top to bottom": _built_in("Slit-scan", **{
            **_SCAN, "slitscan_mask_type": "Horizontal", "slitscan_scan_direction": "T→B"}),
        "Broad steps": _built_in("Slit-scan", **{
            **_SCAN, "slitscan_sampling_mode": "Fit to frame size", "slitscan_slit_width": 12}),
    },
    "Slit-tear": {
        STANDARD: _built_in("Slit-tear", slittear_lines=[], slittear_line_width=1),
        "One diagonal": _built_in(
            "Slit-tear", slittear_lines=[[[0, 0], [999, 999]]], slittear_line_width=1),
        "A cross": _built_in(
            "Slit-tear", slittear_lines=[[[0, 500], [999, 500]], [[500, 0], [500, 999]]],
            slittear_line_width=1),
        "Three uprights": _built_in(
            "Slit-tear", slittear_line_width=1,
            slittear_lines=[[[x, 0], [x, 999]] for x in (250, 500, 750)]),
    },
}


class PresetStore(NamedStore):
    """The user's own presets, by mode."""

    def __init__(self):
        super().__init__(".kinovolume_presets.json", "presets")

    def save(self, mode, name, made):
        super().save(mode, name, recipe.only(made, mode))
