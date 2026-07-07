#!/usr/bin/env python3
"""
Build ICON interpolation lookup table from DWD grid definition.

Downloads ICON grid coordinates (CLON, CLAT) from DWD opendata,
builds a 2D Delaunay triangulation over ICON cell centres, and
precomputes barycentric interpolation weights for every point
on a regular 0.25° lat/lon grid.

Output .npz file contains:
  vertex_indices:      (nlat, nlon, 3) int32   — 3 cell indices per output point
  barycentric_weights: (nlat, nlon, 3) float32 — interpolation weights
  mask:                (nlat, nlon) bool        — True where outside the ICON mesh
  lat_grid:            (nlat,) float64
  lon_grid:            (nlon,) float64
  ncells:              int                       — number of ICON cells
"""

from __future__ import annotations

import argparse
import bz2
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.request import urlopen

import numpy as np
from scipy.spatial import Delaunay

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raster_data" / "icon" / "icon_lookup.npz"
DEFAULT_GRID_CACHE = PROJECT_ROOT / "data" / "raster_data" / "icon"

DLAT = 0.25
DLON = 0.25
SEAM_BUFFER = 5.0
QUERY_BATCH = 50_000


def download_bz2_decompress(url: str, dest: Path, timeout: int = 120) -> None:
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  Downloading {url} ...", file=sys.stderr, flush=True)
    with urlopen(url, timeout=timeout) as resp:
        with bz2.open(resp, "rb") as decomp:
            with open(dest, "wb") as out:
                out.write(decomp.read())
    print(f"  Saved {dest} ({dest.stat().st_size} bytes)", file=sys.stderr)


def load_grib_1d(filepath: Path) -> np.ndarray:
    import eccodes

    with open(filepath, "rb") as fh:
        gid = eccodes.codes_grib_new_from_file(fh)
        vals = eccodes.codes_get_array(gid, "values")
        eccodes.codes_release(gid)
    return vals


def triangulation_input(coords: np.ndarray) -> np.ndarray:
    """Transform (lon, lat) to Delaunay metric space: (lon·cos(lat), lat)."""
    lon, lat = coords[:, 0], coords[:, 1]
    x = lon * np.cos(np.deg2rad(lat))
    return np.column_stack((x, lat))


