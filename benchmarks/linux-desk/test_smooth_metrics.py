import pytest

from smooth_metrics import cadence, frame


def test_window_frame_from_shell_list():
    assert frame({"frame": [10, 20, 640, 480]}) == (10, 20, 640, 480)
    with pytest.raises(ValueError):
        frame({"frame": [0, 0, 0, 0]})


def test_stall_at_end_counts_even_if_no_later_frame_arrives():
    rate, _, worst = cadence([0.1, 0.2, 0.3], 0, 1)
    assert rate == 3
    assert worst == pytest.approx(700)
    with pytest.raises(ValueError):
        cadence([], 0, 1)
