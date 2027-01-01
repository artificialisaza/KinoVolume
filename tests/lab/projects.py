"""Projects for the tests."""

from dataclasses import replace

from lab.model import (
    Annotation, Category, Chart, Group, LabProject, Measurement, Member, Shot, SourceRef,
    Track, VolumeRef)

CREATED = "2026-01-01T00:00:00+00:00"
FILM = dict(name="a.mp4", fingerprint="f1", size_bytes=10, fps=25, frame_count=1000,
            width=640, height=360, label="Film Ä")
OTHER = dict(name="b.mp4", fingerprint="f2", size_bytes=20, fps=23.976, frame_count=4800,
             width=1920, height=1080, label="Film B")


def project_with(*items, **values):
    project = LabProject(**values)
    for item in items:  # always the same times, so that two of them are equal
        item = replace(item, created=CREATED, modified=CREATED)
        project.collection(item)[item.id] = item
    project.check_all()
    return project


def two_films():
    """Two films of 25 and 23.976 fps, with something of every kind."""
    return project_with(
        SourceRef(id="A", director="Somebody", year=1902, **FILM),
        SourceRef(id="B", **OTHER),
        VolumeRef(id="V", source="A", mode="Cuboid", start=100, end=700, skip=2,
                  reversed=True, crop=(10, 20, 300, 200), result_folder="/tmp/results/v"),
        Category(id="close", name="Close", color="#e06040", key="1", note="A face"),
        Category(id="long", name="Long", color="#4080e0", key="2"),
        Track(id="scale", name="scale", categories=("close", "long")),
        Track(id="notes", name="Remarks", kind="text"),
        Annotation(id="a1", source="A", track="scale", category="long", start=0, end=310,
                   label="=SUM(A1)", note="Größe, “x”", tags=("one", "two")),
        Annotation(id="a2", source="A", track="scale", category="close", start=310, end=350),
        Annotation(id="a3", source="B", track="notes", start=24, end=48, label="-later"),
        Measurement(id="m1", source="A", kind="motion_slope", value=75.0, unit="px/s",
                    uncertainty=1.5, method="motion_slope/1",
                    geometry={"axis": "x", "at": 100, "points": [[10, 30], [110, 330]]},
                    more={"per_frame": [3.0, "px/frame", 0.06]}),
        Shot(id="s1", source="A", start=0, end=310, origin="auto", confidence=0.9),
        Shot(id="s2", source="A", start=310, end=390),
        Shot(id="s3", source="B", start=0, end=2400, transition="fade"),
        Group(id="river", name="river", code="R", color="#30a080", key="r", members=(
            Member("shot", "A", "s1", 0, 310), Member("span", "B", "", 240, 480))),
        Chart(id="c1", spec={"kind": "shot_lengths", "trend": 3}),
        id="P", title="Rivers", researcher="Ä. Name", created=CREATED,
        analysis_settings={"sensitivity": 3.0}, view_state={"tab": "matrix"})
