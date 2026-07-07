import numpy as np

from . import defaults


def pressure_labels(isobar_paths):
    labels = []
    for path in isobar_paths:
        level = path["level"]
        coords = path["coords"]
        if not coords:
            continue
        y_label = coords[0][1]
        labels.append({
            "value": level,
            "unit": "hPa",
            "x": 0.0,
            "y": round(y_label, defaults.COORD_PRECISION),
            "rotation": 0,
        })
    return labels


def temperature_labels(isotherm_paths, tmin=None, tmax=None):
    labels = []
    for path in isotherm_paths:
        value = path["value"]
        if tmin is not None and value < tmin:
            continue
        if tmax is not None and value > tmax:
            continue
        coords = path["coords"]
        if len(coords) < 2:
            continue

        x_first, y_first = coords[0]
        angle = _segment_angle(coords[0], coords[1])

        labels.append({
            "value": value,
            "unit": "\u00b0C",
            "x": round(x_first, defaults.COORD_PRECISION),
            "y": round(y_first, defaults.COORD_PRECISION),
            "rotation": round(angle, 2),
        })
    return labels


def adiabat_labels(adiabat_paths):
    labels = []
    for path in adiabat_paths:
        t0 = path["ref_temperature"]
        coords = path["coords"]
        if len(coords) < 2:
            continue

        x_first, y_first = coords[0]
        angle = _segment_angle(coords[0], coords[1])

        labels.append({
            "value": t0,
            "unit": "\u00b0C",
            "x": round(x_first, defaults.COORD_PRECISION),
            "y": round(y_first, defaults.COORD_PRECISION),
            "rotation": round(angle, 2),
        })
    return labels


def mixing_ratio_labels(mixing_paths):
    labels = []
    for path in mixing_paths:
        w_val = path["value"]
        coords = path["coords"]
        if len(coords) < 2:
            continue

        x_first, y_first = coords[0]
        angle = _segment_angle(coords[0], coords[1])

        labels.append({
            "value": w_val,
            "unit": "g/kg",
            "x": round(x_first, defaults.COORD_PRECISION),
            "y": round(y_first, defaults.COORD_PRECISION),
            "rotation": round(angle, 2),
        })
    return labels


def _segment_angle(p0, p1):
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return 0.0
    return float(np.degrees(np.arctan2(dy, dx)))
