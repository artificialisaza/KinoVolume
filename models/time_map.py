"""Which moment of the film each layer of a volume holds.

The only place that converts between the two.  A volume samples every
``skip``-th frame from ``start``; each sample is one layer.  Layer *i* fills the
depth from *i* to *i + 1*, so a frame stands at the middle of its layer, exactly
where its column of the slit pictures is.  A frame between two samples gets a
position between them.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TimeMap:
    """Samples of a film, stacked into *layers*; *reverse* puts the last first."""

    start: int = 0
    skip: int = 1
    layers: int = 1
    reverse: bool = False

    def __post_init__(self):
        if self.skip < 1 or self.layers < 1:
            raise ValueError("skip and layers must be at least 1")

    @classmethod
    def from_result(cls, result):
        """The mapping of a generated result that lists its sampling."""
        return cls(int(result.get("initial_frame", 0)),
                   max(1, int(result.get("sampling_rate", 1))),
                   max(1, int(result["frames_processed"])),
                   bool(result.get("reverse_time", False)))

    @property
    def last(self):
        """The last sampled frame of the film."""
        return self.start + (self.layers - 1) * self.skip

    def clamp(self, frame):
        """The nearest frame between the first and the last sample."""
        return min(max(int(frame), self.start), self.last)

    def index_of(self, frame):
        """Layer of a source frame; a fraction for a frame between samples."""
        index = (frame - self.start) / self.skip
        return self.layers - 1 - index if self.reverse else index

    def frame_at(self, index):
        """The source frame nearest to a (fractional) layer."""
        if self.reverse:
            index = self.layers - 1 - index
        return self.clamp(round(self.start + index * self.skip))

    def position_of(self, frame, depth):
        """Where a source frame stands in a volume that is *depth* deep."""
        return depth * (self.index_of(frame) + 0.5) / self.layers

    def frame_at_position(self, position, depth):
        """The source frame nearest to a place in the depth of the volume."""
        return self.frame_at(position / depth * self.layers - 0.5)

    def spread(self, count):
        """*count* frames, evenly spread; the first and last are always in.

        One frame is the middle one.
        """
        if count <= 0:
            return []
        if count == 1:
            return [(self.start + self.last) // 2]
        span = self.last - self.start
        return sorted({self.start + round(i * span / (count - 1)) for i in range(count)})

    def every(self, step):
        """Every *step*-th frame of the film, from the first."""
        return list(range(self.start, self.last + 1, max(1, int(step))))
