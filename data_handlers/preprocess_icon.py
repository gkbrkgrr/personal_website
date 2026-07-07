#!/usr/bin/env python3
"""
Preprocess ICON GRIB2 files into web-friendly .dat + .json pairs.

Uses a precomputed Delaunay-based interpolation lookup table (built by
build_icon_lookup.py) to regrid ICON's native icosahedral mesh onto a
regular 0.25° lat/lon grid. Extracts selected variables, stacks all
forecast steps into compact float32 binary arrays with JSON sidecars.

Usage:
    cd /home/gkbrkgrr/Desktop/personal_website
    .venv/bin/python data_handlers/preprocess_icon.py --cycle 2026070300 --steps 0 120

Output goes to data/preprocessed/icon/<cycle_hour>/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

import cfgrib
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRIB_DIR = PROJECT_ROOT / "data" / "raster_data" / "icon"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "preprocessed" / "icon"
DEFAULT_LOOKUP = DEFAULT_GRIB_DIR / "icon_lookup.npz"

BBOX = dict(north=90.0, south=-90.0, west=-180.0, east=180.0)

SHADE_VARIABLES = [
    "t2m", "d2m", "rh2m", "rh700", "tmp850", "tmp700", "tmp500", "tmp300", "tmp200",
    "prmsl", "hgt500", "tp", "rvort850", "rvort700", "rvort500", "thickness", "tcc", "cape",
]
ISOLINE_VARIABLES = [
    "t2m", "d2m", "rh2m", "rh700",
    "tmp850", "tmp700", "tmp500", "tmp300", "tmp200",
    "prmsl", "tp",
    "hgt850", "hgt700", "hgt500", "hgt300", "hgt200",
    "rvort850", "rvort700", "rvort500",
    "thickness", "tcc", "cape",
]
WIND_VARIABLES = [
    "wind10m", "wind850", "wind700", "wind500", "wind300", "wind200",
]

PROFILE_VARIABLES = [
    "tmp1000", "tmp925", "tmp250",
    "dpt1000", "dpt925", "dpt850", "dpt700", "dpt500", "dpt300", "dpt250", "dpt200",
    "rh2m", "rh1000", "rh925", "rh850", "rh500", "rh300", "rh200",
    "hgt1000", "hgt925", "hgt250",
    "wind1000", "wind925", "wind250",
]

ALL_VARIABLES = sorted(set(SHADE_VARIABLES + ISOLINE_VARIABLES + WIND_VARIABLES + PROFILE_VARIABLES))

VAR_META = {
    "t2m":     {"description": "2m Temperature",           "units": "°C",     "components": None},
    "d2m":     {"description": "2m Dew Point",              "units": "°C",     "components": None},
    "rh2m":    {"description": "2m Relative Humidity",      "units": "%",      "components": None},
    "rh700":   {"description": "700mb Relative Humidity",   "units": "%",      "components": None},
    "rh1000":  {"description": "1000mb Relative Humidity",  "units": "%",      "components": None},
    "rh925":   {"description": "925mb Relative Humidity",   "units": "%",      "components": None},
    "rh850":   {"description": "850mb Relative Humidity",   "units": "%",      "components": None},
    "rh500":   {"description": "500mb Relative Humidity",   "units": "%",      "components": None},
    "rh300":   {"description": "300mb Relative Humidity",   "units": "%",      "components": None},
    "rh200":   {"description": "200mb Relative Humidity",   "units": "%",      "components": None},
    "prmsl":   {"description": "Mean Sea Level Pressure",   "units": "hPa",    "components": None},
    "hgt500":  {"description": "500mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt850":  {"description": "850mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt700":  {"description": "700mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt300":  {"description": "300mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt200":  {"description": "200mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt250":  {"description": "250mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt1000": {"description": "1000mb Geopotential Height","units": "gpdam",  "components": None},
    "hgt925":  {"description": "925mb Geopotential Height", "units": "gpdam",  "components": None},
    "tmp850":  {"description": "850mb Temperature",         "units": "°C",     "components": None},
    "tmp700":  {"description": "700mb Temperature",         "units": "°C",     "components": None},
    "tmp500":  {"description": "500mb Temperature",         "units": "°C",     "components": None},
    "tmp300":  {"description": "300mb Temperature",         "units": "°C",     "components": None},
    "tmp200":  {"description": "200mb Temperature",         "units": "°C",     "components": None},
    "tmp1000": {"description": "1000mb Temperature",        "units": "°C",     "components": None},
    "tmp925":  {"description": "925mb Temperature",         "units": "°C",     "components": None},
    "tmp250":  {"description": "250mb Temperature",         "units": "°C",     "components": None},
    "dpt1000": {"description": "1000mb Dew Point",          "units": "°C",     "components": None},
    "dpt925":  {"description": "925mb Dew Point",           "units": "°C",     "components": None},
    "dpt850":  {"description": "850mb Dew Point",           "units": "°C",     "components": None},
    "dpt700":  {"description": "700mb Dew Point",           "units": "°C",     "components": None},
    "dpt500":  {"description": "500mb Dew Point",           "units": "°C",     "components": None},
    "dpt300":  {"description": "300mb Dew Point",           "units": "°C",     "components": None},
    "dpt250":  {"description": "250mb Dew Point",           "units": "°C",     "components": None},
    "dpt200":  {"description": "200mb Dew Point",           "units": "°C",     "components": None},
    "tp":      {"description": "Total Accumulated Precip.", "units": "kg/m^2", "components": None},
    "rvort850":{"description": "850mb Relative Vorticity",  "units": "10^-5/s","components": None},
    "rvort700":{"description": "700mb Relative Vorticity",  "units": "10^-5/s","components": None},
    "rvort500":{"description": "500mb Relative Vorticity",  "units": "10^-5/s","components": None},
    "thickness":{"description": "500-1000mb Thickness",     "units": "gpdam",  "components": None},
    "tcc":      {"description": "Total Cloud Cover",         "units": "%",      "components": None},
    "cape":     {"description": "Convective Available PE",   "units": "J/kg",   "components": None},
    "wind10m":  {"description": "10m Wind",                 "units": "m/s",    "components": ["u10", "v10"]},
    "wind850":  {"description": "850mb Wind",               "units": "m/s",    "components": ["u850", "v850"]},
    "wind700":  {"description": "700mb Wind",               "units": "m/s",    "components": ["u700", "v700"]},
    "wind500":  {"description": "500mb Wind",               "units": "m/s",    "components": ["u500", "v500"]},
    "wind300":  {"description": "300mb Wind",               "units": "m/s",    "components": ["u300", "v300"]},
    "wind200":  {"description": "200mb Wind",               "units": "m/s",    "components": ["u200", "v200"]},
    "wind250":  {"description": "250mb Wind",               "units": "m/s",    "components": ["u250", "v250"]},
    "wind1000": {"description": "1000mb Wind",              "units": "m/s",    "components": ["u1000", "v1000"]},
    "wind925":  {"description": "925mb Wind",               "units": "m/s",    "components": ["u925", "v925"]},
}

ISOBARIC_LEVELS = [1000, 925, 850, 700, 500, 300, 250, 200]
Z_DIVISOR = 9.80665  # geopotential (m²/s²) → geopotential metres
Z_DECAMETER = 10.0   # metres → decametres
EARTH_RADIUS = 6.371e6

MissingFloat = -9999.0


def _compute_rvort(
    u_grid: np.ndarray, v_grid: np.ndarray, lat: np.ndarray, mask: np.ndarray,
) -> np.ndarray:
    """Compute relative vorticity on a regular lat/lon grid via centred differences.

    ζ = ∂v/∂x - ∂u/∂y,  scaled to 10⁻⁵ s⁻¹.
    u_grid, v_grid: (nlat, nlon) arrays already in m/s.
    lat: (nlat,) in degrees.
    mask: (nlat, nlon) bool, True where data is missing.
    """
    nlat, nlon = u_grid.shape
    dlat_rad = np.deg2rad(0.25)
    dlon_rad = np.deg2rad(0.25)
    cos_lat = np.cos(np.deg2rad(lat))

    padded_mask = mask.copy()
    padded_mask[1:, :] |= mask[:-1, :]
    padded_mask[:-1, :] |= mask[1:, :]
    padded_mask[:, 1:] |= mask[:, :-1]
    padded_mask[:, :-1] |= mask[:, 1:]

    u = u_grid.astype(float)
    v = v_grid.astype(float)
    u[mask] = np.nan
    v[mask] = np.nan

    dvdx = np.empty_like(u)
    for j in range(nlat):
        dvdx[j, :] = np.gradient(v[j, :], dlon_rad)

    dudy = np.empty_like(v)
    for i in range(nlon):
        dudy[:, i] = np.gradient(u[:, i], -dlat_rad)

    dvdx /= EARTH_RADIUS * cos_lat[:, np.newaxis]
    dudy /= EARTH_RADIUS

    zeta = dvdx - dudy           # s⁻¹
    rvort = zeta * 1e5           # 10⁻⁵ s⁻¹

    rvort[padded_mask] = MissingFloat
    rvort[np.isnan(rvort)] = MissingFloat
    return rvort.astype(np.float32)


class LookupTable:
    """Precomputed ICON regridding weights."""

    def __init__(self, path: Path):
        d = np.load(path)
        self.vi = d["vertex_indices"]       # (nlat, nlon, 3) int32
        self.bw = d["barycentric_weights"]   # (nlat, nlon, 3) float32
        self.mask = d["mask"]                 # (nlat, nlon) bool
        self.nlat = self.mask.shape[0]
        self.nlon = self.mask.shape[1]
        self.lat = d["lat_grid"]             # (nlat,) float64

    def regrid(self, field_1d: np.ndarray) -> np.ndarray:
        """Regrid a (ncells,) ICON field to (nlat, nlon) via barycentric interpolation."""
        v0 = field_1d[self.vi[:, :, 0]]
        v1 = field_1d[self.vi[:, :, 1]]
        v2 = field_1d[self.vi[:, :, 2]]
        out = self.bw[:, :, 0] * v0 + self.bw[:, :, 1] * v1 + self.bw[:, :, 2] * v2
        out[self.mask] = MissingFloat
        return out


class IconReader:
    """Reads a merged ICON GRIB2 file using cfgrib."""

    def __init__(self, filepath: Path):
        self.fp = filepath
        self._pressure_levels: list[int] = []

    def read_surface(self) -> dict[str, np.ndarray]:
        """Read single-level surface variables: 2t, 2d, 2r, 10u, 10v, prmsl, tp."""
        result: dict[str, np.ndarray] = {}

        filters = [
            # Must read separately: heightAboveGround:2 (2t, 2d, 2r) and :10 (10u, 10v) conflict
            {"typeOfLevel": "heightAboveGround", "level": 2},
            {"typeOfLevel": "heightAboveGround", "level": 10},
            {"typeOfLevel": "meanSea"},
            {"typeOfLevel": "surface"},
        ]
        for fk in filters:
            try:
                ds = cfgrib.open_dataset(str(self.fp), filter_by_keys=fk)
                for vn in ds.data_vars:
                    result[vn] = ds[vn].values.astype(np.float32)
                ds.close()
            except Exception as exc:
                print(f"  [warn] surface {fk}: {exc}", file=sys.stderr)
        return result

    def read_isobaric(self) -> dict[str, dict[int, np.ndarray]]:
        """Read isobaric vars: returns {var_name: {level_hpa: array}}."""
        result: dict[str, dict[int, np.ndarray]] = {}
        try:
            ds = cfgrib.open_dataset(
                str(self.fp), filter_by_keys={"typeOfLevel": "isobaricInhPa"}
            )
            levels = [int(lev) for lev in ds.isobaricInhPa.values]
            self._pressure_levels = levels
            for vn in ds.data_vars:
                result[vn] = {}
                for i, lev in enumerate(levels):
                    result[vn][lev] = ds[vn].values[i].astype(np.float32)
            ds.close()
        except Exception as exc:
            print(f"  [warn] isobaric: {exc}", file=sys.stderr)
        return result

    @property
    def pressure_levels(self) -> list[int]:
        return self._pressure_levels


def _make_wind(u_arr: np.ndarray | None, v_arr: np.ndarray | None,
               shape: tuple[int, int]) -> np.ndarray:
    """Stack u/v into a (2, nlat, nlon) wind array."""
    if u_arr is not None and v_arr is not None:
        arr = np.stack([u_arr, v_arr]).astype(np.float32)
    elif u_arr is not None:
        missing = np.full(shape, MissingFloat, dtype=np.float32)
        arr = np.stack([u_arr, missing]).astype(np.float32)
    elif v_arr is not None:
        missing = np.full(shape, MissingFloat, dtype=np.float32)
        arr = np.stack([missing, v_arr]).astype(np.float32)
    else:
        arr = np.full((2,) + shape, MissingFloat, dtype=np.float32)
    arr[np.isnan(arr)] = MissingFloat
    return arr


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--grib-dir", default=str(DEFAULT_GRIB_DIR))
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    p.add_argument("--lookup", default=str(DEFAULT_LOOKUP),
                   help="Path to icon_lookup.npz")
    p.add_argument("--cycle", required=True, help="UTC cycle in YYYYMMDDHH format")
    p.add_argument("--steps", nargs=2, type=int, default=[0, 120],
                   metavar=("FIRST", "LAST"), help="First and last forecast hour (default: 0 120)")
    p.add_argument("--variables", nargs="*", choices=ALL_VARIABLES,
                   help="Variables to extract (default: all)")
    args = p.parse_args()

    grib_root = Path(args.grib_dir)
    cycle_hour = args.cycle[-2:]
    grib_cycle_dir = grib_root / cycle_hour
    if not grib_cycle_dir.is_dir():
        print(f"GRIB directory not found: {grib_cycle_dir}", file=sys.stderr)
        return 2

    lookup_path = Path(args.lookup).expanduser()
    if not lookup_path.exists():
        print(f"Lookup table not found: {lookup_path}", file=sys.stderr)
        print("Run build_icon_lookup.py first.", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir).expanduser() / cycle_hour
    output_dir.mkdir(parents=True, exist_ok=True)

    first_step, last_step = args.steps
    all_steps = list(range(first_step, last_step + 1))
    selected_vars = args.variables if args.variables else ALL_VARIABLES
    selected_vars = [v for v in selected_vars if v in VAR_META]

    print(f"Cycle: {args.cycle}, Steps: {first_step}-{last_step} ({len(all_steps)} steps)")
    print(f"Variables: {', '.join(sorted(selected_vars))}")
    print(f"Output: {output_dir}")

    print("Loading interpolation lookup table ...")
    lookup = LookupTable(lookup_path)
    ngrid = (lookup.nlat, lookup.nlon)
    print(f"  Grid: {lookup.nlat} lat × {lookup.nlon} lon")
    print(f"  Masked points: {lookup.mask.sum():,} / {lookup.mask.size:,}")

    out_files = {}
    for v in selected_vars:
        out_files[v] = open(output_dir / f"{v}.dat", "wb")

    step_numbers: list[int] = []

    for step in all_steps:
        fname = f"icon_{args.cycle}_{step:03d}.grib2"
        filepath = grib_cycle_dir / fname
        if not filepath.exists():
            print(f"  [{step:03d}] SKIP (no file): {fname}", file=sys.stderr)
            continue

        print(f"  [{step:03d}] Reading {fname} ...")
        reader = IconReader(filepath)
        surf = reader.read_surface()
        iso = reader.read_isobaric()

        for v in selected_vars:
            meta = VAR_META[v]

            if v == "rvort850":
                u_reg = lookup.regrid(iso["u"].get(850)) if "u" in iso and 850 in iso["u"] else None
                v_reg = lookup.regrid(iso["v"].get(850)) if "v" in iso and 850 in iso["v"] else None
                if u_reg is not None and v_reg is not None:
                    arr = _compute_rvort(u_reg, v_reg, lookup.lat, lookup.mask)
                else:
                    arr = np.full(ngrid, MissingFloat, dtype=np.float32)
                arr.tofile(out_files[v])
                continue

            if v == "rvort700":
                u_reg = lookup.regrid(iso["u"].get(700)) if "u" in iso and 700 in iso["u"] else None
                v_reg = lookup.regrid(iso["v"].get(700)) if "v" in iso and 700 in iso["v"] else None
                if u_reg is not None and v_reg is not None:
                    arr = _compute_rvort(u_reg, v_reg, lookup.lat, lookup.mask)
                else:
                    arr = np.full(ngrid, MissingFloat, dtype=np.float32)
                arr.tofile(out_files[v])
                continue

            if v == "rvort500":
                u_reg = lookup.regrid(iso["u"].get(500)) if "u" in iso and 500 in iso["u"] else None
                v_reg = lookup.regrid(iso["v"].get(500)) if "v" in iso and 500 in iso["v"] else None
                if u_reg is not None and v_reg is not None:
                    arr = _compute_rvort(u_reg, v_reg, lookup.lat, lookup.mask)
                else:
                    arr = np.full(ngrid, MissingFloat, dtype=np.float32)
                arr.tofile(out_files[v])
                continue

            # ── Wind variables ──
            if meta["components"]:
                u_arr: np.ndarray | None = None
                v_arr: np.ndarray | None = None

                if v == "wind10m":
                    if "u10" in surf:
                        u_arr = lookup.regrid(surf["u10"])
                    if "v10" in surf:
                        v_arr = lookup.regrid(surf["v10"])
                else:
                    lev = int(v.replace("wind", ""))
                    if "u" in iso and lev in iso["u"]:
                        u_arr = lookup.regrid(iso["u"][lev])
                    if "v" in iso and lev in iso["v"]:
                        v_arr = lookup.regrid(iso["v"][lev])

                arr = _make_wind(u_arr, v_arr, ngrid)
                arr.tofile(out_files[v])
                continue

            # ── Scalar variables from surface ──
            if v == "t2m":
                raw = surf.get("t2m")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = (arr - 273.15).astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "d2m":
                raw = surf.get("d2m")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = (arr - 273.15).astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "rh2m":
                raw = surf.get("r2")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = arr.astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "prmsl":
                raw = surf.get("prmsl")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = (arr / 100.0).astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "tp":
                raw = surf.get("tp")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = arr.astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "tcc":
                raw = surf.get("clct")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = arr.astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "cape":
                raw = surf.get("CAPE_CON")
                if raw is None:
                    raw = surf.get("cape_con")
                if raw is None:
                    raw = surf.get("cape")
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = arr.astype(np.float32)
                arr[lookup.mask] = MissingFloat

            # ── Scalar variables from isobaric ──
            elif v.startswith("tmp"):
                lev = int(v[3:])
                raw = iso.get("t", {}).get(lev)
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = (arr - 273.15).astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v.startswith("hgt"):
                lev = int(v[3:])
                raw = iso.get("z", {}).get(lev)
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = (arr / Z_DIVISOR / Z_DECAMETER).astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v.startswith("rh"):
                lev = int(v[2:])
                raw = iso.get("r", {}).get(lev)
                arr = lookup.regrid(raw) if raw is not None else np.full(ngrid, MissingFloat, dtype=np.float32)
                arr = arr.astype(np.float32)
                arr[lookup.mask] = MissingFloat

            elif v.startswith("dpt"):
                lev = int(v[3:])
                t_raw = iso.get("t", {}).get(lev)
                r_raw = iso.get("r", {}).get(lev)
                if t_raw is not None and r_raw is not None:
                    t_c = lookup.regrid(t_raw) - 273.15
                    rh = lookup.regrid(r_raw)
                    a, b = 17.27, 237.7
                    gamma = (a * t_c) / (b + t_c) + np.log(np.maximum(rh, 0.01) / 100.0)
                    td = (b * gamma) / (a - gamma)
                    arr = td.astype(np.float32)
                else:
                    arr = np.full(ngrid, MissingFloat, dtype=np.float32)
                arr[lookup.mask] = MissingFloat

            elif v == "thickness":
                z500 = iso.get("z", {}).get(500)
                z1000 = iso.get("z", {}).get(1000)
                if z500 is not None and z1000 is not None:
                    g500 = lookup.regrid(z500)
                    g1000 = lookup.regrid(z1000)
                    arr = ((g500 - g1000) / Z_DIVISOR / Z_DECAMETER).astype(np.float32)
                else:
                    arr = np.full(ngrid, MissingFloat, dtype=np.float32)
                arr[lookup.mask] = MissingFloat

            else:
                arr = np.full(ngrid, MissingFloat, dtype=np.float32)

            arr[np.isnan(arr)] = MissingFloat
            arr.tofile(out_files[v])

        step_numbers.append(step)

    for v in selected_vars:
        out_files[v].close()

    for v in selected_vars:
        meta = VAR_META[v]
        dat_path = output_dir / f"{v}.dat"
        json_path = output_dir / f"{v}.json"
        metadata = {
            "var": v,
            "description": meta["description"],
            "units": meta["units"],
            "components": meta["components"],
            "model": "icon",
            "cycle": args.cycle,
            "steps": step_numbers,
            "nsteps": len(step_numbers),
            "nlat": lookup.nlat,
            "nlon": lookup.nlon,
            "latMin": float(BBOX["south"]),
            "latMax": float(BBOX["north"]),
            "lonMin": float(BBOX["west"]),
            "lonMax": float(BBOX["east"]),
            "dlat": -0.25,
            "dlon": 0.25,
            "dtype": "float32",
            "byteOrder": "little",
            "missing": MissingFloat,
            "shape": [(2 if meta["components"] else 1) * len(step_numbers), lookup.nlat, lookup.nlon]
                     if meta["components"] else [len(step_numbers), lookup.nlat, lookup.nlon],
        }
        with open(json_path, "w") as f:
            json.dump(metadata, f, indent=2)
        size_mb = dat_path.stat().st_size / (1024 * 1024)
        print(f"  {v}.dat ({size_mb:.1f} MB)  {v}.json")

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
