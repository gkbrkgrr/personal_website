#!/usr/bin/env python3
"""
WeatherMaps Tile Server.

FastAPI server that renders weather data as PNG raster tiles and serves
per-step float32 data for client-side isoline/wind rendering.

Endpoints:
  GET /tiles/{model}/{var}/{step}/{z}/{x}/{y}.png   shade overlay tile
  GET /api/data/{model}/{var}/{step}                 raw float32 step data
  GET /api/inspect/{model}/{var}/{step}?lat=..&lon=..  interpolated value

Usage:
  .venv/bin/uvicorn tile_server:app --reload --port 8000
"""

from __future__ import annotations

import io
import json
import math
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone as dt_timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from PIL import Image

from data_handlers.isoline_renderer import (
    ISOLINE_TICKS, WIND_SIGMA,
    gaussian_smooth, render_tile, render_wind_tile,
)
from skewt_background.transforms import build_normalizer

# ── Configuration ────────────────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data" / "preprocessed"
CMAPS_DIR = PROJECT_ROOT / "data" / "cmaps"

MISSING = -9999.0
TILE_SIZE = 256
MAX_TILE_CACHE = 500

# ── Colormaps ────────────────────────────────────────────────────────────


def _lerp(a, b, t):
    return a + (b - a) * t


def _make_cmap(colors):
    arr = np.array(colors, dtype=np.float64)
    n = len(arr)

    def fn(t):
        t = max(0.0, min(1.0, t))
        idx = t * (n - 1)
        lo = int(idx)
        hi = min(lo + 1, n - 1)
        frac = idx - lo
        return np.round(_lerp(arr[lo], arr[hi], frac)).astype(np.uint8)

    return fn


def _build_lut(cmap, n=256):
    lut = np.zeros((n, 4), dtype=np.uint8)
    for i in range(n):
        lut[i, :3] = cmap(i / (n - 1))
        lut[i, 3] = 255
    return lut


_BUILTIN_CMAPS = {
    "viridis": [
        [68, 1, 84], [69, 7, 92], [70, 13, 100], [70, 19, 108], [69, 25, 116],
        [67, 31, 123], [64, 37, 129], [60, 43, 134], [55, 49, 138],
        [50, 55, 141], [44, 60, 143], [39, 66, 144], [33, 71, 144],
        [28, 76, 143], [23, 81, 141], [18, 86, 138], [15, 91, 135],
        [13, 95, 131], [13, 100, 126], [14, 104, 122], [16, 109, 117],
        [18, 113, 112], [22, 118, 106], [27, 122, 100], [33, 126, 94],
        [39, 131, 87], [47, 135, 80], [55, 139, 72], [63, 143, 64],
        [72, 147, 55], [82, 151, 45], [92, 154, 34], [103, 158, 20],
        [114, 161, 1], [125, 164, 0], [137, 167, 0], [149, 170, 0],
        [161, 173, 0], [174, 175, 0], [186, 177, 0], [198, 180, 0],
        [210, 182, 0], [223, 183, 0], [235, 185, 0], [248, 186, 7],
        [253, 189, 51], [253, 194, 78],
    ],
    "thermal": [
        [0, 0, 128], [0, 20, 160], [0, 40, 200], [0, 70, 230],
        [0, 100, 240], [0, 130, 240], [0, 160, 230], [30, 180, 210],
        [60, 200, 180], [90, 210, 140], [120, 220, 100], [160, 225, 60],
        [200, 230, 30], [230, 220, 20], [245, 200, 10], [250, 170, 0],
        [250, 140, 0], [245, 110, 10], [240, 80, 20], [230, 50, 40],
        [220, 20, 50], [200, 10, 60], [180, 0, 70],
    ],
    "coolwarm": [
        [59, 76, 192], [68, 90, 204], [78, 104, 214], [88, 117, 221],
        [98, 130, 226], [108, 143, 230], [119, 156, 232], [129, 168, 233],
        [140, 179, 233], [151, 189, 231], [162, 199, 228], [173, 208, 224],
        [184, 216, 219], [194, 223, 214], [204, 229, 208], [214, 234, 203],
        [222, 238, 198], [230, 241, 194], [236, 243, 191], [241, 244, 188],
        [245, 244, 186], [248, 244, 185], [250, 243, 185], [252, 241, 185],
        [253, 238, 185], [253, 235, 185], [253, 231, 186], [252, 226, 186],
        [250, 222, 185], [248, 217, 184], [246, 212, 182], [242, 206, 179],
        [239, 201, 176], [235, 195, 172], [230, 190, 167], [226, 184, 161],
        [221, 178, 155], [216, 172, 148], [210, 166, 141], [204, 160, 134],
        [198, 154, 127], [191, 148, 119], [184, 142, 112], [177, 136, 104],
        [170, 131, 97], [162, 125, 90], [154, 119, 83], [146, 114, 76],
        [138, 108, 70], [130, 103, 64],
    ],
    "precip": [
        [255, 255, 255], [230, 240, 250], [200, 225, 245], [170, 210, 240],
        [140, 195, 235], [100, 175, 225], [60, 150, 215], [30, 120, 205],
        [0, 90, 195], [0, 70, 180], [0, 50, 160], [10, 40, 140],
        [20, 30, 120], [50, 30, 130], [80, 40, 140], [110, 50, 150],
        [140, 60, 160], [170, 75, 170], [200, 90, 180], [220, 120, 190],
        [240, 150, 200], [245, 180, 210], [250, 200, 220],
    ],
    "plasma": [
        [13, 8, 135], [18, 6, 140], [23, 5, 145], [27, 3, 150],
        [31, 2, 154], [35, 1, 158], [38, 0, 161], [42, 0, 165],
        [46, 0, 168], [49, 0, 171], [53, 0, 173], [56, 0, 176],
        [60, 0, 178], [63, 0, 180], [66, 0, 181], [70, 0, 183],
        [73, 0, 184], [76, 1, 185], [79, 2, 185], [81, 4, 186],
        [84, 6, 186], [86, 8, 186], [89, 10, 186], [91, 13, 186],
        [93, 16, 185], [95, 18, 185], [97, 21, 184], [98, 24, 184],
        [100, 27, 183], [101, 30, 183], [103, 33, 182], [104, 36, 182],
        [105, 39, 182], [106, 42, 182], [107, 45, 182], [108, 48, 181],
        [109, 51, 182], [110, 54, 182], [111, 57, 183], [111, 60, 184],
        [112, 63, 184], [113, 66, 186], [114, 69, 187], [115, 72, 188],
        [116, 75, 190], [117, 78, 192], [118, 81, 193], [119, 84, 195],
        [120, 87, 197], [121, 91, 199], [122, 94, 201], [124, 97, 203],
        [125, 100, 205], [127, 103, 207], [129, 106, 209], [131, 109, 211],
        [133, 112, 213], [136, 115, 215], [139, 118, 216], [141, 121, 218],
        [144, 124, 219], [147, 128, 220], [150, 131, 221], [154, 134, 222],
        [157, 137, 223], [160, 140, 223], [164, 143, 223], [167, 146, 222],
        [171, 149, 221], [175, 152, 220], [178, 155, 218], [182, 158, 216],
        [186, 161, 214], [189, 164, 211], [193, 167, 208], [196, 170, 205],
        [200, 173, 201], [203, 176, 197], [207, 179, 193], [210, 183, 189],
        [213, 186, 184], [216, 189, 179], [220, 192, 174], [223, 195, 169],
        [226, 199, 163], [229, 202, 158], [231, 205, 152], [234, 208, 146],
        [236, 212, 140], [239, 215, 133], [241, 219, 127], [243, 222, 120],
        [245, 226, 113], [247, 229, 106], [248, 233, 99], [250, 236, 91],
        [251, 240, 83], [252, 243, 74], [252, 247, 64], [253, 251, 52],
        [253, 254, 36], [250, 254, 28], [240, 249, 37], [230, 244, 45],
        [221, 239, 51],
    ],
}

_cmaps: dict[str, callable] = {}
for _n, _c in _BUILTIN_CMAPS.items():
    _cmaps[_n] = _make_cmap(_c)

