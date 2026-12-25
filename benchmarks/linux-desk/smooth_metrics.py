"""Window geometry and frame interval measurements for the fftest desktop."""

from math import ceil


def frame(win):
    bounds = win.get("frame")
    if not bounds or len(bounds) != 4 or min(bounds[2:]) <= 0:
        raise ValueError("missing window frame")
    return tuple(bounds)


def cadence(times, a, b):
    t = [v for v in times if a <= v <= b]
    if len(t) < 2:
        raise ValueError("too few frames to measure cadence")
    gaps = sorted(1000 * (q - p) for p, q in zip(t, t[1:]))
    worst = max(gaps[-1], 1000 * (t[0] - a), 1000 * (b - t[-1]))
    return len(t) / (b - a), gaps[ceil(0.95 * len(gaps)) - 1], worst