def extend_for_seam(
    lon: np.ndarray, lat: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """
    Duplicate cells near ±180° with adjusted longitude.
    Returns (extended_coords, cell_index_map) where:
      extended_coords: shape (n_orig + n_dup, 2)  — (lon, lat) in degrees
      cell_index_map:  shape (n_orig + n_dup,)     — maps extended index → original index
    """
    n_orig = len(lon)

    near_plus_mask = lon >= 180.0 - SEAM_BUFFER
    near_minus_mask = lon <= -180.0 + SEAM_BUFFER

    dup_indices: list[int] = []
    dup_lons: list[float] = []
    dup_lats: list[float] = []

    for idx in np.where(near_plus_mask)[0]:
        dup_indices.append(int(idx))
        dup_lons.append(float(lon[idx] - 360.0))
        dup_lats.append(float(lat[idx]))
    for idx in np.where(near_minus_mask)[0]:
        dup_indices.append(int(idx))
        dup_lons.append(float(lon[idx] + 360.0))
        dup_lats.append(float(lat[idx]))

    ext_lon = np.concatenate([lon, np.array(dup_lons, dtype=lon.dtype)])
    ext_lat = np.concatenate([lat, np.array(dup_lats, dtype=lat.dtype)])
    ext_coords = np.column_stack((ext_lon, ext_lat))

    cell_index_map = np.concatenate([
        np.arange(n_orig, dtype=np.int32),
        np.array(dup_indices, dtype=np.int32),
    ])

    if len(dup_indices):
        pct = len(dup_indices) / n_orig * 100
        print(
            f"  Seam duplicates: {len(dup_indices)} cells ({pct:.1f}% of {n_orig:,} total)",
            file=sys.stderr,
        )

    return ext_coords, cell_index_map


def target_grid() -> tuple[np.ndarray, np.ndarray]:
    lat = np.arange(90.0, -90.0 - DLAT / 2.0001, -DLAT, dtype=np.float64)
    lat = lat[:721]  # 90.0 → -90.0
    lon = np.arange(-180.0, 180.0 + DLON / 2.0001, DLON, dtype=np.float64)
    lon = lon[:1441]  # -180.0 → 180.0
    return lat, lon


def _barycentric(tri_pts: np.ndarray, query: np.ndarray) -> Optional[np.ndarray]:
    """Compute (w0, w1, w2) barycentric weights for query point in triangle."""
    a, b, c = tri_pts[0], tri_pts[1], tri_pts[2]
    v0 = b - a
    v1 = c - a
    v2 = query - a
    d00 = float(np.dot(v0, v0))
    d01 = float(np.dot(v0, v1))
    d11 = float(np.dot(v1, v1))
    d20 = float(np.dot(v2, v0))
    d21 = float(np.dot(v2, v1))
    denom = d00 * d11 - d01 * d01
    if abs(denom) < 1e-35:
        return None
    w1 = (d11 * d20 - d01 * d21) / denom
    w2 = (d00 * d21 - d01 * d20) / denom
    w0 = 1.0 - w1 - w2
    if w0 < -1e-5 or w1 < -1e-5 or w2 < -1e-5:
        return None
    return np.array([w0, w1, w2], dtype=np.float32)


def compute_lookup(
    tri: Delaunay,
    cell_index_map: np.ndarray,
    n_orig: int,
    ext_coords_lonlat: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Build (nlat, nlon, 3) vertex_indices, weights, and (nlat, nlon) mask.

    cell_index_map[k] = original ICON cell index for extended vertex k.
    """
    lat_grid, lon_grid = target_grid()
    nl, nn = len(lat_grid), len(lon_grid)

    vertex_indices = np.full((nl, nn, 3), -1, dtype=np.int32)
    barycentric_weights = np.zeros((nl, nn, 3), dtype=np.float32)
    mask = np.ones((nl, nn), dtype=bool)

    yy, xx = np.meshgrid(lat_grid, lon_grid, indexing="ij")
    q_lat = yy.ravel()
    q_lon = xx.ravel()
    query_pts = triangulation_input(np.column_stack((q_lon, q_lat)))

    n_query = nl * nn
    n_batches = int(np.ceil(n_query / QUERY_BATCH))

    print(
        f"  Computing weights for {n_query:,} points ({n_batches} batches of {QUERY_BATCH:,}) ...",
        file=sys.stderr,
        flush=True,
    )
    t0 = time.monotonic()

    for b in range(n_batches):
        start = b * QUERY_BATCH
        end = min(start + QUERY_BATCH, n_query)
        batch_pts = query_pts[start:end]
        batch_lat = q_lat[start:end]

        simplex = tri.find_simplex(batch_pts)

        for i_local, sim in enumerate(simplex):
            i_global = start + i_local

            if sim == -1 or abs(batch_lat[i_local]) > 89.95:
                continue

            verts = tri.simplices[sim]
            vert_coords = tri.points[verts]

            w = _barycentric(vert_coords, batch_pts[i_local])
            if w is None:
                continue

            # Map extended vertex indices back to original ICON cell indices
            orig_verts = cell_index_map[verts]

            ni = i_global // nn
            nj = i_global % nn
            vertex_indices[ni, nj, :] = orig_verts.astype(np.int32)
            barycentric_weights[ni, nj, :] = w
            mask[ni, nj] = False

        if (b + 1) % 20 == 0 or b == n_batches - 1:
            elapsed = time.monotonic() - t0
            pct = (b + 1) / n_batches * 100
            print(
                f"    batch {b + 1}/{n_batches} ({pct:.0f}%)  {elapsed:.0f}s elapsed",
                file=sys.stderr,
                flush=True,
            )

    filled = (~mask).sum()
    print(
        f"  Valid points: {filled:,} / {n_query:,} ({filled / n_query * 100:.1f}%)  "
        f"in {time.monotonic() - t0:.1f}s",
        file=sys.stderr,
    )
    return vertex_indices, barycentric_weights, mask


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
        help=f"Output .npz file path (default: {DEFAULT_OUTPUT})",
    )
    p.add_argument(
        "--grid-cache-dir",
        default=str(DEFAULT_GRID_CACHE),
        help=f"Directory to cache downloaded grid files (default: {DEFAULT_GRID_CACHE})",
    )
    p.add_argument(
        "--cycle",
        default="2026070300",
        help="Cycle in YYYYMMDDHH format for DWD URLs (default: 2026070300)",
    )
    p.add_argument(
        "--keep-temp", action="store_true",
        help="Keep cached CLON/CLAT .grib2 files after building",
    )
    p.add_argument(
        "--force-download", action="store_true",
        help="Re-download CLON/CLAT even if cached",
    )
    args = p.parse_args()

    cycle_hour = args.cycle[-2:]
    cache_dir = Path(args.grid_cache_dir).expanduser().resolve()
    out_path = Path(args.output).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Phase 1a: Download ──
    clon_url = (
        f"https://opendata.dwd.de/weather/nwp/icon/grib/{cycle_hour}/clon/"
        f"icon_global_icosahedral_time-invariant_{args.cycle}_CLON.grib2.bz2"
    )
    clat_url = (
        f"https://opendata.dwd.de/weather/nwp/icon/grib/{cycle_hour}/clat/"
        f"icon_global_icosahedral_time-invariant_{args.cycle}_CLAT.grib2.bz2"
    )
    clon_path = cache_dir / f"ICON_CLON_{args.cycle}.grib2"
    clat_path = cache_dir / f"ICON_CLAT_{args.cycle}.grib2"

    if args.force_download:
        clon_path.unlink(missing_ok=True)
        clat_path.unlink(missing_ok=True)

    print("Phase 1a: Download ICON grid definition ...", flush=True)
    t0 = time.monotonic()
    download_bz2_decompress(clon_url, clon_path)
    download_bz2_decompress(clat_url, clat_path)
    print(f"  Done in {time.monotonic() - t0:.1f}s\n", flush=True)

    # ── Phase 1b: Load coordinates ──
    print("Phase 1b: Load CLON/CLAT coordinates ...", flush=True)
    clon = load_grib_1d(clon_path)
    clat = load_grib_1d(clat_path)
    n_orig = len(clon)
    print(f"  Loaded {n_orig:,} grid cells", flush=True)
    print(f"  CLON: [{clon.min():.4f}, {clon.max():.4f}]°", flush=True)
    print(f"  CLAT: [{clat.min():.4f}, {clat.max():.4f}]°", flush=True)

    if not args.keep_temp:
        clon_path.unlink(missing_ok=True)
        clat_path.unlink(missing_ok=True)

    # ── Phase 2: Build Delaunay ──
    print("\nPhase 2: Build Delaunay triangulation ...", flush=True)
    ext_coords, cell_index_map = extend_for_seam(clon, clat)
    pts = triangulation_input(ext_coords)
    print(f"  Total points: {pts.shape[0]:,}", flush=True)
    t2 = time.monotonic()
    tri = Delaunay(pts)
    print(f"  Done in {time.monotonic() - t2:.1f}s  ({tri.nsimplex:,} simplices)\n", flush=True)

    # ── Phase 3: Compute lookup ──
    print("Phase 3: Compute barycentric lookup table ...", flush=True)
    vertex_indices, barycentric_weights, mask = compute_lookup(
        tri, cell_index_map, n_orig, ext_coords
    )

    # ── Phase 4: Save ──
    print(f"\nPhase 4: Save lookup table to {out_path} ...", flush=True)
    lat_grid, lon_grid = target_grid()
    np.savez_compressed(
        out_path,
        vertex_indices=vertex_indices,
        barycentric_weights=barycentric_weights,
        mask=mask,
        lat_grid=lat_grid,
        lon_grid=lon_grid,
        ncells=n_orig,
    )
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"  Saved: {out_path} ({size_mb:.1f} MB)\n", flush=True)
    print("Done.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
