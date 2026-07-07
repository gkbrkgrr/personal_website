import numpy as np
from metpy.calc import dry_lapse, moist_lapse, dewpoint
from metpy.units import units

from . import defaults


def generate_dry_adiabats(transform, p_data, ref_temperatures, ref_pressure=1000):
    paths = []

    for t0 in ref_temperatures:
        p = p_data * units.hPa
        t_k = dry_lapse(p, t0 * units.degC, reference_pressure=ref_pressure * units.hPa)
        t_c = t_k.to("degC").m

        points_data = np.column_stack([t_c, p_data])
        coords = transform(points_data)
        segments = _clip_and_round(coords)

        for seg in segments:
            paths.append({"ref_temperature": t0, "coords": seg})

    return paths


def generate_moist_adiabats(transform, p_data, ref_temperatures, ref_pressure=1000):
    paths = []

    for t0 in ref_temperatures:
        p = p_data * units.hPa
        t_c = moist_lapse(p, t0 * units.degC, reference_pressure=ref_pressure * units.hPa)

        points_data = np.column_stack([t_c.m, p_data])
        coords = transform(points_data)
        segments = _clip_and_round(coords)

        for seg in segments:
            paths.append({"ref_temperature": t0, "coords": seg})

    return paths


def generate_mixing_ratio_lines(transform, p_data, w_values):
    paths = []

    for w_val in w_values:
        w = w_val * units("g/kg")
        p = p_data * units.hPa

        e = (w * p) / (0.622 * units("kg/kg") + w)
        e = e.to("hPa")
        t_d = dewpoint(e).to("degC")

        points_data = np.column_stack([t_d.m, p_data])
        coords = transform(points_data)
        segments = _clip_and_round(coords)

        for seg in segments:
            paths.append({"value": w_val, "coords": seg})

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
