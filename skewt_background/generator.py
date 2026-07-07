import json
import logging
from datetime import datetime, timezone

import numpy as np

from . import defaults, styles
from .border import generate_border
from .curves import generate_dry_adiabats, generate_moist_adiabats, generate_mixing_ratio_lines
from .grid import generate_isobars, generate_isotherms
from .labels import adiabat_labels, mixing_ratio_labels, pressure_labels, temperature_labels
from .transforms import build_normalizer

logger = logging.getLogger(__name__)


class BackgroundGenerator:
    def __init__(
        self,
        tmin=defaults.DEFAULT_TMIN,
        tmax=defaults.DEFAULT_TMAX,
        pmin=defaults.DEFAULT_PMIN,
        pmax=defaults.DEFAULT_PMAX,
        rotation=defaults.DEFAULT_ROTATION,
        custom_styles=None,
    ):
        self.tmin = tmin
        self.tmax = tmax
        self.pmin = pmin
        self.pmax = pmax
        self.rotation = rotation
        self._grid_tmin = tmin - defaults.EXTRA_COLD_ISOTHERMS
        self._grid_tmax = tmax

        self._grid_styles = {
            k: v.to_dict() if hasattr(v, "to_dict") else dict(v)
            for k, v in styles.DEFAULT_STYLES.items()
        }
        if custom_styles:
            self._grid_styles.update(custom_styles)

    def generate(self):
        logger.info(
            "Generating Skew-T background: T=[%d,%d], P=[%d,%d], rotation=%d",
            self.tmin,
            self.tmax,
            self.pmin,
            self.pmax,
            self.rotation,
        )

        transform, fig, _ = build_normalizer(
            self.tmin, self.tmax, self.pmin, self.pmax, self.rotation
        )

        try:
            major_isobar_levels = [
                p for p in defaults.MAJOR_ISOBARS if self.pmin <= p <= self.pmax
            ]
            minor_isobar_levels = self._minor_isobar_levels()

            major_isotherm_values = self._major_isotherm_values()
            minor_isotherm_values = self._minor_isotherm_values()

            p_curve = np.logspace(
                np.log10(self.pmax), np.log10(self.pmin), defaults.CURVE_N_POINTS
            )

            logger.info("  Generating isobars...")
            major_isobars = generate_isobars(
                transform, major_isobar_levels, self.tmin, self.tmax
            )
            minor_isobars = generate_isobars(
                transform, minor_isobar_levels, self.tmin, self.tmax
            )

            logger.info("  Generating isotherms...")
            major_isotherms = generate_isotherms(
                transform, major_isotherm_values, self.pmin, self.pmax
            )
            minor_isotherms = generate_isotherms(
                transform, minor_isotherm_values, self.pmin, self.pmax
            )

            logger.info("  Generating dry adiabats...")
            dry_adiabats = generate_dry_adiabats(
                transform, p_curve, defaults.DRY_ADIABAT_REF_TEMPS
            )

            logger.info("  Generating moist adiabats...")
            moist_adiabats = generate_moist_adiabats(
                transform, p_curve, defaults.MOIST_ADIABAT_REF_TEMPS
            )

            logger.info("  Generating mixing ratio lines...")
            mixing_lines = generate_mixing_ratio_lines(
                transform, p_curve, defaults.MIXING_RATIO_VALUES
            )

            logger.info("  Generating border...")
            border = generate_border()

            logger.info("  Generating labels...")
            p_labels = pressure_labels(major_isobars)
            t_labels = temperature_labels(major_isotherms, self.tmin, self.tmax)
            dry_labels = adiabat_labels(dry_adiabats)
            moist_labels = adiabat_labels(moist_adiabats)
            mr_labels = mixing_ratio_labels(mixing_lines)

            data = {
                "metadata": {
                    "generator": "skewt_background",
                    "version": "1.0.0",
                    "date_generated": datetime.now(timezone.utc).isoformat(),
                    "tmin": self.tmin,
                    "tmax": self.tmax,
                    "pmin": self.pmin,
                    "pmax": self.pmax,
                    "rotation": self.rotation,
                },
                "grid": {
                    "isobars": {
                        "major": {
                            "style": self._grid_styles["major_isobar"],
                            "paths": major_isobars,
                        },
                        "minor": {
                            "style": self._grid_styles["minor_isobar"],
                            "paths": minor_isobars,
                        },
                    },
                    "isotherms": {
                        "major": {
                            "style": self._grid_styles["major_isotherm"],
                            "paths": major_isotherms,
                        },
                        "minor": {
                            "style": self._grid_styles["minor_isotherm"],
                            "paths": minor_isotherms,
                        },
                    },
                },
                "adiabats": {
                    "dry": {
                        "style": self._grid_styles["dry_adiabat"],
                        "paths": dry_adiabats,
                    },
                    "moist": {
                        "style": self._grid_styles["moist_adiabat"],
                        "paths": moist_adiabats,
                    },
                },
                "mixing_ratio": {
                    "style": self._grid_styles["mixing_ratio"],
                    "paths": mixing_lines,
                },
                "border": {
                    "style": self._grid_styles["border"],
                    "coords": border,
                },
                "labels": {
                    "pressure": p_labels,
                    "temperature": t_labels,
                    "dry_adiabat": dry_labels,
                    "moist_adiabat": moist_labels,
                    "mixing_ratio": mr_labels,
                },
            }

            logger.info("  Done.")
            return data

        finally:
            import matplotlib.pyplot as plt

            plt.close(fig)

    def write(self, filepath):
        data = self.generate()
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        logger.info("Wrote background JSON to %s", filepath)

    def _minor_isobar_levels(self):
        levels = []
        spacing = defaults.MINOR_ISOBAR_SPACING
        start = int(np.ceil(self.pmin / spacing) * spacing)
        end = int(self.pmax)
        for p in range(start, end + 1, spacing):
            if p not in defaults.MAJOR_ISOBARS and self.pmin <= p <= self.pmax:
                levels.append(p)
        return sorted(levels, reverse=True)

    def _major_isotherm_values(self):
        values = []
        start = int(np.ceil(self._grid_tmin / defaults.MAJOR_ISOTHERM_SPACING) * defaults.MAJOR_ISOTHERM_SPACING)
        end = self._grid_tmax
        for t in range(start, end + 1, defaults.MAJOR_ISOTHERM_SPACING):
            if self._grid_tmin <= t <= self._grid_tmax:
                values.append(t)
        return values

    def _minor_isotherm_values(self):
        values = []
        spacing = defaults.MINOR_ISOTHERM_SPACING
        start = int(np.ceil(self._grid_tmin / spacing) * spacing)
        end = self._grid_tmax
        for t in range(start, end + 1, spacing):
            if t % defaults.MAJOR_ISOTHERM_SPACING != 0 and self._grid_tmin <= t <= self._grid_tmax:
                values.append(t)
        return values
