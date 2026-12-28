"""One processor per mode; they turn film into images on a background thread."""


def processor_for(state):
    """The processor class for the mode and settings in *state*, or None."""
    mode = state.current_mode
    if mode == "Slice":
        from processing.slice_processor import SliceProcessor as processor
    elif mode == "Cuboid" and state.cuboid_fill_mode == "Fill":
        from processing.cuboid_fill_processor import CuboidFillProcessor as processor
    elif mode == "Cuboid":
        from processing.cuboid_void_processor import CuboidVoidProcessor as processor
    elif mode == "Cylinder":
        from processing.cylinder_processor import CylinderProcessor as processor
    elif mode == "Rings":
        from processing.rings_processor import RingsProcessor as processor
    elif mode == "Slit-tear":
        from processing.slittear_processor import SlitTearProcessor as processor
    elif mode == "Slit-scan":
        from processing.slitscan_processor import SlitscanProcessor as processor
    else:
        return None
    return processor
