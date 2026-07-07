#!/usr/bin/env python3
"""
Preprocess ECMWF HRES/AIFS-single GRIB2 files into web-friendly .dat + .json pairs.

Extracts selected variables for the full global grid, stacks all forecast
steps into compact float32 binary arrays with JSON metadata sidecars.

Usage:
    cd /home/gkbrkgrr/Desktop/personal_website
    .venv/bin/python data_handlers/preprocess_ecmwf.py --cycle 2026070200 --model ecmwf-hres

Output goes to data/preprocessed/<model>/<cycle_hour>/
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
DEFAULT_GRIB_DIR = PROJECT_ROOT / "data" / "raster_data"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "preprocessed"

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
    "wind10m":  {"description": "10m Wind",                 "units": "m/s",    "components": ["10u", "10v"]},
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
    if raw_key in ("2t", "2d", "t2m", "d2m"):
        return True
    if raw_key.startswith("t") and raw_key[1:].isdigit():
        return True
    return False


def _is_u_wind(raw_key: str) -> bool:
    return raw_key == "10u" or (raw_key.startswith("u") and raw_key[1:].isdigit())


def _is_v_wind(raw_key: str) -> bool:
    return raw_key == "10v" or (raw_key.startswith("v") and raw_key[1:].isdigit())


def stream_for_model(model_name: str, cycle_hour: int) -> str:
    if model_name == "ecmwf-aifs-single":
        return "oper"
    if model_name == "ecmwf-hres":
        if cycle_hour in (0, 12):
            return "oper"
        if cycle_hour in (6, 18):
            return "scda"
        raise ValueError(f"ECMWF HRES cycles must be 00, 06, 12, or 18 UTC")
    raise ValueError(f"Unknown model {model_name!r}")


def compute_bbox_indices():
    north, south = BBOX["north"], BBOX["south"]
    west, east = BBOX["west"], BBOX["east"]

    lat_idx_start = int(round((90.0 - north) / 0.25))
    lat_idx_end = int(round((90.0 - south) / 0.25))

    nlon = len(GFS_LON)

    return lat_idx_start, lat_idx_end, 0, nlon


def subset_grid(grid_2d: np.ndarray, lat_start: int, lat_end: int,
                roll_shift: int, nlon: int) -> np.ndarray:
    rolled = np.roll(grid_2d, -roll_shift, axis=-1)
    return rolled[lat_start:lat_end + 1, :nlon].copy()


def extract_surface(filepath: Path, lat_start: int, lat_end: int,
                    roll_shift: int, nlon: int) -> dict:
    result = {}
    for grib_key, out_key, level_type in [
        ("tp", "tp", "surface"),
        ("cape", "cape", "surface"),
        ("mucape", "cape", "mostUnstableParcel"),
    ]:
        try:
            ds = cfgrib.open_dataset(str(filepath), filter_by_keys={"typeOfLevel": level_type})
            if grib_key in ds and out_key not in result:
                result[out_key] = subset_grid(
                    ds[grib_key].values, lat_start, lat_end, roll_shift, nlon
                ).astype(np.float32)
            ds.close()
        except Exception:
            pass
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
        "2t": "t2m", "2d": "d2m", "2r": "rh2m",
        "t2m": "t2m", "d2m": "d2m",
        "10u": "wind10m", "10v": "wind10m",
        "u10": "wind10m", "v10": "wind10m",
        "msl": "prmsl",
        "tp": "tp",
        "gh500": "hgt500", "gh850": "hgt850", "gh700": "hgt700",
        "gh300": "hgt300", "gh250": "hgt250", "gh200": "hgt200",
        "gh1000": "hgt1000", "gh925": "hgt925",
        "z500": "hgt500", "z850": "hgt850", "z700": "hgt700",
        "z300": "hgt300", "z250": "hgt250", "z200": "hgt200",
        "z1000": "hgt1000", "z925": "hgt925",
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
        "vo850": "rvort850", "vo700": "rvort700", "vo500": "rvort500",
        "r700": "rh700", "r1000": "rh1000", "r925": "rh925",
        "r850": "rh850", "r500": "rh500", "r300": "rh300", "r200": "rh200",
        "tcc": "tcc",
        "cape": "cape",
    }
    return mapping.get(raw_key)


def process_model(
    *,
    model_name: str,
    cycle: str,
    cycle_hour: str,
    steps: list[int],
    selected_vars: list[str],
    grib_root: Path,
    output_root: Path,
    lat_start: int,
    lat_end: int,
    roll_shift: int,
    nlon: int,
    nlat: int,
    set_to_missing: float,
    missing: float,
) -> int:
    stream = stream_for_model(model_name, int(cycle_hour))
    grib_cycle_dir = grib_root / model_name / cycle_hour
    output_dir = output_root / model_name / cycle_hour
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{'='*60}")
    print(f"Model: {model_name}, Stream: {stream}")
    print(f"Cycle: {cycle}, Steps: {steps[0]}-{steps[-1]} ({len(steps)} steps)")
    print(f"GRIB dir: {grib_cycle_dir}")
    print(f"Output:   {output_dir}")

    if not grib_cycle_dir.is_dir():
        print(f"GRIB directory not found: {grib_cycle_dir}", file=sys.stderr)
        return 1

    out_files = {}
    for v in selected_vars:
        out_files[v] = open(output_dir / f"{v}.dat", "wb")

    step_numbers: list[int] = []

    for step in steps:
        fname = f"{model_name}-{stream}_{cycle}_{step:03d}.grib2"
        filepath = grib_cycle_dir / fname
        if not filepath.exists():
            print(f"  [{step:03d}] SKIP (no file): {fname}", file=sys.stderr)
            continue

        print(f"  [{step:03d}] Reading {fname} ...")
        raw = collect_from_step(filepath, lat_start, lat_end, roll_shift, nlon)

        for v in selected_vars:
            meta = VAR_META[v]
            if meta["components"]:
                u_key = None
                v_key = None
                for rk in raw:
                    mapped = map_raw_to_variable(rk)
                    if mapped == v:
                        if _is_u_wind(rk):
                            u_key = rk
                        elif _is_v_wind(rk):
                            v_key = rk

                if u_key and v_key:
                    arr = np.stack([
                        raw[u_key],
                        raw[v_key],
                    ]).astype(np.float32)
                elif u_key and not v_key:
                    arr = np.stack([
                        raw[u_key],
                        np.full_like(raw[u_key], missing),
                    ]).astype(np.float32)
                elif v_key and not u_key:
                    arr = np.stack([
                        np.full_like(raw[v_key], missing),
                        raw[v_key],
                    ]).astype(np.float32)
                else:
                    arr = np.full((2, nlat, nlon), missing, dtype=np.float32)
                arr[np.isnan(arr)] = set_to_missing
                arr.tofile(out_files[v])
            else:
                if v == "thickness":
                    h500 = raw.get("gh500")
                    if h500 is None:
                        h500 = raw.get("z500")
                    h1000 = raw.get("gh1000")
                    if h1000 is None:
                        h1000 = raw.get("z1000")
                    if h500 is not None and h1000 is not None:
                        arr = ((h500.astype(np.float32) - h1000.astype(np.float32)) / 10.0).astype(np.float32)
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

                if v == "rh2m":
                    t_key = "t2m"
                    d_key = "d2m"
                    if t_key in raw and d_key in raw:
                        t_c = raw[t_key].astype(np.float32) - 273.15
                        d_c = raw[d_key].astype(np.float32) - 273.15
                        a, b = 17.27, 237.7
                        es_t = np.exp((a * t_c) / (b + t_c))
                        es_d = np.exp((a * d_c) / (b + d_c))
                        arr = (100.0 * es_d / es_t).astype(np.float32)
                        arr.clip(0.0, 100.0, out=arr)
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
                    arr = raw[found_key].astype(np.float32)
                    if _is_temp(found_key):
                        arr = (arr - 273.15).astype(np.float32)
                    if found_key.startswith("gh") or found_key.startswith("z"):
                        arr = (arr / 10.0).astype(np.float32)
                    if found_key == "msl":
                        arr = (arr / 100.0).astype(np.float32)
                    if found_key.startswith("vo"):
                        arr = (arr * 1e5).astype(np.float32)
                    if found_key == "tp":
                        arr = (arr * 1000.0).astype(np.float32)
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
            "model": model_name,
            "cycle": cycle,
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

    return 0


def main():
    p = argparse.ArgumentParser(description="Preprocess ECMWF GRIB2 for web map display")
    p.add_argument("--grib-dir", default=str(DEFAULT_GRIB_DIR),
                   help="Root GRIB directory (default: data/raster_data)")
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR),
                   help="Root output directory (default: data/preprocessed)")
    p.add_argument("--cycle", required=True, help="UTC cycle in YYYYMMDDHH format")
    p.add_argument("--model", choices=("ecmwf-hres", "ecmwf-aifs-single", "all"),
                   default="ecmwf-hres",
                   help="Which model to process (default: ecmwf-hres)")
    p.add_argument("--steps", nargs=2, type=int, default=[0, 120],
                   metavar=("FIRST", "LAST"), help="First and last forecast hour (default: 0 120)")
    p.add_argument("--variables", nargs="*", choices=ALL_VARIABLES,
                   help="Variables to extract (default: all)")
    args = p.parse_args()

    grib_root = Path(args.grib_dir)
    output_root = Path(args.output_dir)
    cycle_hour = args.cycle[-2:]

    first_step, last_step = args.steps
    steps = list(range(first_step, last_step + 1))
    selected_vars = args.variables if args.variables else ALL_VARIABLES
    selected_vars = [v for v in selected_vars if v in VAR_META]

    print(f"Region: N={BBOX['north']} S={BBOX['south']} W={BBOX['west']} E={BBOX['east']}")
    print(f"Variables: {', '.join(sorted(selected_vars))}")

    lat_start, lat_end, roll_shift, nlon = compute_bbox_indices()
    nlat = lat_end - lat_start + 1
    print(f"Grid subset: {nlat} lat x {nlon} lon")

    set_to_missing = -9999.0
    missing = np.nan

    if args.model == "all":
        model_names = ("ecmwf-hres", "ecmwf-aifs-single")
    else:
        model_names = (args.model,)

    exit_code = 0
    for model_name in model_names:
        rc = process_model(
            model_name=model_name,
            cycle=args.cycle,
            cycle_hour=cycle_hour,
            steps=steps,
            selected_vars=selected_vars,
            grib_root=grib_root,
            output_root=output_root,
            lat_start=lat_start,
            lat_end=lat_end,
            roll_shift=roll_shift,
            nlon=nlon,
            nlat=nlat,
            set_to_missing=set_to_missing,
            missing=missing,
        )
        if rc != 0:
            exit_code = rc

    print("Done.")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
