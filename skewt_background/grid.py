import numpy as np

from . import defaults


def generate_isobars(transform, levels, tmin, tmax):
    paths = []

    for level in levels:
        ny = round(float(transform(np.array([[tmin, level]]))[0][1]), defaults.COORD_PRECISION)
        paths.append({"level": level, "coords": [[0.0, ny], [1.0, ny]]})

    return paths


def generate_isotherms(transform, values, pmin, pmax):
    p_span = np.linspace(pmax, pmin, defaults.CURVE_N_POINTS)
    paths = []

    for value in values:
        points_data = np.column_stack([np.full_like(p_span, value), p_span])
        coords = transform(points_data)
        segments = _clip_and_round(coords)
        for seg in segments:
            paths.append({"value": value, "coords": seg})

    return paths


def _clip_and_round(coords):
    from .transforms import clip_to_unit_square

    segments = clip_to_unit_square(coords)
    rounded = []
    for seg in segments:
        rounded.append(
            [[round(x, defaults.COORD_PRECISION), round(y, defaults.COORD_PRECISION)] for x, y in seg]
        )
    return rounded
