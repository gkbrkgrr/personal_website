#!/usr/bin/env python3
"""
Shared isoline tile rendering logic for tile_server and preprocess_gfs.
"""

from __future__ import annotations

import bisect
import io
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_FILE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _get_font(z: int) -> ImageFont.FreeTypeFont:
    size = max(9, min(16, z + 6))
    return ImageFont.truetype(FONT_FILE, size=size)


def _make_label_image(label: str, font: ImageFont.FreeTypeFont,
                      angle: float) -> Image.Image:
    temp = Image.new("RGBA", (1, 1))
    temp_draw = ImageDraw.Draw(temp)
    bbox = temp_draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    halo_pad = 3
    w, h = tw + halo_pad * 2, th + halo_pad * 2

    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)

    halo_fill = (255, 255, 255, 210)
    text_fill = (30, 30, 30, 230)
    tx = halo_pad - bbox[0]
    ty = halo_pad - bbox[1]

    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            d.text((tx + dx, ty + dy), label, font=font, fill=halo_fill)

    d.text((tx, ty), label, font=font, fill=text_fill)

    if angle != 0:
        img = img.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)

    return img

MISSING = -9999.0
TILE_SIZE = 256

ISOLINE_TICKS: dict[str, list[float]] = {
    "t2m":     [-45, -40, -35, -30, -25, -20, -15, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50],
    "d2m":     [-32, -28, -24, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30],
    "rh700":   [15, 30, 45, 60, 75, 90],
    "prmsl":   [870, 880, 890, 900, 910, 920, 930, 940, 950, 960, 970, 980, 990, 1000, 1010, 1020, 1030, 1040, 1050, 1060, 1070, 1080],
    "hgt850":  list(range(47, 303, 3)),
    "hgt700":  list(range(132, 390, 3)),
    "hgt500":  [462, 468, 474, 480, 486, 492, 498, 504, 510, 516, 522, 528, 534, 540, 546, 552, 558, 564, 570, 576, 582, 588, 594, 600],
    "hgt300":  list(range(600, 1114, 6)),
    "hgt200":  list(range(850, 1365, 6)),
    "thickness": [480, 484, 488, 492, 496, 500, 504, 508, 512, 516, 520, 524, 528, 532, 536, 540, 544, 548, 552, 556, 560, 564, 568, 572, 576, 580, 584, 588, 592, 596],
    "tmp850":   [-36, -34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34],
    "tmp700":   [-42, -40, -38, -36, -34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20],
    "tmp500":   [-56, -54, -52, -50, -48, -46, -44, -42, -40, -38, -36, -34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2],
    "tmp300":   [-63, -62, -61, -60, -59, -58, -57, -56, -55, -54, -53, -52, -51, -50, -49, -48, -47, -46, -45, -44, -43, -42, -41, -40, -39, -38, -37, -36, -35, -34, -33, -32, -31, -30, -29, -28, -27],
    "tmp200":   [-72, -71, -70, -69, -68, -67, -66, -65, -64, -63, -62, -61, -60, -59, -58, -57, -56, -55, -54, -53, -52, -51, -50, -49, -48, -47, -46, -45, -44, -43, -42, -41, -40, -39, -38, -37],
    "tp":       [0.0, 0.25, 1.27, 2.54, 3.81, 5.08, 7.62, 10.16, 12.7, 19.05, 25.4, 31.75, 38.1, 44.45, 50.8, 63.5, 76.2, 88.9, 101.6, 114.3, 127.0, 139.7, 152.4, 177.8, 203.2, 228.6, 254.0, 304.8, 355.6, 406.4, 508.0, 609.6],
    "rvort850": [-34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 35, 40, 45],
    "rvort700": [-34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 35, 40, 45],
    "rvort500": [-34, -32, -30, -28, -26, -24, -22, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 35, 40, 45],
    "wind10m":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "wind850":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "wind700":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "wind500":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "wind300":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "wind200":  [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54, 56, 58, 60],
    "cape":     [0, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900, 2000, 2100, 2200, 2300, 2400, 2500, 2600, 2700, 2800, 2900, 3000, 3200, 3400, 3600, 3800, 4000, 4200, 4400, 4600, 4800, 5000, 5200, 5400, 5600, 5800, 6000, 6200, 6400, 6600, 6800, 7000],
}

WIND_SIGMA: dict[str, float] = {
    "wind10m": 3.0,
    "wind850": 2.5,
    "wind700": 2.0,
    "wind500": 1.5,
    "wind300": 1.5,
    "wind200": 1.0,
}


