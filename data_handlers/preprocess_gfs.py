#!/usr/bin/env python3
"""
Preprocess GFS GRIB2 files into web-friendly .dat + .json pairs.

Extracts selected variables for the full global grid, stacks all forecast
steps into compact float32 binary arrays with JSON metadata sidecars.

Usage:
    cd /home/gkbrkgrr/Desktop/personal_website
    .venv/bin/python data_handlers/preprocess_gfs.py --cycle 2026062600 --steps 0 120

Output goes to data/preprocessed/gfs/<cycle_hour>/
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
DEFAULT_GRIB_DIR = PROJECT_ROOT / "data" / "raster_data" / "gfs"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "preprocessed" / "gfs"

BBOX = dict(north=90.0, south=-90.0, west=-180.0, east=180.0)
GFS_LAT = np.arange(90.0, -90.01, -0.25, dtype=np.float64)
GFS_LON = np.arange(0.0, 360.0, 0.25, dtype=np.float64)

SHADE_VARIABLES = ["t2m", "d2m", "rh2m", "rh700", "tmp850", "tmp700", "tmp500", "tmp300", "tmp200", "prmsl", "hgt500", "tp", "rvort850", "rvort700", "rvort500", "thickness", "tcc", "cape"]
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
    "hgt250":  {"description": "250mb Geopotential Height", "units": "gpdam",  "components": None},
    "hgt200":  {"description": "200mb Geopotential Height", "units": "gpdam",  "components": None},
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
    "rvort850":{"description": "850mb Relative Vorticity",   "units": "10^-5/s","components": None},
    "rvort700":{"description": "700mb Relative Vorticity",   "units": "10^-5/s","components": None},
    "rvort500":{"description": "500mb Relative Vorticity",   "units": "10^-5/s","components": None},
    "thickness":{"description": "500-1000mb Thickness",     "units": "gpdam",  "components": None},
    "tcc":      {"description": "Total Cloud Cover",         "units": "%",      "components": None},
    "cape":     {"description": "Convective Available PE",   "units": "J/kg",   "components": None},
    "wind10m":  {"description": "10m Wind",                 "units": "m/s",    "components": ["u10", "v10"]},
    "wind850":  {"description": "850mb Wind",               "units": "m/s",    "components": ["u850", "v850"]},
    "wind700":  {"description": "700mb Wind",               "units": "m/s",    "components": ["u700", "v700"]},
    "wind500":  {"description": "500mb Wind",               "units": "m/s",    "components": ["u500", "v500"]},
    "wind300":  {"description": "300mb Wind",               "units": "m/s",    "components": ["u300", "v300"]},
    "wind250":  {"description": "250mb Wind",               "units": "m/s",    "components": ["u250", "v250"]},
    "wind200":  {"description": "200mb Wind",               "units": "m/s",    "components": ["u200", "v200"]},
    "wind1000": {"description": "1000mb Wind",              "units": "m/s",    "components": ["u1000", "v1000"]},
    "wind925":  {"description": "925mb Wind",               "units": "m/s",    "components": ["u925", "v925"]},
}


def _is_temp(raw_key: str) -> bool:
    """True if the raw GRIB key represents a temperature variable (Kelvin)."""
    if raw_key in ("t2m", "d2m"):
        return True
    # Isobaric temps: t850, t700, t500, t300, t250, t200 etc.
    if raw_key.startswith("t") and raw_key[1:].isdigit():
        return True
    return False


def compute_bbox_indices():
    north, south = BBOX["north"], BBOX["south"]
    west, east = BBOX["west"], BBOX["east"]

    lat_idx_start = int(round((90.0 - north) / 0.25))
    lat_idx_end = int(round((90.0 - south) / 0.25))

    if west < 0:
        west = west + 360
    if east < 0:
        east = east + 360

    lon_rolled = np.roll(GFS_LON, -int(round(west / 0.25)))
    roll_shift = int(round(west / 0.25))
    if east == west:
        nlon = len(GFS_LON)
    else:
        nlon = int(round((east - west + 360) % 360 / 0.25)) + 1

    return lat_idx_start, lat_idx_end, roll_shift, nlon


def subset_grid(grid_2d: np.ndarray, lat_start: int, lat_end: int,
                roll_shift: int, nlon: int) -> np.ndarray:
    rolled = np.roll(grid_2d, -roll_shift, axis=-1)
    return rolled[lat_start:lat_end + 1, :nlon].copy()


def extract_surface(filepath: Path, lat_start: int, lat_end: int,
                    roll_shift: int, nlon: int) -> dict:
    ds = cfgrib.open_dataset(str(filepath), filter_by_keys={"typeOfLevel": "surface"})
    result = {}
    for var in ["tp", "cape"]:
        if var in ds:
            result[var] = subset_grid(
                ds[var].values, lat_start, lat_end, roll_shift, nlon
            ).astype(np.float32)
    ds.close()
    return result


def extract_atmosphere(filepath: Path, lat_start: int, lat_end: int,
                       roll_shift: int, nlon: int) -> dict:
    result = {}
    for lvl_type in ("entireAtmosphere", "atmosphere"):
        try:
            ds = cfgrib.open_dataset(str(filepath), filter_by_keys={"typeOfLevel": lvl_type})
            for var in ds:
                if var in ("latitude", "longitude", "valid_time"):
                    continue
                result[var] = subset_grid(
                    ds[var].values, lat_start, lat_end, roll_shift, nlon
                ).astype(np.float32)
            ds.close()
            if result:
                break
        except Exception:
            continue
    return result


def extract_height_above_ground(filepath: Path, level: int,
                                lat_start: int, lat_end: int,
                                roll_shift: int, nlon: int) -> dict:
    ds = cfgrib.open_dataset(
        str(filepath),
        filter_by_keys={"typeOfLevel": "heightAboveGround", "level": level},
    )
    result = {}
    for var in ds:
        if var in ("latitude", "longitude", "heightAboveGround", "valid_time"):
            continue
        result[var] = subset_grid(
            ds[var].values, lat_start, lat_end, roll_shift, nlon
        ).astype(np.float32)
    ds.close()
    return result


def extract_mean_sea(filepath: Path, lat_start: int, lat_end: int,
                     roll_shift: int, nlon: int) -> dict:
    ds = cfgrib.open_dataset(str(filepath), filter_by_keys={"typeOfLevel": "meanSea"})
    result = {}
    for var in ds:
        if var in ("latitude", "longitude", "valid_time"):
            continue
        result[var] = subset_grid(
            ds[var].values, lat_start, lat_end, roll_shift, nlon
        ).astype(np.float32)
    ds.close()
    return result


def extract_isobaric(filepath: Path, lat_start: int, lat_end: int,
                     roll_shift: int, nlon: int) -> dict:
    ds = cfgrib.open_dataset(
        str(filepath), filter_by_keys={"typeOfLevel": "isobaricInhPa"}
    )
    result = {}
    levels = ds.isobaricInhPa.values
    for var in ds:
        if var in ("latitude", "longitude", "isobaricInhPa", "valid_time"):
            continue
        for i, lev in enumerate(levels):
            lev_int = int(lev)
            grid = subset_grid(
                ds[var].values[i], lat_start, lat_end, roll_shift, nlon
            ).astype(np.float32)
            key = f"{var}{lev_int}"
            result[key] = grid
    ds.close()
    return result


def collect_from_step(filepath: Path, lat_start: int, lat_end: int,
                      roll_shift: int, nlon: int) -> dict:
    step_data: dict[str, np.ndarray] = {}

    try:
        step_data.update(
            extract_height_above_ground(filepath, 2, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] 2m vars: {exc}", file=sys.stderr)

    try:
        step_data.update(
            extract_height_above_ground(filepath, 10, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] 10m vars: {exc}", file=sys.stderr)

    try:
        step_data.update(
            extract_mean_sea(filepath, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] MSLP: {exc}", file=sys.stderr)

    try:
        step_data.update(
            extract_surface(filepath, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] surface vars: {exc}", file=sys.stderr)

    try:
        step_data.update(
            extract_atmosphere(filepath, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] atmosphere vars: {exc}", file=sys.stderr)

    try:
        step_data.update(
            extract_isobaric(filepath, lat_start, lat_end, roll_shift, nlon)
        )
    except Exception as exc:
        print(f"  [warn] isobaric vars: {exc}", file=sys.stderr)

    return step_data


def map_raw_to_variable(raw_key: str) -> Optional[str]:
    mapping = {
        "t2m": "t2m", "d2m": "d2m",
        "r2": "rh2m",
        "r700": "rh700", "r1000": "rh1000", "r925": "rh925",
        "r850": "rh850", "r500": "rh500", "r300": "rh300", "r200": "rh200",
        "u10": "wind10m", "v10": "wind10m",
        "prmsl": "prmsl",
        "tp": "tp",
        "gh500": "hgt500", "gh850": "hgt850", "gh700": "hgt700",
        "gh300": "hgt300", "gh250": "hgt250", "gh200": "hgt200",
        "gh1000": "hgt1000", "gh925": "hgt925",
        "t850": "tmp850", "t700": "tmp700", "t500": "tmp500",
        "t300": "tmp300", "t250": "tmp250", "t200": "tmp200",
        "t1000": "tmp1000", "t925": "tmp925",
        "u850": "wind850", "v850": "wind850",
        "u700": "wind700", "v700": "wind700",
        "u500": "wind500", "v500": "wind500",
        "u300": "wind300", "v300": "wind300",
        "u250": "wind250", "v250": "wind250",
        "u200": "wind200", "v200": "wind200",
        "u1000": "wind1000", "v1000": "wind1000",
        "u925": "wind925", "v925": "wind925",
        "absv850": "rvort850", "absv700": "rvort700", "absv500": "rvort500",
        "tcdc": "tcc",
        "cape": "cape",
    }
    return mapping.get(raw_key)


def main():
    p = argparse.ArgumentParser(description="Preprocess GFS GRIB2 for web map display")
    p.add_argument("--grib-dir", default=str(DEFAULT_GRIB_DIR))
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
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

    output_dir = Path(args.output_dir) / cycle_hour
    output_dir.mkdir(parents=True, exist_ok=True)

    first_step, last_step = args.steps
    steps = list(range(first_step, last_step + 1))
    selected_vars = args.variables if args.variables else ALL_VARIABLES
    selected_vars = [v for v in selected_vars if v in VAR_META]

    print(f"Cycle: {args.cycle}, Steps: {first_step}-{last_step} ({len(steps)} steps)")
    print(f"Region: N={BBOX['north']} S={BBOX['south']} W={BBOX['west']} E={BBOX['east']}")
    print(f"Variables: {', '.join(sorted(selected_vars))}")
    print(f"Output: {output_dir}")

    lat_start, lat_end, roll_shift, nlon = compute_bbox_indices()
    nlat = lat_end - lat_start + 1
    print(f"Grid subset: {nlat} lat x {nlon} lon")

    omega = 7.2921159e-5
    f_coriolis = 2.0 * omega * np.sin(np.deg2rad(GFS_LAT))

    scale = np.float32(1.0)
    set_to_missing = -9999.0
    missing = np.nan  # native NaN for float32

    out_files = {}
    for v in selected_vars:
        out_files[v] = open(output_dir / f"{v}.dat", "wb")

    step_numbers: list[int] = []

    for step in steps:
        fname = f"gfs_{args.cycle}_f{step:03d}.grib2"
        filepath = grib_cycle_dir / fname
        if not filepath.exists():
            print(f"  [{step:03d}] MISSING: {fname}", file=sys.stderr)
            for v in selected_vars:
                meta_v = VAR_META[v]
                if meta_v["components"]:
                    arr = np.full((2, nlat, nlon), set_to_missing, dtype=np.float32)
                else:
                    arr = np.full((nlat, nlon), set_to_missing, dtype=np.float32)
                arr.tofile(out_files[v])
            step_numbers.append(step)
            continue

        print(f"  [{step:03d}] Reading {fname} ...")
        raw = collect_from_step(filepath, lat_start, lat_end, roll_shift, nlon)

        for v in selected_vars:
            meta = VAR_META[v]
            if meta["components"]:
                comp_u, comp_v = meta["components"]
                u_key = None
                v_key = None
                for rk in raw:
                    mapped = map_raw_to_variable(rk)
                    if mapped == v:
                        if rk.startswith("u"):
                            u_key = rk
                        elif rk.startswith("v"):
                            v_key = rk

                if u_key and v_key:
                    arr = np.stack([
                        raw[u_key] * scale,
                        raw[v_key] * scale,
                    ]).astype(np.float32)
                elif u_key and not v_key:
                    arr = np.stack([
                        raw[u_key] * scale,
                        np.full_like(raw[u_key], missing),
                    ]).astype(np.float32)
                elif v_key and not u_key:
                    arr = np.stack([
                        np.full_like(raw[v_key], missing),
                        raw[v_key] * scale,
                    ]).astype(np.float32)
                else:
                    arr = np.full((2, nlat, nlon), missing, dtype=np.float32)
                arr[np.isnan(arr)] = set_to_missing
                arr.tofile(out_files[v])
            else:
                if v == "thickness":
                    if "gh500" in raw and "gh1000" in raw:
                        arr = ((raw["gh500"].astype(np.float32) - raw["gh1000"].astype(np.float32)) / 10.0).astype(np.float32)
                    else:
                        arr = np.full((nlat, nlon), missing, dtype=np.float32)
                    arr[np.isnan(arr)] = set_to_missing
                    arr.tofile(out_files[v])
                    continue

                if v.startswith("dpt"):
                    lev = v[3:]
                    t_key = f"t{lev}"
                    r_key = f"r{lev}"
                    if t_key in raw and r_key in raw:
                        t_c = raw[t_key].astype(np.float32) - 273.15
                        rh = raw[r_key].astype(np.float32)
                        a, b = 17.27, 237.7
                        gamma = (a * t_c) / (b + t_c) + np.log(np.maximum(rh, 0.01) / 100.0)
                        td = (b * gamma) / (a - gamma)
                        arr = td.astype(np.float32)
                    else:
                        arr = np.full((nlat, nlon), missing, dtype=np.float32)
                    arr[np.isnan(arr)] = set_to_missing
                    arr.tofile(out_files[v])
                    continue

                found_key = None
                for rk in raw:
                    if map_raw_to_variable(rk) == v:
                        found_key = rk
                        break
                if found_key:
                    arr = raw[found_key].astype(np.float32) * scale
                    if _is_temp(found_key):
                        arr = (arr - 273.15).astype(np.float32)
                    if found_key.startswith("gh"):
                        arr = (arr / 10.0).astype(np.float32)
                    if found_key == "prmsl":
                        arr = (arr / 100.0).astype(np.float32)
                    if found_key.startswith("absv"):
                        arr = ((arr - f_coriolis[:, np.newaxis]) * 1e5).astype(np.float32)
                else:
                    arr = np.full((nlat, nlon), missing, dtype=np.float32)
                arr[np.isnan(arr)] = set_to_missing
                arr.tofile(out_files[v])
        step_numbers.append(step)

    for v in selected_vars:
        out_files[v].close()

    out_lat = np.arange(BBOX["north"], BBOX["south"] - 0.125, -0.25, dtype=np.float64)
    out_lon = np.arange(BBOX["west"], BBOX["east"] + 0.125, 0.25, dtype=np.float64)

    for v in selected_vars:
        print(f"  Writing metadata for {v} ...")
        meta = VAR_META[v]
        dat_path = output_dir / f"{v}.dat"
        json_path = output_dir / f"{v}.json"
        metadata = {
            "var": v,
            "description": meta["description"],
            "units": meta["units"],
            "components": meta["components"],
            "cycle": args.cycle,
            "steps": step_numbers,
            "nsteps": len(step_numbers),
            "nlat": nlat,
            "nlon": nlon,
            "latMin": float(BBOX["south"]),
            "latMax": float(BBOX["north"]),
            "lonMin": float(BBOX["west"]),
            "lonMax": float(BBOX["east"]),
            "dlat": -0.25,
            "dlon": 0.25,
            "dtype": "float32",
            "byteOrder": "little",
            "missing": set_to_missing,
            "shape": [(2 if meta["components"] else 1) * len(step_numbers), nlat, nlon]
                     if meta["components"] else [len(step_numbers), nlat, nlon],
        }
        with open(json_path, "w") as f:
            json.dump(metadata, f, indent=2)

        size_mb = dat_path.stat().st_size / (1024 * 1024)
        print(f"    -> {v}.dat ({size_mb:.1f} MB), {v}.json")

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