PRESETS = {
    "t2m":     {"cm": "thermal",  "vmin": -45,    "vmax": 50,
                "ticks": [-45,-40,-35,-30,-25,-20,-15,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50]},
    "d2m":     {"cm": "plasma",   "vmin": -32,    "vmax": 32,
                "ticks": [-32,-28,-24,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30]},
    "rh700":   {"cm": "viridis",  "vmin": 15,     "vmax": 90,     "clip": True,
                "ticks": [15, 30, 45, 60, 75, 90]},
    "prmsl":   {"cm": "coolwarm", "vmin": 870,   "vmax": 1090,
                "ticks": [870,880,890,900,910,920,930,940,950,960,970,980,990,1000,1010,1020,1030,1040,1050,1060,1070,1080]},
    "hgt500":  {"cm": "viridis",  "vmin": 462,    "vmax": 600,
                "ticks": [462,468,474,480,486,492,498,504,510,516,522,528,534,540,546,552,558,564,570,576,582,588,594,600]},
    "hgt850":  {"cm": "viridis",  "vmin": 47,    "vmax": 303,
                "ticks": list(range(47, 303, 3))},
    "hgt700":  {"cm": "viridis",  "vmin": 132,    "vmax": 387,
                "ticks": list(range(132, 390, 3))},
    "hgt300":  {"cm": "viridis",  "vmin": 600,    "vmax": 1110,
                "ticks": list(range(600, 1114, 6))},
    "hgt200":  {"cm": "viridis",  "vmin": 850,   "vmax": 1360,
                "ticks": list(range(850, 1365, 6))},
    "tmp850":  {"cm": "thermal",  "vmin": -36,    "vmax": 34,
                "ticks": [-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34]},
    "tmp700":  {"cm": "thermal",  "vmin": -42,    "vmax": 20,
                "ticks": [-42,-40,-38,-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20]},
    "tmp500":  {"cm": "thermal",  "vmin": -56,    "vmax": 2,
                "ticks": [-56,-54,-52,-50,-48,-46,-44,-42,-40,-38,-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2]},
    "tmp300":  {"cm": "thermal",  "vmin": -63,    "vmax": -27,
                "ticks": [-63,-62,-61,-60,-59,-58,-57,-56,-55,-54,-53,-52,-51,-50,-49,-48,-47,-46,-45,-44,-43,-42,-41,-40,-39,-38,-37,-36,-35,-34,-33,-32,-31,-30,-29,-28,-27]},
    "tmp200":  {"cm": "thermal",  "vmin": -72,    "vmax": -37,
                "ticks": [-72,-71,-70,-69,-68,-67,-66,-65,-64,-63,-62,-61,-60,-59,-58,-57,-56,-55,-54,-53,-52,-51,-50,-49,-48,-47,-46,-45,-44,-43,-42,-41,-40,-39,-38,-37]},
    "tp":      {"cm": "precip",   "vmin": 0,      "vmax": 610,
                "ticks": [0.0, 0.25, 1.27, 2.54, 3.81, 5.08, 7.62, 10.16, 12.7, 19.05, 25.4, 31.75, 38.1, 44.45, 50.8, 63.5, 76.2, 88.9, 101.6, 114.3, 127.0, 139.7, 152.4, 177.8, 203.2, 228.6, 254.0, 304.8, 355.6, 406.4, 508.0, 609.6]},
    "rvort850":{"cm": "viridis",  "vmin": -34,    "vmax": 45,
                "ticks": [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    "rvort700":{"cm": "viridis",  "vmin": -34,    "vmax": 45,
                "ticks": [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    "rvort500":{"cm": "viridis",  "vmin": -34,    "vmax": 45,
                "ticks": [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    "wind10m": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "wind850": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "wind700": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "wind500": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "wind300": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "wind200": {"cm": "viridis",  "vmin": 0,      "vmax": 60,
               "ticks": [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    "thickness": {"cm": "viridis",  "vmin": 480,      "vmax": 596,
                  "ticks": [480,484,488,492,496,500,504,508,512,516,520,524,528,532,536,540,544,548,552,556,560,564,568,572,576,580,584,588,592,596]},
    "cape": {"cm": "viridis", "vmin": 0, "vmax": 7000,
              "ticks": [0,100,200,300,400,500,600,700,800,900,1000,1100,1200,1300,1400,1500,1600,1700,1800,1900,2000,2100,2200,2300,2400,2500,2600,2700,2800,2900,3000,3200,3400,3600,3800,4000,4200,4400,4600,4800,5000,5200,5400,5600,5800,6000,6200,6400,6600,6800,7000]},
}

_luts: dict[str, np.ndarray] = {}
_CUSTOM_CMAPS: dict[str, callable] = {}

# ── RGB variable → .rgb filename mapping ─────────────────────────────────

RGB_VAR_FILE = {
    "t2m": "t2.rgb",
    "d2m": "d2.rgb",
    "rh700": "rh700.rgb",
    "tmp850": "t850.rgb",
    "tmp700": "t700.rgb",
    "tmp500": "t500.rgb",
    "tmp300": "t300.rgb",
    "tmp200": "t200.rgb",
    "rvort850": "vorticity.rgb",
    "rvort700": "vorticity.rgb",
    "rvort500": "vorticity.rgb",
    "wind10m": "ws.rgb",
    "wind850": "ws.rgb",
    "wind700": "ws.rgb",
    "wind500": "ws.rgb",
    "wind300": "ws.rgb",
    "wind200": "ws.rgb",
    "thickness": "thickness.rgb",
    "hgt850": "ncv_bright.rgb",
    "hgt700": "ncv_bright.rgb",
    "hgt500": "hgt500.rgb",
    "hgt300": "ncv_bright.rgb",
    "hgt200": "ncv_bright.rgb",
    "tp": "precip.rgb",
    "prmsl": "cmp_flux.rgb",
    "cape": "cape.rgb",
}


def _parse_rgb(text: str) -> list[list[int]]:
    colors: list[list[int]] = []
    is_float = False

    for line in text.strip().split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("ncolors"):
            continue

        m = re.match(r"rgba?\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", line)
        if m:
            colors.append([int(m.group(1)), int(m.group(2)), int(m.group(3))])
            continue

        parts = [p for p in re.split(r"[,\s]+", line) if p]
        if len(parts) < 3:
            continue
        r, g, b = float(parts[0]), float(parts[1]), float(parts[2])
        if r <= 1 and g <= 1 and b <= 1 and not (r.is_integer() and g.is_integer() and b.is_integer()):
            is_float = True

        colors.append([
            round(r * 255) if is_float else round(r),
            round(g * 255) if is_float else round(g),
            round(b * 255) if is_float else round(b),
        ])
    return colors


def _load_custom_rgb(var_name: str) -> None:
    if var_name in _CUSTOM_CMAPS:
        return

    filename = RGB_VAR_FILE.get(var_name)
    if not filename:
        return

    filepath = CMAPS_DIR / filename
    if not filepath.is_file():
        return

    text = filepath.read_text()
    colors = _parse_rgb(text)
    if not colors:
        return

    colors.reverse()

    preset = PRESETS.get(var_name, {})
    ticks = preset.get("ticks")

    if ticks and len(ticks) == len(colors):
        n = len(ticks)
        tmin = ticks[0]
        tmax = ticks[-1]
        tarr = np.array(ticks)
        def _discrete(t):
            val = t * (tmax - tmin) + tmin
            for i in range(n - 1):
                if tarr[i] <= val < tarr[i + 1]:
                    return np.array(colors[i], dtype=np.uint8)
            return np.array(colors[n - 1], dtype=np.uint8)
        cm_fn = _discrete
    else:
        cm_fn = _make_cmap(colors)

    _CUSTOM_CMAPS[var_name] = cm_fn
    _luts.pop(var_name, None)


def _get_cmap_fn(name):
    return _cmaps.get(name)


def get_lut(var_name: str) -> np.ndarray:
    if var_name in _luts:
        return _luts[var_name]

    _load_custom_rgb(var_name)

    preset = PRESETS.get(var_name)
    cm_name = preset.get("cm") if preset else "viridis"
    cm_fn = _CUSTOM_CMAPS.get(var_name) or _cmaps.get(cm_name) or _cmaps["viridis"]

    lut = _build_lut(cm_fn)
    _luts[var_name] = lut
    return lut


# ── Data helpers ─────────────────────────────────────────────────────────


def _find_cycle_dir(model: str) -> Optional[Path]:
    model_dir = DATA_DIR / model
    if not model_dir.is_dir():
        return None
    for entry in sorted(model_dir.iterdir()):
        if entry.is_dir():
            return entry
    return None


def _load_meta(cycle_dir: Path, var_name: str) -> Optional[dict]:
    meta_path = cycle_dir / f"{var_name}.json"
    if not meta_path.is_file():
        return None
    return json.loads(meta_path.read_text())


def _get_step_numpy(cycle_dir: Path, var_name: str, step: int, meta: dict) -> Optional[np.ndarray]:
    dat_path = cycle_dir / f"{var_name}.dat"
    if not dat_path.is_file():
        return None

    nsteps = meta["nsteps"]
    if step < 0 or step >= nsteps:
        return None

    nlat = meta["nlat"]
    nlon = meta["nlon"]
    has_components = bool(meta.get("components"))

    cells_per_step = (2 if has_components else 1) * nlat * nlon
    offset_bytes = cells_per_step * 4 * step

    with open(dat_path, "rb") as f:
        f.seek(offset_bytes)
        raw = f.read(cells_per_step * 4)

    arr = np.frombuffer(raw, dtype=np.float32, count=cells_per_step).copy()
    if has_components:
        arr = arr.reshape(2, nlat, nlon)
    else:
        arr = arr.reshape(nlat, nlon)
    return arr


def _wind_speed(step_data: np.ndarray) -> np.ndarray:
    if step_data.ndim == 3 and step_data.shape[0] == 2:
        u, v = step_data[0], step_data[1]
        speed = np.sqrt(u * u + v * v)
        missing_mask = (u == MISSING) | (v == MISSING)
        speed[missing_mask] = MISSING
        return speed
    return step_data


# ── Tile math ────────────────────────────────────────────────────────────


def _tile_to_ll(z: int, x: int, y: int):
    n = 2 ** z
    lon_min = x / n * 360.0 - 180.0
    lon_max = (x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return lat_min, lat_max, lon_min, lon_max


def _grid_slice(meta: dict, lat_min: float, lat_max: float, lon_min: float, lon_max: float):

    nlat, nlon = meta["nlat"], meta["nlon"]
    g_la_min, g_la_max = meta["latMin"], meta["latMax"]
    g_lo_min, g_lo_max = meta["lonMin"], meta["lonMax"]

    t_la_min = max(lat_min, g_la_min)
    t_la_max = min(lat_max, g_la_max)
    t_lo_min = max(lon_min, g_lo_min)
    t_lo_max = min(lon_max, g_lo_max)

    if t_la_min >= t_la_max or t_lo_min >= t_lo_max:
        return None

    row_min = (g_la_max - t_la_max) / 0.25
    row_max = (g_la_max - t_la_min) / 0.25
    col_min = (t_lo_min - g_lo_min) / 0.25
    col_max = (t_lo_max - g_lo_min) / 0.25

    i1 = max(0, int(math.floor(row_min)))
    i2 = min(nlat, int(math.ceil(row_max)))
    j1 = max(0, int(math.floor(col_min)))
    j2 = min(nlon, int(math.ceil(col_max)))

    if i1 >= i2 or j1 >= j2:
        return None
    return i1, i2, j1, j2


def _apply_colormap(grid: np.ndarray, lut: np.ndarray, vmin: float, vmax: float,
                    missing: float, clip: bool = False) -> np.ndarray:
    rgba = np.zeros((*grid.shape, 4), dtype=np.uint8)
    valid = grid != missing
    if not valid.any():
        return rgba

    denom = vmax - vmin if vmax != vmin else 1.0
    t = (grid - vmin) / denom
    if clip:
        t = np.where((t >= 0) & (t <= 1), t, -1)
    else:
        t = np.clip(t, 0, 1)

    idx = np.round(t * 255).astype(np.int32)
    valid_idx = (idx >= 0) & (idx < 256) & valid
    rgba[valid_idx] = lut[idx[valid_idx]]
    return rgba


def _rgba_to_png_bytes(rgba: np.ndarray) -> bytes:
    img = Image.fromarray(rgba, "RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Tile cache ───────────────────────────────────────────────────────────

_tile_cache: OrderedDict[str, bytes] = OrderedDict()


def _cache_get(key: str) -> Optional[bytes]:
    if key in _tile_cache:
        _tile_cache.move_to_end(key)
        return _tile_cache[key]
    return None


def _cache_put(key: str, data: bytes) -> None:
    if key in _tile_cache:
        _tile_cache.move_to_end(key)
        return
    while len(_tile_cache) >= MAX_TILE_CACHE:
        _tile_cache.popitem(last=False)
    _tile_cache[key] = data


_smoothed_cache: dict[str, np.ndarray] = {}
_MAX_SMOOTHED = 6


# ── Bilinear interpolation ───────────────────────────────────────────────


def _bilinear(grid: np.ndarray, meta: dict, lat: float, lon: float) -> Optional[float]:
    nlat, nlon = meta["nlat"], meta["nlon"]
    lat_max = meta["latMax"]
    lon_min = meta["lonMin"]

    fi = (lat_max - lat) / 0.25
    fj = (lon - lon_min) / 0.25

    i0 = max(0, int(math.floor(fi)))
    j0 = max(0, int(math.floor(fj)))
    i1 = min(nlat - 1, i0 + 1)
    j1 = min(nlon - 1, j0 + 1)

    di = fi - i0
    dj = fj - j0

    def _v(r, c):
        return grid[r, c] if grid.ndim == 2 else grid[r * nlon + c]

    v00, v01 = _v(i0, j0), _v(i0, j1)
    v10, v11 = _v(i1, j0), _v(i1, j1)

    w00 = (1 - di) * (1 - dj) if v00 != MISSING else 0.0
    w01 = (1 - di) * dj       if v01 != MISSING else 0.0
    w10 = di * (1 - dj)       if v10 != MISSING else 0.0
    w11 = di * dj             if v11 != MISSING else 0.0
    wsum = w00 + w01 + w10 + w11

    if wsum == 0:
        return None

    result = (
        (v00 if v00 != MISSING else 0.0) * w00
        + (v01 if v01 != MISSING else 0.0) * w01
        + (v10 if v10 != MISSING else 0.0) * w10
        + (v11 if v11 != MISSING else 0.0) * w11
    ) / wsum
    return float(result)


# ── FastAPI app ──────────────────────────────────────────────────────────

app = FastAPI(title="WeatherMaps Tile Server")

_skewt_normalizer = None
_skewt_fig = None


@app.on_event("startup")
async def _startup():
    global _skewt_normalizer, _skewt_fig
    _skewt_normalizer, _skewt_fig, _ = build_normalizer(-50, 50, 100, 1050, 30)


@app.get("/tiles/{model}/{var}/{step}/{z}/{x}/{y}.png")
async def get_tile(model: str, var: str, step: int, z: int, x: int, y: int):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    meta = _load_meta(cycle_dir, var)
    if not meta:
        raise HTTPException(404, f"Variable '{var}' not found")

    if step < 0 or step >= meta["nsteps"]:
        raise HTTPException(404, f"Step {step} out of range")

    cache_key = f"{model}|{var}|{step}|{z}|{x}|{y}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return Response(content=cached, media_type="image/png")

    step_data = _get_step_numpy(cycle_dir, var, step, meta)
    if step_data is None:
        raise HTTPException(404, "Data file not found")

    if meta.get("components"):
        step_data = _wind_speed(step_data)

    lat_min, lat_max, lon_min, lon_max = _tile_to_ll(z, x, y)

    indices = _grid_slice(meta, lat_min, lat_max, lon_min, lon_max)
    if indices is None:
        rgba = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
        png = _rgba_to_png_bytes(rgba)
        _cache_put(cache_key, png)
        return Response(content=png, media_type="image/png")

    i1, i2, j1, j2 = indices
    sub = step_data[i1:i2, j1:j2]

    preset = PRESETS.get(var, {})
    lut = get_lut(var)
    rgba_sub = _apply_colormap(
        sub, lut,
        preset.get("vmin", 0), preset.get("vmax", 1),
        MISSING, preset.get("clip", False),
    )

    img = Image.fromarray(rgba_sub, "RGBA").resize((TILE_SIZE, TILE_SIZE), Image.BILINEAR)
    png = _rgba_to_png_bytes(np.array(img))

    _cache_put(cache_key, png)
    return Response(content=png, media_type="image/png")


@app.get("/isoline/{model}/{var}/{step}/{z}/{x}/{y}.png")
async def get_isoline(
    model: str, var: str, step: int, z: int, x: int, y: int,
    width: int = Query(1, ge=1, le=5),
    color: str = Query("0", pattern=r"^[01]$"),
):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    meta = _load_meta(cycle_dir, var)
    if not meta:
        raise HTTPException(404, f"Variable '{var}' not found")

    ticks = ISOLINE_TICKS.get(var)
    if not ticks:
        raise HTTPException(404, f"No isoline ticks defined for '{var}'")

    if step < 0 or step >= meta["nsteps"]:
        raise HTTPException(404, f"Step {step} out of range")

    use_color = color == "1"
    cache_key = f"iso|{model}|{var}|{step}|{z}|{x}|{y}|w={width}|c={color}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return Response(content=cached, media_type="image/png")

    smooth_key = f"sm|{cycle_dir}|{var}|{step}"

    if smooth_key in _smoothed_cache:
        step_data = _smoothed_cache[smooth_key]
    else:
        step_data = _get_step_numpy(cycle_dir, var, step, meta)
        if step_data is None:
            raise HTTPException(404, "Data file not found")
        is_wind = bool(meta.get("components"))
        if is_wind:
            step_data = _wind_speed(step_data)
            sigma = WIND_SIGMA.get(var, 2.0)
            step_data = gaussian_smooth(step_data, sigma)
        while len(_smoothed_cache) >= _MAX_SMOOTHED:
            _smoothed_cache.pop(next(iter(_smoothed_cache)))
        _smoothed_cache[smooth_key] = step_data

    level_colors = None
    if use_color:
        lut = get_lut(var)
        preset = PRESETS.get(var, {})
        vmin, vmax = preset.get("vmin", 0), preset.get("vmax", 1)
        denom = vmax - vmin if vmax != vmin else 1.0
        level_colors = []
        for lv in ticks:
            t = max(0.0, min(1.0, (lv - vmin) / denom))
            idx = int(t * 255)
            c = lut[idx]
            level_colors.append((int(c[0]), int(c[1]), int(c[2]), 160))

    png = render_tile(step_data, meta, ticks, z, x, y,
                       width=width, level_colors=level_colors)
    _cache_put(cache_key, png)
    return Response(content=png, media_type="image/png")


@app.get("/windbarbs/{model}/{var}/{step}/{z}/{x}/{y}.png")
async def get_windbarbs(
    model: str, var: str, step: int, z: int, x: int, y: int,
    color: str = Query("0", pattern=r"^[01]$"),
    density: int = Query(1, ge=1, le=3),
):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    meta = _load_meta(cycle_dir, var)
    if not meta:
        raise HTTPException(404, f"Variable '{var}' not found")

    if not meta.get("components"):
        raise HTTPException(400, f"'{var}' is not a wind variable")

    if step < 0 or step >= meta["nsteps"]:
        raise HTTPException(404, f"Step {step} out of range")

    use_color = color == "1"
    cache_key = f"wind|{model}|{var}|{step}|{z}|{x}|{y}|c={color}|d={density}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return Response(content=cached, media_type="image/png")

    step_data = _get_step_numpy(cycle_dir, var, step, meta)
    if step_data is None:
        raise HTTPException(404, "Data file not found")

    density_mult = 4 - density

    base = (22 if z <= 3 else 16 if z <= 4 else 10 if z <= 5 else
             6 if z <= 6 else 3 if z <= 7 else 1)
    step = base * density_mult

    speed_grid = None
    lut = None
    vmin = vmax = 0

    if use_color:
        sigma = WIND_SIGMA.get(var, 2.0)
        raw_speed = _wind_speed(step_data)
        speed_grid = gaussian_smooth(raw_speed, sigma)
        lut = get_lut(var)
        preset = PRESETS.get(var, {})
        vmin = preset.get("vmin", 0)
        vmax = preset.get("vmax", 60)

    png = render_wind_tile(step_data, meta, z, x, y, step,
                            color=(0, 0, 0, 200),
                            speed_grid=speed_grid, lut=lut,
                            vmin=vmin, vmax=vmax)
    _cache_put(cache_key, png)
    return Response(content=png, media_type="image/png")


@app.get("/api/data/{model}/{var}/{step}")
async def get_data(model: str, var: str, step: int):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    meta = _load_meta(cycle_dir, var)
    if not meta:
        raise HTTPException(404, f"Variable '{var}' not found")

    if step < 0 or step >= meta["nsteps"]:
        raise HTTPException(404, f"Step {step} out of range")

    step_data = _get_step_numpy(cycle_dir, var, step, meta)
    if step_data is None:
        raise HTTPException(404, "Data file not found")

    return Response(content=step_data.tobytes(), media_type="application/octet-stream")


@app.get("/api/inspect/{model}/{var}/{step}")
async def get_inspect(
    model: str, var: str, step: int,
    lat: float = Query(...), lon: float = Query(...),
):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    meta = _load_meta(cycle_dir, var)
    if not meta:
        raise HTTPException(404, f"Variable '{var}' not found")

    if step < 0 or step >= meta["nsteps"]:
        raise HTTPException(404, f"Step {step} out of range")

    step_data = _get_step_numpy(cycle_dir, var, step, meta)
    if step_data is None:
        raise HTTPException(404, "Data file not found")

    if meta.get("components"):
        u, v = step_data[0], step_data[1]
        u_val, v_val = _bilinear(u, meta, lat, lon), _bilinear(v, meta, lat, lon)
        if u_val is None or v_val is None:
            return JSONResponse({"value": None, "speed_kt": None, "direction": None})
        speed = math.hypot(u_val, v_val)
        direction = math.degrees(math.atan2(-u_val, -v_val)) % 360
        return JSONResponse({
            "u": u_val, "v": v_val,
            "speed_ms": speed, "speed_kt": speed * 1.94384,
            "direction": direction,
        })

    val = _bilinear(step_data, meta, lat, lon)
    return JSONResponse({"value": val})


PROFILE_LEVELS = [1000, 925, 850, 700, 500, 300, 250, 200]
PROFILE_T_VARS = {lev: f"tmp{lev}" for lev in PROFILE_LEVELS}
PROFILE_TD_VARS = {lev: f"dpt{lev}" for lev in PROFILE_LEVELS}
PROFILE_RH_VARS = {lev: f"rh{lev}" for lev in PROFILE_LEVELS}
PROFILE_HGT_VARS = {lev: f"hgt{lev}" for lev in PROFILE_LEVELS}
PROFILE_WIND_VARS = {lev: f"wind{lev}" for lev in PROFILE_LEVELS}
PROFILE_SURFACE_VARS = ["t2m", "d2m", "prmsl", "wind10m"]


def _point_value(cycle_dir: Path, var_name: str, step: int, meta: dict,
                 lat: float, lon: float) -> Optional[float]:
    step_data = _get_step_numpy(cycle_dir, var_name, step, meta)
    if step_data is None:
        return None
    if meta.get("components"):
        u, v = step_data[0], step_data[1]
        u_val = _bilinear(u, meta, lat, lon)
        v_val = _bilinear(v, meta, lat, lon)
        return (u_val, v_val)
    return _bilinear(step_data, meta, lat, lon)


@app.get("/api/profile/{model}/{step}")
async def get_profile(
    model: str, step: int,
    lat: float = Query(...), lon: float = Query(...),
):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    def _resolve_var(var_name: str) -> Optional[dict]:
        if var_name is None:
            return None
        m = _load_meta(cycle_dir, var_name)
        if m is None:
            return None
        if step < 0 or step >= m["nsteps"]:
            return None
        return m

    levels = []

    for lev in PROFILE_LEVELS:
        t_var = PROFILE_T_VARS.get(lev)
        td_var = PROFILE_TD_VARS.get(lev)
        rh_var = PROFILE_RH_VARS.get(lev)
        hgt_var = PROFILE_HGT_VARS.get(lev)
        wind_var = PROFILE_WIND_VARS.get(lev)

        t_meta = _resolve_var(t_var)
        hgt_meta = _resolve_var(hgt_var)
        wind_meta = _resolve_var(wind_var)

        t_val = _point_value(cycle_dir, t_var, step, t_meta, lat, lon) if t_meta else None

        td_val = None
        rh_val = None
        if td_var:
            td_meta = _resolve_var(td_var)
            if td_meta:
                td_val = _point_value(cycle_dir, td_var, step, td_meta, lat, lon)

        if rh_var:
            rh_meta = _resolve_var(rh_var)
            if rh_meta:
                rh_val = _point_value(cycle_dir, rh_var, step, rh_meta, lat, lon)

        hgt_val = _point_value(cycle_dir, hgt_var, step, hgt_meta, lat, lon) if hgt_meta else None

        wind = None
        if wind_meta:
            wind = _point_value(cycle_dir, wind_var, step, wind_meta, lat, lon)

        entry = {"p": lev, "t": t_val, "td": td_val, "rh": rh_val, "h": hgt_val}
        if wind and wind[0] is not None and wind[1] is not None:
            u, v = wind
            spd = math.hypot(u, v)
            direction = math.degrees(math.atan2(-u, -v)) % 360
            entry["u"] = u
            entry["v"] = v
            entry["spd"] = spd
            entry["dir"] = direction
        else:
            entry["u"] = None
            entry["v"] = None
            entry["spd"] = None
            entry["dir"] = None
        levels.append(entry)

    surface: dict = {}
    for svar in PROFILE_SURFACE_VARS:
        smeta = _resolve_var(svar)
        if smeta is None:
            surface[svar] = None
            continue
        sv = _point_value(cycle_dir, svar, step, smeta, lat, lon)
        if svar == "wind10m" and sv and sv[0] is not None and sv[1] is not None:
            u, v = sv
            spd = math.hypot(u, v)
            direction = math.degrees(math.atan2(-u, -v)) % 360
            surface["wind10m_spd"] = spd
            surface["wind10m_dir"] = direction
        else:
            surface[svar] = sv

    return JSONResponse({
        "lat": lat, "lon": lon,
        "model": model, "step": step,
        "levels": levels,
        "surface": surface,
    })


@app.get("/api/skewt_profile/{model}/{step}")
async def get_skewt_profile(
    model: str, step: int,
    lat: float = Query(...), lon: float = Query(...),
):
    if _skewt_normalizer is None:
        raise HTTPException(500, "Skew-T normalizer not initialized")

    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    def _resolve_var(var_name: str) -> Optional[dict]:
        if var_name is None:
            return None
        m = _load_meta(cycle_dir, var_name)
        if m is None:
            return None
        if step < 0 or step >= m["nsteps"]:
            return None
        return m

    levels = []

    for lev in PROFILE_LEVELS:
        t_var = PROFILE_T_VARS.get(lev)
        td_var = PROFILE_TD_VARS.get(lev)
        wind_var = PROFILE_WIND_VARS.get(lev)

        t_meta = _resolve_var(t_var)
        wind_meta = _resolve_var(wind_var)

        t_val = _point_value(cycle_dir, t_var, step, t_meta, lat, lon) if t_meta else None

        td_val = None
        if td_var:
            td_meta = _resolve_var(td_var)
            if td_meta:
                td_val = _point_value(cycle_dir, td_var, step, td_meta, lat, lon)

        wind = None
        if wind_meta:
            wind = _point_value(cycle_dir, wind_var, step, wind_meta, lat, lon)

        entry = {"p": lev, "t": t_val, "td": td_val}

        if wind and wind[0] is not None and wind[1] is not None:
            u, v = wind
            spd = math.hypot(u, v)
            direction = math.degrees(math.atan2(-u, -v)) % 360
            entry["u"] = u
            entry["v"] = v
            entry["spd"] = spd
            entry["dir"] = direction
        else:
            entry["spd"] = None
            entry["dir"] = None

        ny, nx_t, nx_td = None, None, None
        if t_val is not None and t_val > -9990:
            pt = _skewt_normalizer(np.array([[t_val, lev]]))[0]
            ny = round(float(pt[1]), 5)
            nx_t = round(float(pt[0]), 5)
        if td_val is not None and td_val > -9990:
            pt_td = _skewt_normalizer(np.array([[td_val, lev]]))[0]
            nx_td = round(float(pt_td[0]), 5)

        entry["ny"] = ny
        entry["nx_t"] = nx_t
        entry["nx_td"] = nx_td
        levels.append(entry)

    surface: dict = {}
    t2m = None
    d2m = None
    prmsl = None
    spd_sfc = None
    dir_sfc = None
    ny_sfc = None
    nx_t2m = None
    nx_d2m = None

    for svar in PROFILE_SURFACE_VARS:
        smeta = _resolve_var(svar)
        if smeta is None:
            surface[svar] = None
            continue
        sv = _point_value(cycle_dir, svar, step, smeta, lat, lon)
        if svar == "t2m" and sv is not None:
            t2m = sv
        if svar == "d2m" and sv is not None:
            d2m = sv
        if svar == "prmsl" and sv is not None:
            prmsl = sv
        if svar == "wind10m" and sv and sv[0] is not None and sv[1] is not None:
            u, v = sv
            spd_sfc = math.hypot(u, v)
            dir_sfc = math.degrees(math.atan2(-u, -v)) % 360
        surface[svar] = sv

    pmax = 1050
    if t2m is not None and t2m > -9990:
        pt_sfc = _skewt_normalizer(np.array([[t2m, pmax]]))[0]
        ny_sfc = round(float(pt_sfc[1]), 5)
        nx_t2m = round(float(pt_sfc[0]), 5)
    if d2m is not None and d2m > -9990:
        pt_sfc_d = _skewt_normalizer(np.array([[d2m, pmax]]))[0]
        nx_d2m = round(float(pt_sfc_d[0]), 5)

    actual_step = step
    cycle_str = ""
    for svar in PROFILE_SURFACE_VARS:
        m = _load_meta(cycle_dir, svar)
        if m:
            steps_list = m.get("steps", [step])
            if step < len(steps_list):
                actual_step = steps_list[step]
            cycle_str = m.get("cycle", "")
            break

    response = {
        "lat": lat, "lon": lon,
        "model": model, "step": actual_step,
        "cycle": cycle_str,
        "levels": levels,
        "surface": {
            "t2m": t2m, "d2m": d2m, "prmsl": prmsl,
            "spd": spd_sfc, "dir": dir_sfc,
            "ny": ny_sfc,
            "nx_t2m": nx_t2m, "nx_d2m": nx_d2m,
        },
    }

    return JSONResponse(response)


@app.get("/api/skewt_image/{model}/{step}")
async def get_skewt_image(
    model: str, step: int,
    lat: float = Query(...), lon: float = Query(...),
):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from metpy.plots import Hodograph, SkewT
    from metpy.units import units

    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    def _resolve_var(var_name: str) -> Optional[dict]:
        if var_name is None:
            return None
        m = _load_meta(cycle_dir, var_name)
        if m is None:
            return None
        if step < 0 or step >= m["nsteps"]:
            return None
        return m

    t_vals = []
    td_vals = []
    p_vals = []
    hgt_vals = []
    u_vals = []
    v_vals = []
    spd_vals = []

    for lev in PROFILE_LEVELS:
        t_meta = _resolve_var(PROFILE_T_VARS.get(lev))
        td_meta = _resolve_var(PROFILE_TD_VARS.get(lev))
        wind_meta = _resolve_var(PROFILE_WIND_VARS.get(lev))
        hgt_meta = _resolve_var(PROFILE_HGT_VARS.get(lev))

        t_val = _point_value(cycle_dir, PROFILE_T_VARS.get(lev), step, t_meta, lat, lon) if t_meta else None
        td_val = None
        if td_meta:
            td_val = _point_value(cycle_dir, PROFILE_TD_VARS.get(lev), step, td_meta, lat, lon)

        hgt_val = None
        if hgt_meta:
            hgt_val = _point_value(cycle_dir, PROFILE_HGT_VARS.get(lev), step, hgt_meta, lat, lon)

        u, v = None, None
        if wind_meta:
            w = _point_value(cycle_dir, PROFILE_WIND_VARS.get(lev), step, wind_meta, lat, lon)
            if w and w[0] is not None and w[1] is not None:
                u, v = w

        if t_val is not None and t_val > -9990:
            t_vals.append(t_val)
            td_vals.append(td_val if td_val is not None and td_val > -9990 else None)
            p_vals.append(float(lev))
            hgt_vals.append(hgt_val if hgt_val is not None and hgt_val > -9990 else None)
            u_vals.append(u)
            v_vals.append(v)
            spd_vals.append(math.hypot(u, v) if u is not None else None)

    t2m = None
    d2m = None
    prmsl = None
    spd_sfc = None
    dir_sfc = None
    for svar in PROFILE_SURFACE_VARS:
        smeta = _resolve_var(svar)
        if smeta is None:
            continue
        sv = _point_value(cycle_dir, svar, step, smeta, lat, lon)
        if svar == "t2m" and sv is not None:
            t2m = sv
        if svar == "d2m" and sv is not None:
            d2m = sv
        if svar == "prmsl" and sv is not None:
            prmsl = sv
        if svar == "wind10m" and sv and sv[0] is not None:
            spd_sfc = math.hypot(sv[0], sv[1])
            dir_sfc = math.degrees(math.atan2(-sv[0], -sv[1])) % 360

    from datetime import datetime, timedelta, timezone
    import metpy.calc as mpcalc

    p_u = np.array(p_vals) * units.hPa
    T_u = np.array(t_vals) * units.degC

    td_clean = [td for td in td_vals if td is not None]
    Td_u = np.array(td_clean) * units.degC

    hgt_clean = [h for h in hgt_vals if h is not None]
    z_u = np.array(hgt_clean) * units.m if hgt_clean else None

    u_kt = [u * 1.94384 for u in u_vals if u is not None]
    v_kt = [v * 1.94384 for v in v_vals if v is not None]
    u_u = np.array(u_kt) * units.knots
    v_u = np.array(v_kt) * units.knots

    fig = plt.figure(figsize=(19, 12), dpi=100)
    fig.set_facecolor("#ffffff")
    skew = SkewT(fig, rotation=45, rect=(0.04, 0.05, 0.52, 0.88))
    skew.ax.set_xlim(-50, 50)
    skew.ax.set_ylim(1050, 100)
    skew.ax.set_facecolor("#ffffff")

    x1 = np.linspace(-70, 30, 6)
    x2 = np.linspace(-60, 40, 6)
    y = [1100, 50]
    for i in range(6):
        skew.shade_area(y=y, x1=x1[i], x2=x2[i], color="gray", alpha=0.02, zorder=1)

    skew.ax.axvline(0, color="gray", linewidth=0.5, linestyle="--")

    skew.plot_dry_adiabats(linewidth=0.8, color="#d4a574", alpha=0.4)
    skew.plot_moist_adiabats(linewidth=0.8, color="#78a478", linestyle="--", alpha=0.4)
    skew.plot_mixing_lines(linewidth=0.8, color="#7878a4", linestyle=":", alpha=0.4)

    skew.ax.grid(True, which="major", axis="y", color="gray", linewidth=0.5, alpha=0.5)
    skew.ax.grid(True, which="minor", axis="y", color="gray", linewidth=0.3, alpha=0.3)

    valid_t = [v for v in t_vals if v is not None]
    valid_p = [p for i, p in enumerate(p_vals) if t_vals[i] is not None]
    if valid_t and valid_p:
        skew.plot(valid_p, valid_t, color="#e53e3e", linewidth=3)

    td_x = [td for td in td_vals if td is not None]
    td_p_plot = [p_vals[i] for i, td in enumerate(td_vals) if td is not None]
    if td_x:
        skew.plot(td_p_plot, td_x, color="#3182ce", linewidth=3)

    if t2m is not None:
        skew.ax.plot(t2m, 1050, marker="s", color="#e53e3e", markersize=10, markeredgewidth=2, markerfacecolor="none")
    if d2m is not None:
        skew.ax.plot(d2m, 1050, marker="D", color="#3182ce", markersize=10, markeredgewidth=2, markerfacecolor="none")

    barb_uu = []
    barb_vv = []
    barb_pp = []
    for i, (u, v) in enumerate(zip(u_vals, v_vals)):
        if u is not None and v is not None and spd_vals[i] is not None and spd_vals[i] >= 0.5:
            barb_uu.append(u * 1.94384)
            barb_vv.append(v * 1.94384)
            barb_pp.append(p_vals[i])

    if barb_uu:
        from matplotlib.transforms import blended_transform_factory
        barb_x = np.full(len(barb_uu), 0.975)
        barb_transform = blended_transform_factory(skew.ax.transAxes, skew.ax.transData)
        skew.ax.barbs(barb_x, barb_pp, barb_uu, barb_vv, length=9, pivot="middle",
                       transform=barb_transform,
                       color="#2b6cb0", linewidth=1.3,
                       barb_increments={"half": 5, "full": 10, "flag": 50})

    lcl_p, lcl_t = mpcalc.lcl(p_u[0], T_u[0], Td_u[0])
    prof = mpcalc.parcel_profile(p_u, T_u[0], Td_u[0]).to("degC")
    skew.plot(lcl_p, lcl_t, "ko", markerfacecolor="black")
    skew.plot(p_u, prof, "k", linewidth=2)

    skew.shade_cin(p_u, T_u, prof, Td_u, alpha=0.2)
    skew.shade_cape(p_u, T_u, prof, alpha=0.2)

    skew_top = skew.ax.get_position().y1
    skew_right = skew.ax.get_position().x1
    hodo_w, hodo_h = 0.30, 0.28
    hodo_ax = plt.axes((skew_right, skew_top - hodo_h, hodo_w, hodo_h))
    h = Hodograph(hodo_ax, component_range=80)
    h.add_grid(increment=20, ls="-", lw=1.5, alpha=0.5)
    h.add_grid(increment=10, ls="--", lw=1, alpha=0.2)
    h.ax.set_box_aspect(1)
    h.ax.set_yticklabels([])
    h.ax.set_xticklabels([])
    h.ax.set_xticks([])
    h.ax.set_yticks([])
    h.ax.set_xlabel(" ")
    h.ax.set_ylabel(" ")
    for i in range(10, 120, 10):
        h.ax.annotate(str(i), (i, 0), xytext=(0, 2), textcoords="offset pixels",
                      clip_on=True, fontsize=9, weight="bold", alpha=0.3, zorder=0)
        h.ax.annotate(str(i), (0, i), xytext=(0, 2), textcoords="offset pixels",
                      clip_on=True, fontsize=9, weight="bold", alpha=0.3, zorder=0)

    if z_u is not None and len(z_u) == len(u_u):
        h.plot_colormapped(u_u, v_u, c=z_u, linewidth=6)

    try:
        RM, LM, MW = mpcalc.bunkers_storm_motion(p_u, u_u, v_u, z_u)
        h.ax.text(RM[0].m + 0.5, RM[1].m - 0.5, "RM", weight="bold", ha="left",
                  fontsize=12, alpha=0.6)
        h.ax.text(LM[0].m + 0.5, LM[1].m - 0.5, "LM", weight="bold", ha="left",
                  fontsize=12, alpha=0.6)
        h.ax.arrow(0, 0, RM[0].m - 0.3, RM[1].m - 0.3, linewidth=2, color="black",
                   alpha=0.2, length_includes_head=True, head_width=2)
    except Exception:
        pass

    model_label = model.upper()
    if model == "ecmwf-hres":
        model_label = "ECMWF HRES"

    actual_step = step
    cycle_str = cycle_dir.name
    for svar in PROFILE_SURFACE_VARS:
        m = _load_meta(cycle_dir, svar)
        if m:
            cycle_str = m.get("cycle", cycle_dir.name)
            steps_list = m.get("steps", [step])
            if step < len(steps_list):
                actual_step = steps_list[step]
            break

    try:
        init_dt = datetime.strptime(cycle_str + "+0000", "%Y%m%d%H%z")
        init_str = init_dt.strftime("%Y%m%d %HZ")
        valid_dt = init_dt + timedelta(hours=actual_step)
        valid_str = valid_dt.strftime("%Y%m%d %HZ")
    except (ValueError, OverflowError):
        init_str = cycle_str[:8] + " " + cycle_str[8:10] + "Z"
        valid_str = "+" + str(actual_step) + "h"

    skew.ax.set_title(f"{model_label} Init: {init_str}", loc="left", fontsize=20, fontweight="normal")
    h.ax.set_title(f"{lat:.2f}\u00b0N  {lon:.2f}\u00b0E", loc="center", fontsize=20, fontweight="normal")
    skew.ax.set_title("Valid: " + valid_str, loc="right", fontsize=20, fontweight="normal")

    skew.ax.set_xlabel("")
    skew.ax.set_ylabel("")
    skew.ax.tick_params(axis="both", labelsize=13)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return Response(content=buf.read(), media_type="image/png")


@app.get("/api/meteogram/{model}")
async def get_meteogram(
    model: str,
    lat: float = Query(...), lon: float = Query(...),
):
    cycle_dir = _find_cycle_dir(model)
    if not cycle_dir:
        raise HTTPException(404, f"Model '{model}' not found")

    surface_vars = ["t2m", "d2m", "prmsl", "tp", "wind10m", "rh2m"]

    meta_map: dict[str, dict] = {}
    for svar in surface_vars:
        m = _load_meta(cycle_dir, svar)
        if m is not None:
            meta_map[svar] = m

    if not meta_map:
        raise HTTPException(404, "No surface variable data found")

    first_meta = next(iter(meta_map.values()))
    nsteps = first_meta["nsteps"]
    cycle = first_meta.get("cycle", "")

    result: dict = {
        "lat": lat, "lon": lon,
        "model": model,
        "cycle": cycle,
        "steps": first_meta["steps"],
    }

    for svar in surface_vars:
        if svar not in meta_map:
            result[svar] = None
            continue
        var_meta = meta_map[svar]
        step_data = _get_step_numpy(cycle_dir, svar, 0, var_meta)
        if step_data is None:
            result[svar] = None
            continue

        is_wind = bool(var_meta.get("components"))
        nlat = var_meta["nlat"]
        nlon = var_meta["nlon"]
        lat_max = var_meta["latMax"]
        lon_min = var_meta["lonMin"]

        fi = (lat_max - lat) / 0.25
        fj = (lon - lon_min) / 0.25
        i0 = max(0, min(nlat - 1, int(math.floor(fi))))
        j0 = max(0, min(nlon - 1, int(math.floor(fj))))
        i1 = min(nlat - 1, i0 + 1)
        j1 = min(nlon - 1, j0 + 1)
        di = fi - i0
        dj = fj - j0
        w00 = (1 - di) * (1 - dj)
        w01 = (1 - di) * dj
        w10 = di * (1 - dj)
        w11 = di * dj

        if is_wind:
            spd_series = []
            dir_series = []
            for st in range(nsteps):
                sd = _get_step_numpy(cycle_dir, svar, st, var_meta)
                if sd is None:
                    spd_series.append(None)
                    dir_series.append(None)
                    continue
                u_arr, v_arr = sd[0], sd[1]
                u_flat = u_arr
                v_flat = v_arr
                if u_flat.ndim == 2:
                    u00, u01, u10, u11 = u_flat[i0, j0], u_flat[i0, j1], u_flat[i1, j0], u_flat[i1, j1]
                    v00, v01, v10, v11 = v_flat[i0, j0], v_flat[i0, j1], v_flat[i1, j0], v_flat[i1, j1]
                else:
                    idx_00 = i0 * nlon + j0
                    idx_01 = i0 * nlon + j1
                    idx_10 = i1 * nlon + j0
                    idx_11 = i1 * nlon + j1
                    u00, u01, u10, u11 = u_flat[idx_00], u_flat[idx_01], u_flat[idx_10], u_flat[idx_11]
                    v00, v01, v10, v11 = v_flat[idx_00], v_flat[idx_01], v_flat[idx_10], v_flat[idx_11]
                u_val_ok = all(x != MISSING for x in [u00, u01, u10, u11])
                v_val_ok = all(x != MISSING for x in [v00, v01, v10, v11])
                if u_val_ok and v_val_ok:
                    u_val = u00 * w00 + u01 * w01 + u10 * w10 + u11 * w11
                    v_val = v00 * w00 + v01 * w01 + v10 * w10 + v11 * w11
                    spd = math.hypot(u_val, v_val)
                    direction = math.degrees(math.atan2(-u_val, -v_val)) % 360
                    spd_series.append(float(spd))
                    dir_series.append(float(direction))
                else:
                    spd_series.append(None)
                    dir_series.append(None)
            result[f"{svar}_speed"] = spd_series
            result[f"{svar}_dir"] = dir_series
        else:
            values = []
            for st in range(nsteps):
                sd = _get_step_numpy(cycle_dir, svar, st, var_meta)
                if sd is None:
                    values.append(None)
                    continue
                arr = sd
                if arr.ndim == 2:
                    v00, v01, v10, v11 = arr[i0, j0], arr[i0, j1], arr[i1, j0], arr[i1, j1]
                else:
                    idx_00 = i0 * nlon + j0
                    idx_01 = i0 * nlon + j1
                    idx_10 = i1 * nlon + j0
                    idx_11 = i1 * nlon + j1
                    v00, v01, v10, v11 = arr[idx_00], arr[idx_01], arr[idx_10], arr[idx_11]
                all_ok = all(x != MISSING for x in [v00, v01, v10, v11])
                if all_ok:
                    val = v00 * w00 + v01 * w01 + v10 * w10 + v11 * w11
                    values.append(float(val))
                else:
                    values.append(None)
            result[svar] = values

    return JSONResponse(result)


# ── Timezone helpers ─────────────────────────────────────────────────────

_tzf: "TimezoneFinder | None" = None


def _get_tzf():
    global _tzf
    if _tzf is None:
        from timezonefinder import TimezoneFinder
        _tzf = TimezoneFinder()
    return _tzf


def _resolve_timezone(lat: float, lon: float) -> str:
    tz_name = _get_tzf().timezone_at(lat=lat, lng=lon)
    return tz_name or "UTC"


def _local_time_info(tz_name: str, dt_utc: datetime) -> tuple[datetime, str]:
    tz = ZoneInfo(tz_name)
    local_dt = dt_utc.replace(tzinfo=dt_timezone.utc).astimezone(tz)
    offset = local_dt.utcoffset()
    if offset is None:
        offset_str = "+00:00"
    else:
        total_seconds = int(offset.total_seconds())
        sign = "+" if total_seconds >= 0 else "-"
        total_seconds = abs(total_seconds)
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        offset_str = f"{sign}{hours:02d}:{minutes:02d}"
    return local_dt, offset_str


# ── Forecast endpoint ────────────────────────────────────────────────────

_CARDINAL_DIRS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def _cardinal_direction(degrees: float) -> str:
    idx = round(degrees / 45) % 8
    return _CARDINAL_DIRS[idx]


def _heat_index(t_c: float, rh: float) -> float:
    t_f = t_c * 9 / 5 + 32
    hi = 0.5 * (t_f + 61.0 + (t_f - 68.0) * 1.2 + rh * 0.094)
    hi = (hi + t_f) / 2
    if hi < 80:
        return t_c
    hi = (-42.379 + 2.04901523 * t_f + 10.14333127 * rh
          - 0.22475541 * t_f * rh - 0.00683783 * t_f * t_f
          - 0.05481717 * rh * rh + 0.00122874 * t_f * t_f * rh
          + 0.00085282 * t_f * rh * rh - 0.00000199 * t_f * t_f * rh * rh)
    if rh < 13 and 80 <= t_f <= 112:
        adj = ((13 - rh) / 4) * math.sqrt((17 - abs(t_f - 95)) / 17)
        hi -= adj
    if rh > 85 and 80 <= t_f <= 87:
        adj = ((rh - 85) / 10) * ((87 - t_f) / 5)
        hi += adj
    if hi < 80:
        return t_c
    return (hi - 32) * 5 / 9


def _wind_chill(t_c: float, v_ms: float) -> float:
    v_kmh = v_ms * 3.6
    return 13.12 + 0.6215 * t_c - 11.37 * pow(v_kmh, 0.16) + 0.3965 * t_c * pow(v_kmh, 0.16)


def _apparent_temperature(temp_c: float, rh: float, wind_ms: Optional[float]) -> float:
    if temp_c >= 26.67 and rh >= 40:
        return round(_heat_index(temp_c, rh), 1)
    if wind_ms is not None and temp_c <= 10 and wind_ms >= 1.34:
        return round(_wind_chill(temp_c, wind_ms), 1)
    return round(temp_c, 1)


def _weather_icon(temp_c: float, precip: float, tcc: Optional[float],
                  rh: float, wind_ms: Optional[float], cape: Optional[float]) -> str:
    if precip is None:
        return "clear"
    if precip >= 1 and cape is not None and cape > 850 and temp_c is not None and temp_c > 5:
        return "thunderstorm"
    if precip >= 0.01 and temp_c is not None and temp_c < 0:
        return "snow"
    if precip >= 15:
        return "downpour"
    if precip >= 7:
        return "heavy_rain"
    if precip >= 2:
        return "rain"
    if precip >= 0.2:
        return "light_rain"
    if precip >= 0.01:
        return "drizzle"
    if rh is not None and rh > 95 and wind_ms is not None and wind_ms < 2:
        return "fog"
    if tcc is not None and tcc >= 75:
        return "cloudy"
    if tcc is not None and tcc >= 40:
        return "partly_cloudy"
    if tcc is not None and tcc >= 15:
        return "mostly_clear"
    return "clear"


def _interpolate_model_forecast(model_key: str, lat: float, lon: float) -> Optional[dict]:
    cycle_dir = _find_cycle_dir(model_key)
    if not cycle_dir:
        return None

    surface_vars = ["t2m", "rh2m", "tcc", "tp", "cape", "wind10m"]
    meta_map: dict[str, dict] = {}
    for svar in surface_vars:
        m = _load_meta(cycle_dir, svar)
        if m is not None:
            meta_map[svar] = m

    if not meta_map:
        return None

    first_meta = next(iter(meta_map.values()))
    nsteps = first_meta["nsteps"]
    cycle = first_meta.get("cycle", "")
    steps = first_meta.get("steps", list(range(nsteps)))
    nlat = first_meta["nlat"]
    nlon = first_meta["nlon"]
    lat_max = first_meta["latMax"]
    lon_min = first_meta["lonMin"]

    fi = (lat_max - lat) / 0.25
    fj = (lon - lon_min) / 0.25
    i0 = max(0, int(math.floor(fi)))
    j0 = max(0, int(math.floor(fj)))
    i1 = min(nlat - 1, i0 + 1)
    j1 = min(nlon - 1, j0 + 1)
    di = fi - i0
    dj = fj - j0
    w00 = (1 - di) * (1 - dj)
    w01 = (1 - di) * dj
    w10 = di * (1 - dj)
    w11 = di * dj

    result: dict = {
        "model": model_key,
        "cycle": cycle,
        "steps": steps,
        "t2m": [None] * nsteps,
        "rh2m": [None] * nsteps,
        "tcc": [None] * nsteps,
        "tp": [None] * nsteps,
        "cape": [None] * nsteps,
        "u_wind": [None] * nsteps,
        "v_wind": [None] * nsteps,
    }

    for svar in surface_vars:
        if svar not in meta_map:
            continue
        var_meta = meta_map[svar]
        is_wind = bool(var_meta.get("components"))

        if is_wind:
            for st in range(nsteps):
                sd = _get_step_numpy(cycle_dir, svar, st, var_meta)
                if sd is None:
                    continue
                u_arr, v_arr = sd[0], sd[1]
                if u_arr.ndim == 2:
                    u00, u01, u10, u11 = u_arr[i0, j0], u_arr[i0, j1], u_arr[i1, j0], u_arr[i1, j1]
                    v00, v01, v10, v11 = v_arr[i0, j0], v_arr[i0, j1], v_arr[i1, j0], v_arr[i1, j1]
                else:
                    idx_00 = i0 * nlon + j0
                    idx_01 = i0 * nlon + j1
                    idx_10 = i1 * nlon + j0
                    idx_11 = i1 * nlon + j1
                    u00, u01, u10, u11 = u_arr[idx_00], u_arr[idx_01], u_arr[idx_10], u_arr[idx_11]
                    v00, v01, v10, v11 = v_arr[idx_00], v_arr[idx_01], v_arr[idx_10], v_arr[idx_11]
                u_all_ok = all(x != MISSING for x in [u00, u01, u10, u11])
                v_all_ok = all(x != MISSING for x in [v00, v01, v10, v11])
                if u_all_ok and v_all_ok:
                    result["u_wind"][st] = float(u00 * w00 + u01 * w01 + u10 * w10 + u11 * w11)
                    result["v_wind"][st] = float(v00 * w00 + v01 * w01 + v10 * w10 + v11 * w11)
        else:
            for st in range(nsteps):
                sd = _get_step_numpy(cycle_dir, svar, st, var_meta)
                if sd is None:
                    continue
                arr = sd
                if arr.ndim == 2:
                    v00, v01, v10, v11 = arr[i0, j0], arr[i0, j1], arr[i1, j0], arr[i1, j1]
                else:
                    idx_00 = i0 * nlon + j0
                    idx_01 = i0 * nlon + j1
                    idx_10 = i1 * nlon + j0
                    idx_11 = i1 * nlon + j1
                    v00, v01, v10, v11 = arr[idx_00], arr[idx_01], arr[idx_10], arr[idx_11]
                all_ok = all(x != MISSING for x in [v00, v01, v10, v11])
                if all_ok:
                    result[svar][st] = float(v00 * w00 + v01 * w01 + v10 * w10 + v11 * w11)

    return result


def _deaccumulate_precip(tp_series: list) -> list:
    result = [None] * len(tp_series)
    prev = None
    for i in range(len(tp_series)):
        cur = tp_series[i]
        if cur is None:
            result[i] = None
            prev = None
        elif prev is not None and cur >= prev:
            result[i] = round(cur - prev, 2)
            prev = cur
        else:
            result[i] = round(cur, 2)
            prev = cur
    return result


def _normalize_to_hourly(values: list, steps: list) -> list:
    result = [None] * len(values)
    if len(values) != len(steps):
        return result
    for i in range(len(values)):
        val = values[i]
        if val is None:
            continue
        if i == 0:
            result[i] = val
        else:
            interval = steps[i] - steps[i - 1]
            if interval > 0:
                result[i] = round(val / interval, 2)
    return result


def _build_forecast_days(steps: list, forecast_data: dict, cycle: str,
                         model_name: str, tz_name: str, debug: bool = False) -> list:
    try:
        init_dt = datetime.strptime(cycle + "+0000", "%Y%m%d%H%z")
    except (ValueError, OverflowError):
        return []

    t2m = forecast_data.get("t2m", [])
    rh2m = forecast_data.get("rh2m", [])
    tcc = forecast_data.get("tcc", [])
    cape = forecast_data.get("cape", [])
    u_wind = forecast_data.get("u_wind", [])
    v_wind = forecast_data.get("v_wind", [])

    if model_name == "consensus":
        deacc_tp = forecast_data.get("tp", [])
    else:
        deacc_tp = _deaccumulate_precip(forecast_data.get("tp", []))
        deacc_tp = _normalize_to_hourly(deacc_tp, steps)

    temp_spread_list = forecast_data.get("temperature_spread")
    precip_min_list = forecast_data.get("precipitation_min")
    precip_max_list = forecast_data.get("precipitation_max")

    day_map: dict[str, list] = {}

    for si, step_hour in enumerate(steps):
        utc_dt = init_dt + timedelta(hours=int(step_hour))
        local_dt, _ = _local_time_info(tz_name, utc_dt)
        date_key = local_dt.strftime("%Y-%m-%d")
        time_str = local_dt.strftime("%H:%M")

        temp = t2m[si] if si < len(t2m) else None
        rh = rh2m[si] if si < len(rh2m) else None
        tc = tcc[si] if si < len(tcc) else None
        cp = cape[si] if si < len(cape) else None
        pr = deacc_tp[si] if si < len(deacc_tp) else None
        u = u_wind[si] if si < len(u_wind) else None
        v = v_wind[si] if si < len(v_wind) else None

        wind_spd = round(math.hypot(u, v), 1) if (u is not None and v is not None) else None
        wind_dir_deg = math.degrees(math.atan2(-u, -v)) % 360 if (u is not None and v is not None) else None
        wind_dir = _cardinal_direction(wind_dir_deg) if wind_dir_deg is not None else None

        app_temp = None
        if temp is not None:
            app_temp = _apparent_temperature(temp, rh if rh is not None else 50,
                                              wind_spd)

        icon = _weather_icon(temp, round(pr, 1) if pr is not None else None, tc, rh if rh is not None else 50,
                              wind_spd, cp)

        entry = {
            "time": time_str,
            "icon": icon,
            "apparent_temperature": app_temp,
            "wind_speed": wind_spd,
            "wind_direction": wind_dir,
            "humidity": round(rh, 1) if rh is not None else None,
            "precipitation": pr,
        }

        if model_name == "consensus":
            entry["temperature_spread"] = (
                round(temp_spread_list[si], 1)
                if temp_spread_list and si < len(temp_spread_list)
                else None
            )
            if precip_min_list and precip_max_list and si < len(precip_min_list):
                entry["precipitation_range"] = [
                    precip_min_list[si], precip_max_list[si]
                ]
            else:
                entry["precipitation_range"] = None

        if debug:
            entry["temperature_2m"] = round(temp, 1) if temp is not None else None
            entry["u_wind"] = round(u, 2) if u is not None else None
            entry["v_wind"] = round(v, 2) if v is not None else None

        if date_key not in day_map:
            day_map[date_key] = []
        day_map[date_key].append(entry)

    days = []
    for date_key in sorted(day_map.keys())[:5]:
        days.append({"date": date_key, "hours": day_map[date_key]})

    return days


def _interp_to_hourly(steps: list, values: list) -> list:
    """Linearly interpolate a variable from native steps to hourly 0-120."""
    target = list(range(121))
    result: list = [None] * 121

    known: dict[int, float] = {}
    for s, v in zip(steps, values):
        if v is not None:
            known[int(s)] = v

    sorted_known = sorted(known.keys())

    for t in target:
        if t in known:
            result[t] = known[t]
            continue

        lo = None
        hi = None
        for s in sorted_known:
            if s < t:
                lo = s
            elif s > t:
                hi = s
                break

        if lo is not None and hi is not None:
            lo_val = known[lo]
            hi_val = known[hi]
            frac = (t - lo) / (hi - lo)
            result[t] = lo_val + frac * (hi_val - lo_val)
        else:
            result[t] = None

    return result


def _resample_forecast_to_hourly(data: dict) -> dict:
    """Resample all forecast variables to hourly 0-120 steps."""
    native_steps = data["steps"]
    hourly = {"model": data["model"], "cycle": data["cycle"], "steps": list(range(121))}

    scalar_vars = ["t2m", "rh2m", "tcc", "cape"]
    for var in scalar_vars:
        hourly[var] = _interp_to_hourly(native_steps, data.get(var, []))

    hourly["u_wind"] = _interp_to_hourly(native_steps, data.get("u_wind", []))
    hourly["v_wind"] = _interp_to_hourly(native_steps, data.get("v_wind", []))

    deacc_tp = _deaccumulate_precip(data.get("tp", []))
    deacc_tp = _normalize_to_hourly(deacc_tp, native_steps)
    hourly["tp"] = _interp_to_hourly(native_steps, deacc_tp)

    return hourly


def _compute_consensus(gfs_data: dict, ecmwf_data: dict, icon_data: dict) -> dict:
    gfs = _resample_forecast_to_hourly(gfs_data)
    ecmwf = _resample_forecast_to_hourly(ecmwf_data)
    icon = _resample_forecast_to_hourly(icon_data)

    steps = list(range(121))
    consensus: dict = {
        "model": "consensus",
        "cycle": gfs.get("cycle", ""),
        "steps": steps,
    }

    scalar_vars = ["t2m", "rh2m", "tcc", "cape"]
    for var in scalar_vars:
        series = []
        for s in steps:
            g = gfs.get(var, [])[s] if s < len(gfs.get(var, [])) else None
            e = ecmwf.get(var, [])[s] if s < len(ecmwf.get(var, [])) else None
            i = icon.get(var, [])[s] if s < len(icon.get(var, [])) else None
            vals = [v for v in (g, e, i) if v is not None]
            if len(vals) >= 2:
                series.append(round(float(np.median(vals)), 2))
            else:
                series.append(None)
        consensus[var] = series

    u_series = []
    v_series = []
    for s in steps:
        gu = gfs["u_wind"][s] if s < len(gfs["u_wind"]) else None
        eu = ecmwf["u_wind"][s] if s < len(ecmwf["u_wind"]) else None
        iu = icon["u_wind"][s] if s < len(icon["u_wind"]) else None
        gv = gfs["v_wind"][s] if s < len(gfs["v_wind"]) else None
        ev = ecmwf["v_wind"][s] if s < len(ecmwf["v_wind"]) else None
        iv = icon["v_wind"][s] if s < len(icon["v_wind"]) else None
        us = [v for v in (gu, eu, iu) if v is not None]
        vs = [v for v in (gv, ev, iv) if v is not None]
        if len(us) >= 2:
            u_series.append(round(float(np.median(us)), 2))
        else:
            u_series.append(None)
        if len(vs) >= 2:
            v_series.append(round(float(np.median(vs)), 2))
        else:
            v_series.append(None)
    consensus["u_wind"] = u_series
    consensus["v_wind"] = v_series

    temp_spread = []
    tp_consensus = []
    precip_mins = []
    precip_maxs = []
    for s in steps:
        g_t = gfs["t2m"][s] if s < len(gfs.get("t2m", [])) else None
        e_t = ecmwf["t2m"][s] if s < len(ecmwf.get("t2m", [])) else None
        i_t = icon["t2m"][s] if s < len(icon.get("t2m", [])) else None
        temps = [v for v in (g_t, e_t, i_t) if v is not None]
        if len(temps) >= 2:
            temp_spread.append(round(float(np.std(temps, ddof=1)), 1))
        else:
            temp_spread.append(None)

        gp = gfs.get("tp", [])[s] if s < len(gfs.get("tp", [])) else None
        ep = ecmwf.get("tp", [])[s] if s < len(ecmwf.get("tp", [])) else None
        ip = icon.get("tp", [])[s] if s < len(icon.get("tp", [])) else None
        vals = [v for v in (gp, ep, ip) if v is not None]
        if len(vals) >= 2:
            tp_consensus.append(round(float(np.median(vals)), 2))
            precip_mins.append(round(min(vals), 2))
            precip_maxs.append(round(max(vals), 2))
        else:
            tp_consensus.append(None)
            precip_mins.append(None)
            precip_maxs.append(None)

    consensus["tp"] = tp_consensus
    consensus["temperature_spread"] = temp_spread
    consensus["precipitation_min"] = precip_mins
    consensus["precipitation_max"] = precip_maxs

    return consensus


FORECAST_MODEL_KEYS = {
    "gfs": "gfs",
    "ecmwf": "ecmwf-hres",
    "icon": "icon",
    "consensus": "consensus",
}


@app.get("/api/forecast")
async def get_forecast(
    lat: float = Query(...),
    lon: float = Query(...),
    model: str = Query(...),
    name: str = Query(""),
    debug: bool = Query(False),
):
    if model == "consensus":
        gfs_data = _interpolate_model_forecast("gfs", lat, lon)
        ecmwf_data = _interpolate_model_forecast("ecmwf-hres", lat, lon)
        icon_data = _interpolate_model_forecast("icon", lat, lon)

        if gfs_data is None or ecmwf_data is None or icon_data is None:
            missing = []
            if gfs_data is None:
                missing.append("GFS")
            if ecmwf_data is None:
                missing.append("ECMWF HRES")
            if icon_data is None:
                missing.append("ICON")
            raise HTTPException(404, f"Forecast data not available for: {', '.join(missing)}")

        forecast_data = _compute_consensus(gfs_data, ecmwf_data, icon_data)

        if debug:
            gfs_hourly = _resample_forecast_to_hourly(gfs_data)
            ecmwf_hourly = _resample_forecast_to_hourly(ecmwf_data)
            icon_hourly = _resample_forecast_to_hourly(icon_data)
            _dump = {k: v for k, v in gfs_data.items() if k != "model"}
            _dump.update({"_resampled": {k: v for k, v in gfs_hourly.items() if k != "model"}})
            debug_data = {"gfs": _dump}
            _dump = {k: v for k, v in ecmwf_data.items() if k != "model"}
            _dump.update({"_resampled": {k: v for k, v in ecmwf_hourly.items() if k != "model"}})
            debug_data["ecmwf-hres"] = _dump
            _dump = {k: v for k, v in icon_data.items() if k != "model"}
            _dump.update({"_resampled": {k: v for k, v in icon_hourly.items() if k != "model"}})
            debug_data["icon"] = _dump

    elif model in ("gfs", "ecmwf", "icon"):
        model_key = FORECAST_MODEL_KEYS[model]
        forecast_data = _interpolate_model_forecast(model_key, lat, lon)
        if forecast_data is None:
            raise HTTPException(404, f"Forecast data not available for model '{model}'")

        if debug:
            debug_data = {
                model: {k: v for k, v in forecast_data.items() if k != "model"}
            }
    else:
        raise HTTPException(400, f"Unknown model '{model}'. Use one of: consensus, gfs, ecmwf, icon")

    cycle = forecast_data.get("cycle", "")
    tz_name = _resolve_timezone(lat, lon)

    try:
        init_dt = datetime.strptime(cycle, "%Y%m%d%H")
        issued_str = init_dt.strftime("%Y-%m-%dT%H:00Z")
        _, tz_offset = _local_time_info(tz_name, init_dt.replace(tzinfo=dt_timezone.utc))
    except (ValueError, OverflowError):
        issued_str = cycle
        tz_offset = "+00:00"

    days = _build_forecast_days(
        forecast_data["steps"], forecast_data, cycle, model, tz_name, debug
    )

    response = {
        "location": {
            "name": name,
            "lat": round(lat, 2),
            "lon": round(lon, 2),
            "timezone": tz_name,
            "utc_offset": tz_offset,
        },
        "forecast": {
            "model": model,
            "issued": issued_str,
            "days": days,
        },
    }

    if debug:
        response["debug"] = debug_data

    return JSONResponse(response)


@app.post("/admin/clear-cache")
async def clear_cache():
    _tile_cache.clear()
    _smoothed_cache.clear()
    return JSONResponse({"status": "ok", "message": "Caches cleared"})