# ── Gaussian smoothing ────────────────────────────────────────────────────


def _gaussian_kernel_1d(sigma: float, truncate: float = 3.0) -> np.ndarray:
    half = int(truncate * sigma + 0.5)
    x = np.arange(-half, half + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    return kernel / kernel.sum()


def gaussian_smooth(data: np.ndarray, sigma: float) -> np.ndarray:
    nlat, nlon = data.shape
    kernel = _gaussian_kernel_1d(sigma).astype(np.float64)
    valid = data != MISSING
    filled = np.where(valid, data, 0.0).astype(np.float64)
    count = valid.astype(np.float64)
    for i in range(nlat):
        filled[i] = np.convolve(filled[i], kernel, mode="same")
        count[i] = np.convolve(count[i], kernel, mode="same")
    for j in range(nlon):
        filled[:, j] = np.convolve(filled[:, j], kernel, mode="same")
        count[:, j] = np.convolve(count[:, j], kernel, mode="same")
    result = np.where(count > 1e-10, filled / count, float(MISSING))
    return result.astype(np.float32)


# ── Tile math ────────────────────────────────────────────────────────────


def tile_to_ll(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    n = 2 ** z
    lon_min = x / n * 360.0 - 180.0
    lon_max = (x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return lat_min, lat_max, lon_min, lon_max


def grid_slice(meta: dict, lat_min: float, lat_max: float, lon_min: float, lon_max: float) -> tuple[int, int, int, int] | None:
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


def ll_to_pixel(lat: float, lon: float, z: int, tile_x: int, tile_y: int) -> tuple[float, float]:
    n = 2 ** z
    lat_rad = math.radians(lat)
    world_x = (lon + 180.0) / 360.0 * n * TILE_SIZE
    world_y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n * TILE_SIZE
    px = world_x - tile_x * TILE_SIZE
    py = world_y - tile_y * TILE_SIZE
    return px, py


# ── Marching squares ──────────────────────────────────────────────────────


def _contour_case(v00: float, v01: float, v10: float, v11: float,
                   level: float, lat0: float, lat1: float, lon0: float, lon1: float,
                   dlat: float, dlon: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Compute contour segments for a single cell at a single level."""
    idx = 0
    if v00 >= level: idx |= 1
    if v01 >= level: idx |= 2
    if v11 >= level: idx |= 4
    if v10 >= level: idx |= 8
    if idx == 0 or idx == 15:
        return []

    top_lon = lon0 + dlon * ((level - v00) / (v01 - v00) if v00 != v01 else 0.5)
    bot_lon = lon0 + dlon * ((level - v10) / (v11 - v10) if v10 != v11 else 0.5)
    left_lat = lat0 + dlat * ((level - v00) / (v10 - v00) if v00 != v10 else 0.5)
    right_lat = lat0 + dlat * ((level - v01) / (v11 - v01) if v01 != v11 else 0.5)

    top = (float(lat0), float(top_lon))
    bottom = (float(lat1), float(bot_lon))
    left = (float(left_lat), float(lon0))
    right = (float(right_lat), float(lon1))

    if idx in (1, 14): return [(left, top)]
    if idx in (2, 13): return [(top, right)]
    if idx in (3, 12): return [(left, right)]
    if idx in (4, 11): return [(bottom, right)]
    if idx == 5: return [(left, top), (bottom, right)]
    if idx in (6, 9): return [(top, bottom)]
    if idx in (7, 8): return [(left, bottom)]
    if idx == 10: return [(top, right), (left, bottom)]
    return []


def march_squares_multi(grid: np.ndarray, nlat: int, nlon: int,
                         levels: list[float], lat_max: float, lon_min: float
                         ) -> list[list[tuple[tuple[float, float], tuple[float, float]]]]:
    """One cell pass — processes only tick levels that cross each cell."""
    dlat = -0.25
    dlon = 0.25
    segs_per_level: list[list[tuple[tuple[float, float], tuple[float, float]]]] = [[] for _ in levels]

    for i in range(nlat - 1):
        for j in range(nlon - 1):
            v00, v01 = grid[i, j], grid[i, j + 1]
            v10, v11 = grid[i + 1, j], grid[i + 1, j + 1]
            if MISSING in (v00, v01, v10, v11):
                continue

            v_min = min(v00, v01, v10, v11)
            v_max = max(v00, v01, v10, v11)
            lo = bisect.bisect_left(levels, v_min)
            hi = bisect.bisect_right(levels, v_max)
            if lo >= hi:
                continue

            lat0 = lat_max + dlat * i
            lat1 = lat_max + dlat * (i + 1)
            lon0 = lon_min + dlon * j
            lon1 = lon_min + dlon * (j + 1)

            for li in range(lo, hi):
                segs = _contour_case(v00, v01, v10, v11, levels[li],
                                     lat0, lat1, lon0, lon1, dlat, dlon)
                segs_per_level[li].extend(segs)

    return segs_per_level


# ── Tile rendering ────────────────────────────────────────────────────────


def render_tile(step_data: np.ndarray, meta: dict, ticks: list[float],
                z: int, x: int, y: int, width: int = 1,
                level_colors: list[tuple[int, int, int, int]] | None = None) -> bytes:
    """Render a single isoline tile. Returns PNG bytes."""
    lat_min, lat_max, lon_min, lon_max = tile_to_ll(z, x, y)

    indices = grid_slice(meta, lat_min, lat_max, lon_min, lon_max)
    if indices is None:
        img = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
        return _rgba_to_png_bytes(np.array(img))

    i1, i2, j1, j2 = indices
    pad = 1
    pi1 = max(0, i1 - pad)
    pi2 = min(meta["nlat"], i2 + pad)
    pj1 = max(0, j1 - pad)
    pj2 = min(meta["nlon"], j2 + pad)
    sub = step_data[pi1:pi2, pj1:pj2]
    sub_nlat, sub_nlon = sub.shape

    padded_lat_max = meta["latMax"] - pi1 * 0.25
    padded_lon_min = meta["lonMin"] + pj1 * 0.25

    segs_per_level = march_squares_multi(sub, sub_nlat, sub_nlon, ticks,
                                          padded_lat_max, padded_lon_min)

    img = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    for li, segs in enumerate(segs_per_level):
        fill = level_colors[li] if level_colors else (0, 0, 0, 200)
        for (lat0, lon0), (lat1, lon1) in segs:
            px0, py0 = ll_to_pixel(lat0, lon0, z, x, y)
            px1, py1 = ll_to_pixel(lat1, lon1, z, x, y)
            if (px0 < 0 and px1 < 0) or (px0 > TILE_SIZE and px1 > TILE_SIZE):
                continue
            if (py0 < 0 and py1 < 0) or (py0 > TILE_SIZE and py1 > TILE_SIZE):
                continue
            draw.line([(px0, py0), (px1, py1)], fill=fill, width=width)

    if z >= 3:
        font = _get_font(z)
        min_dist = {3: 140, 4: 120, 5: 100, 6: 90}.get(z, 75)
        margin = 40

        for li, segs in enumerate(segs_per_level):
            level = ticks[li]
            label = _fmt_label(level)
            chain_dist = 0.0

            for si, ((lat0, lon0), (lat1, lon1)) in enumerate(segs):
                px0, py0 = ll_to_pixel(lat0, lon0, z, x, y)
                px1, py1 = ll_to_pixel(lat1, lon1, z, x, y)

                seg_len = math.hypot(px1 - px0, py1 - py0)
                chain_dist += seg_len

                if chain_dist < min_dist:
                    continue

                mx, my = (px0 + px1) / 2, (py0 + py1) / 2

                if mx < margin or mx > TILE_SIZE - margin or my < margin or my > TILE_SIZE - margin:
                    chain_dist = 0.0
                    continue

                dx = px1 - px0
                dy = py1 - py0
                if seg_len > 1e-6:
                    angle = math.degrees(math.atan2(dy, dx))
                    if angle > 90:
                        angle -= 180
                    elif angle < -90:
                        angle += 180
                    angle = max(-45, min(45, angle))
                else:
                    angle = 0

                label_img = _make_label_image(label, font, -angle)
                lw, lh = label_img.size
                paste_x = int(mx - lw / 2)
                paste_y = int(my - lh / 2)
                img.paste(label_img, (paste_x, paste_y), label_img)

                chain_dist = 0.0

    return _rgba_to_png_bytes(np.array(img))


def _fmt_label(value: float) -> str:
    if abs(value) >= 1e6:
        return f"{value / 1e6:.1f}M"
    if abs(value) >= 10000:
        return f"{value / 100:.0f}"
    if abs(value) >= 100:
        return str(int(round(value)))
    if abs(value) >= 10:
        return f"{value:.0f}"
    if value == int(value):
        return str(int(value))
    return f"{value:.1f}"


def _rgba_to_png_bytes(rgba: np.ndarray) -> bytes:
    img = Image.fromarray(rgba, "RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Wind barb rendering ────────────────────────────────────────────────────


def render_wind_tile(step_data: np.ndarray, meta: dict,
                     z: int, x: int, y: int, density: int,
                     color: tuple[int, int, int, int],
                     speed_grid: np.ndarray | None = None,
                     lut: np.ndarray | None = None,
                     vmin: float = 0.0, vmax: float = 1.0) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lat_min, lat_max, lon_min, lon_max = tile_to_ll(z, x, y)

    indices = grid_slice(meta, lat_min, lat_max, lon_min, lon_max)
    if indices is None:
        img = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
        return _rgba_to_png_bytes(np.array(img))

    i1, i2, j1, j2 = indices
    u_grid, v_grid = step_data[0], step_data[1]

    lat_max_g, lon_min_g = meta["latMax"], meta["lonMin"]

    px_list, py_list, u_list, v_list = [], [], [], []
    sp_list = [] if speed_grid is not None else None

    for gi in range(i1, i2, density):
        row_num = (gi - i1) // density
        offset = (density // 2) if row_num % 2 else 0
        for gj in range(j1 + offset, j2, density):
            ui = float(u_grid[gi, gj])
            vi = float(v_grid[gi, gj])
            if ui == MISSING or vi == MISSING:
                continue
            if abs(ui) < 0.5 and abs(vi) < 0.5:
                continue
            lat = lat_max_g - gi * 0.25
            lon = lon_min_g + gj * 0.25
            px, py = ll_to_pixel(lat, lon, z, x, y)
            if px < -50 or px > TILE_SIZE + 50 or py < -50 or py > TILE_SIZE + 50:
                continue
            px_list.append(px)
            py_list.append(py)
            u_list.append(ui)
            v_list.append(vi)
            if sp_list is not None:
                sp_list.append(float(speed_grid[gi, gj]))

    if not px_list:
        img = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
        return _rgba_to_png_bytes(np.array(img))

    px_arr = np.array(px_list, dtype=np.float64)
    py_arr = np.array(py_list, dtype=np.float64)
    u_arr = np.array(u_list, dtype=np.float64)
    v_arr = np.array(v_list, dtype=np.float64)

    speed_kt = np.sqrt(u_arr ** 2 + v_arr ** 2) * 1.94384
    valid = speed_kt >= 2.5
    if sp_list is not None:
        sp_arr = np.array(sp_list, dtype=np.float64)
        valid &= (sp_arr != MISSING)

    px_arr, py_arr = px_arr[valid], py_arr[valid]
    u_arr, v_arr = u_arr[valid], v_arr[valid]
    u_arr = u_arr * 1.94384
    v_arr = v_arr * 1.94384
    if sp_list is not None:
        sp_arr = sp_arr[valid]

    if len(px_arr) == 0:
        img = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
        return _rgba_to_png_bytes(np.array(img))

    dpi = 200
    figsize = (TILE_SIZE / dpi, TILE_SIZE / dpi)
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)

    barb_length_multiplier = 0.6
    length = 5.5 * barb_length_multiplier if z <= 3 else 6.5 * barb_length_multiplier if z <= 5 else 7.5 * barb_length_multiplier

    if sp_list is not None and lut is not None:
        denom = vmax - vmin if vmax != vmin else 1.0
        colors = []
        for s in sp_arr:
            idx = min(255, int(max(0, (s - vmin) / denom) * 255))
            c = lut[idx]
            colors.append((int(c[0]) / 255.0, int(c[1]) / 255.0, int(c[2]) / 255.0))
        ax.barbs(px_arr, py_arr, u_arr, v_arr,
                 barbcolor=colors, flagcolor=colors,
                 length=length, pivot="middle", linewidth=0.2,
                 barb_increments={"half": 5, "full": 10, "flag": 50})
    else:
        ax.barbs(px_arr, py_arr, u_arr, v_arr,
                 barbcolor="black", flagcolor="black",
                 length=length, pivot="middle", linewidth=0.2,
                 barb_increments={"half": 5, "full": 10, "flag": 50})

    ax.set_xlim(0, TILE_SIZE)
    ax.set_ylim(TILE_SIZE, 0)
    ax.set_aspect("equal")
    ax.axis("off")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True, dpi=dpi,
                bbox_inches="tight", pad_inches=0)
    plt.close(fig)
    return buf.getvalue()
