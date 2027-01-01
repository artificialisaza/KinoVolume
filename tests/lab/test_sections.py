import numpy as np
import pytest

from lab import LabError
from lab.sections import SharpSlices, SmallVolume, Window, envelope, limits


def picture(value, width=320, height=180):
    """Brightness says the frame, red the column, green the row."""
    result = np.zeros((height, width, 3), np.uint8)
    result[..., 0] = (np.arange(width) * 200 // width)[None]
    result[..., 1] = (np.arange(height) * 200 // height)[:, None]
    result[..., 2] = value
    return result


class TestWindow:
    def test_few_frames_have_a_layer_each(self):
        window = Window.of(100, 700)
        assert (window.step, window.layers, window.frame(0), window.frame(599)) == (1, 600, 100, 699)

    def test_many_frames_are_spread(self):
        window = Window.of(10, 10 + 2501, most=1000)
        assert (window.step, window.layers) == (3, 834)
        assert window.frame(window.layers - 1) < window.end
        assert all(window.layer(window.frame(layer)) == layer for layer in range(window.layers))
        assert window.layer(0) == 0 and window.layer(99999) == window.layers - 1

    @pytest.mark.parametrize("count", (1, 5, 32, 33, 500))
    def test_every_layer_is_read_once(self, count):
        order = Window.of(0, count).order()
        assert sorted(order) == list(range(count))

    def test_long_stretch_begins_with_an_overview(self):
        order = Window.of(0, 100_000).order()
        assert order[:3] == [0, 16, 32] and sorted(order) == list(range(1000))

    def test_empty(self):
        with pytest.raises(LabError):
            Window.of(5, 5)


class TestSlices:
    def test_sharp_and_small_show_the_same(self):
        window, size = Window.of(0, 50), (320, 180)
        small, sharp = SmallVolume(window, size), SharpSlices(window, size, 200, 90)
        for layer in window.order():
            for target in (small, sharp):
                target.put(layer, picture(window.frame(layer)))
        assert sharp.side().shape == (180, 50, 3) and sharp.top().shape == (320, 50, 3)
        assert sharp.side()[45, 30].tolist() == picture(30)[45, 200].tolist()
        assert sharp.top()[45, 30].tolist() == picture(30)[90, 45].tolist()
        rows = small.side(200)
        assert rows.shape == (135, 50, 3)
        assert np.abs(rows[33, 30].astype(int) - picture(30)[44, 200]).max() <= 3
        columns = small.top(90)
        assert columns.shape == (240, 50, 3)
        assert np.abs(columns[33, 30].astype(int) - picture(30)[90, 44]).max() <= 3

    def test_what_is_missing_shows_what_came_before(self):
        small = SmallVolume(Window.of(0, 40), (320, 180))
        assert small.side(0) is None and small.nearest(3) is None
        small.put(10, picture(10))
        small.put(20, picture(20))
        small.put(30, None)
        assert small.side(0)[0, :, 2].tolist() == [10] * 20 + [20] * 20
        assert small.nearest(19)[0, 0, 2] == 10


class TestEnvelope:
    def test_a_peak_of_one_frame_stays(self):
        values = np.zeros(1000)
        values[501] = 5
        low, high = envelope(values, 0, 1000, 10)
        assert high.tolist() == [0, 0, 0, 0, 0, 5, 0, 0, 0, 0] and not low.any()

    def test_more_columns_than_frames(self):
        low, high = envelope([1.0, 2.0], 0, 2, 4)
        assert low.tolist() == high.tolist() == [1, 1, 2, 2]

    def test_unknown_isnt_zero(self):
        low, high = envelope([1.0, np.nan, np.nan, 3.0], 0, 4, 4)
        assert np.isnan(low[1]) and np.isnan(high[2]) and high[3] == 3
        low, _ = envelope([1.0, 2.0], 0, 4, 4)          # past the end
        assert np.isnan(low[2:]).all()

    def test_limits(self):
        assert limits([np.nan, 2, 1]) == (1, 2)
        assert limits([np.nan]) is None
