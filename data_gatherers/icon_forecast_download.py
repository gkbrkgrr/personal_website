#!/usr/bin/env python3
"""
Download ICON global forecasts from DWD opendata.

ICON publishes each variable×level×timestep as a separate .grib2.bz2 file.
This script downloads the selected variables, decompresses, and concatenates
them into a single .grib2 file per forecast step.

Forecast subset (default):
  - Single-level: T_2M, TD_2M, U_10M, V_10M, PMSL, TOT_PREC, RELHUM_2M
  - Pressure-level (1000,925,850,700,500,300,250,200 hPa):
      T, U, V, FI, RELHUM
  - Model-level (optional): T, U, V, W (all 120+ native model levels)

Files are saved as:
  data/raster_data/icon/<HH>/icon_<yyyymmddhh>_<fff>.grib2
"""

from __future__ import annotations

import argparse
import bz2
import concurrent.futures
import http.client
import shutil
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

BASE_URL = "https://opendata.dwd.de/weather/nwp/icon/grib"

DEFAULT_PRESSURE_LEVELS = (1000, 925, 850, 700, 500, 300, 250, 200)

SINGLE_LEVEL_VARS: tuple[tuple[str, str], ...] = (
    ("t_2m", "T_2M"),
    ("td_2m", "TD_2M"),
    ("u_10m", "U_10M"),
    ("v_10m", "V_10M"),
    ("pmsl", "PMSL"),
    ("tot_prec", "TOT_PREC"),
    ("relhum_2m", "RELHUM_2M"),
    ("cape_con", "CAPE_CON"),
)

PRESSURE_LEVEL_VARS: tuple[tuple[str, str], ...] = (
    ("t", "T"),
    ("u", "U"),
    ("v", "V"),
    ("fi", "FI"),
    ("relhum", "RELHUM"),
)

MODEL_LEVEL_VARS: tuple[tuple[str, str], ...] = (
    ("t", "T"),
    ("u", "U"),
    ("v", "V"),
    ("w", "W"),
)

_ALL_KNOWN_PRESSURE_LEVELS = frozenset(
    {30, 50, 70, 100, 150, 200, 250, 300, 400, 500, 600, 700, 800, 850, 900, 925, 950, 1000}
)

DEFAULT_WAIT_INTERVAL_SECONDS = 60.0
DEFAULT_MAX_WAIT_SECONDS = 7200.0
DEFAULT_STEPS = list(range(0, 79)) + list(range(81, 121, 3))
DEFAULT_WORKERS = 12

_tls = threading.local()


class NotReadyError(RuntimeError):
    pass


@dataclass(frozen=True)
class IconRequest:
    cycle: datetime
    step_hours: int

    @property
    def cycle_str(self) -> str:
        return self.cycle.strftime("%Y%m%d%H")

    @property
    def step_str(self) -> str:
        return f"{self.step_hours:03d}"

    @property
    def filename(self) -> str:
        return f"icon_{self.cycle_str}_{self.step_str}.grib2"

    def single_level_url(self, var_dir: str, var_name: str) -> str:
        return (
            f"{BASE_URL}/{self.cycle.hour:02d}/{var_dir}/"
            f"icon_global_icosahedral_single-level"
            f"_{self.cycle_str}_{self.step_str}_{var_name}.grib2.bz2"
        )

    def pressure_level_url(self, var_dir: str, var_name: str, level: int) -> str:
        return (
            f"{BASE_URL}/{self.cycle.hour:02d}/{var_dir}/"
            f"icon_global_icosahedral_pressure-level"
            f"_{self.cycle_str}_{self.step_str}_{level}_{var_name}.grib2.bz2"
        )

    def model_level_url(self, var_dir: str, var_name: str, level: int) -> str:
        return (
            f"{BASE_URL}/{self.cycle.hour:02d}/{var_dir}/"
            f"icon_global_icosahedral_model-level"
            f"_{self.cycle_str}_{self.step_str}_{level}_{var_name}.grib2.bz2"
        )


def parse_cycle(cycle_str: str) -> datetime:
    try:
        return datetime.strptime(cycle_str, "%Y%m%d%H")
    except ValueError as exc:
        raise ValueError("cycle must be in YYYYMMDDHH format") from exc


def default_output_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "raster_data" / "icon"


def iter_steps(
    explicit: Optional[Iterable[int]],
    max_step: int | None,
    interval: int | None,
) -> list[int]:
    if explicit:
        steps = sorted({int(s) for s in explicit})
    else:
        if max_step is None and interval is None:
            return DEFAULT_STEPS.copy()
        if max_step is None:
            max_step = 120
        if interval is None:
            interval = 3
        if max_step < 0:
            raise ValueError("max-step-hours must be >= 0")
        if interval <= 0:
            raise ValueError("step-interval-hours must be > 0")
        steps = list(range(0, max_step + 1, interval))
    return steps


def discover_model_levels(cycle_hour: int, var_dir: str, timeout: float) -> list[int]:
    url = f"{BASE_URL}/{cycle_hour:02d}/{var_dir}/"
    request = Request(url, headers={"User-Agent": "icon-forecast-download"})
    import re

    levels: set[int] = set()
    try:
        with urlopen(request, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        pattern = re.compile(
            rf'href="icon_global_icosahedral_model-level_\d+\d+_\d+_(\d+)_[A-Z][A-Z0-9_]*\.grib2\.bz2"'
        )
        for match in pattern.finditer(html):
            levels.add(int(match.group(1)))
    except Exception:
        pass
    return sorted(levels)


def discover_available_pressure_levels(
    cycle_hour: int, var_dir: str, timeout: float
) -> list[int]:
    url = f"{BASE_URL}/{cycle_hour:02d}/{var_dir}/"
    request = Request(url, headers={"User-Agent": "icon-forecast-download"})
    import re

    levels: set[int] = set()
    try:
        with urlopen(request, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        pattern = re.compile(
            rf'href="icon_global_icosahedral_pressure-level_\d+\d+_\d+_(\d+)_[A-Z][A-Z0-9_]*\.grib2\.bz2"'
        )
        for match in pattern.finditer(html):
            levels.add(int(match.group(1)))
    except Exception:
        pass
    return sorted(levels)


def _get_connection(timeout: float) -> http.client.HTTPSConnection:
    if not hasattr(_tls, "conn"):
        _tls.conn = http.client.HTTPSConnection("opendata.dwd.de", timeout=timeout)
    return _tls.conn


def _close_thread_connection() -> None:
    try:
        _tls.conn.close()
    except Exception:
        pass
    del _tls.conn


def _download_bz2(url: str, dest: Path, timeout: float) -> bool:
    parsed = urlparse(url)
    path = parsed.path
    if parsed.query:
        path += "?" + parsed.query

    for attempt in range(3):
        try:
            conn = _get_connection(timeout)
            conn.request(
                "GET", path,
                headers={"User-Agent": "icon-forecast-download", "Connection": "keep-alive"},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                resp.read()
                return False
            with open(dest, "wb") as f:
                shutil.copyfileobj(resp, f)
            return True
        except (http.client.HTTPException, OSError, ConnectionError):
            try:
                _tls.conn.close()
            except Exception:
                pass
            del _tls.conn
            if attempt == 2:
                return False
            time.sleep(0.5)
    return False


def _decompress_bz2_to_grib(bz2_src: Path, grib_dest: Path) -> Path | None:
    try:
        with bz2.open(str(bz2_src), "rb") as compressed:
            with open(grib_dest, "wb") as out:
                shutil.copyfileobj(compressed, out)
        return grib_dest
    except Exception:
        return None


def _build_step_urls(
    req: IconRequest,
    out_path: Path,
    pressure_levels: tuple[int, ...],
    skip_pressure: bool,
    skip_single: bool,
    model_levels: Optional[list[int]],
) -> list[tuple[str, Path]]:
    """Return list of (url, bz2_dest_path) for every file needed by this step."""
    urls: list[tuple[str, Path]] = []
    base_tmp = out_path.parent / f".tmp_icon_{req.cycle_str}_{req.step_str}"

    if not skip_single:
        for var_dir, var_name in SINGLE_LEVEL_VARS:
            url = req.single_level_url(var_dir, var_name)
            dest = base_tmp / f"{var_dir}.grib2.bz2"
            urls.append((url, dest))

    if not skip_pressure:
        for var_dir, var_name in PRESSURE_LEVEL_VARS:
            for level in pressure_levels:
                url = req.pressure_level_url(var_dir, var_name, level)
                dest = base_tmp / f"{var_dir}_{level}.grib2.bz2"
                urls.append((url, dest))

    if model_levels:
        for var_dir, var_name in MODEL_LEVEL_VARS:
            for level in model_levels:
                url = req.model_level_url(var_dir, var_name, level)
                dest = base_tmp / f"ml_{var_dir}_{level}.grib2.bz2"
                urls.append((url, dest))

    return urls


def download_step(
    *,
    req: IconRequest,
    out_path: Path,
    overwrite: bool,
    timeout: float,
    pressure_levels: tuple[int, ...],
    skip_pressure: bool,
    skip_single: bool,
    model_levels: Optional[list[int]],
    workers: int,
) -> bool:
    if out_path.exists() and not overwrite:
        print(f"Exists, skipping: {out_path}")
        return True

    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged_tmp = out_path.with_suffix(out_path.suffix + ".part")
    if merged_tmp.exists():
        merged_tmp.unlink()

    base_tmp = out_path.parent / f".tmp_icon_{req.cycle_str}_{req.step_str}"
    base_tmp.mkdir(parents=True, exist_ok=True)

    urls = _build_step_urls(req, out_path, pressure_levels, skip_pressure, skip_single, model_levels)
    if not urls:
        raise NotReadyError("No files to download for this step")

    success = False
    downloaded_bz2: list[Path] = []
    grib_files: list[Path] = []
    try:
        # ── phase 1: parallel download of all .bz2 files ──
        def _dl(args: tuple[str, Path]) -> bool:
            url, dest = args
            return _download_bz2(url, dest, timeout)

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_dl, urls))

        for (_, dest), ok in zip(urls, results):
            if ok:
                downloaded_bz2.append(dest)

        if not downloaded_bz2:
            raise NotReadyError("No files downloaded for this step")

        # ── phase 2: parallel decompression of all .bz2 → .grib2 ──
        decompress_tasks: list[tuple[Path, Path]] = []
        for bz2_path in downloaded_bz2:
            grib_path = bz2_path.with_suffix("")
            decompress_tasks.append((bz2_path, grib_path))

        def _dc(args: tuple[Path, Path]) -> Path | None:
            bz2_src, grib_dest = args
            return _decompress_bz2_to_grib(bz2_src, grib_dest)

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(_dc, decompress_tasks):
                if result is not None:
                    grib_files.append(result)

        if not grib_files:
            raise NotReadyError("Decompression failed for all files")

        # ── phase 3: concatenate all .grib2 files ──
        with open(merged_tmp, "wb") as merged:
            for grib_path in grib_files:
                with open(grib_path, "rb") as src:
                    shutil.copyfileobj(src, merged)

        if merged_tmp.stat().st_size == 0:
            raise NotReadyError("Merged file is empty")

        merged_tmp.replace(out_path)
        print(f"Saved: {out_path}  ({len(grib_files)} records)")
        success = True
        return True

    except NotReadyError:
        raise
    except Exception as exc:
        print(f"Failed step {req.step_str}: {exc}", file=sys.stderr)
        return False
    finally:
        for bz2_path in downloaded_bz2:
            bz2_path.unlink(missing_ok=True)
        for grib_path in grib_files:
            grib_path.unlink(missing_ok=True)
        if not success:
            merged_tmp.unlink(missing_ok=True)
        shutil.rmtree(base_tmp, ignore_errors=True)


def wait_for_step(
    *,
    req: IconRequest,
    out_path: Path,
    overwrite: bool,
    timeout: float,
    wait_interval: float,
    max_wait: float,
    wait_enabled: bool,
    pressure_levels: tuple[int, ...],
    skip_pressure: bool,
    skip_single: bool,
    model_levels: Optional[list[int]],
    workers: int,
) -> bool:
    start = time.monotonic()
    attempts = 0
    while True:
        attempts += 1
        try:
            return download_step(
                req=req,
                out_path=out_path,
                overwrite=overwrite,
                timeout=timeout,
                pressure_levels=pressure_levels,
                skip_pressure=skip_pressure,
                skip_single=skip_single,
                model_levels=model_levels,
                workers=workers,
            )
        except NotReadyError as exc:
            if not wait_enabled:
                print(f"Not ready for step {req.step_str}: {exc}", file=sys.stderr)
                return False
            elapsed = time.monotonic() - start
            if elapsed >= max_wait:
                print(
                    f"Timed out waiting for step {req.step_str} after {elapsed:.0f}s "
                    f"({attempts} attempts): {exc}",
                    file=sys.stderr,
                )
                return False
            print(
                f"Waiting for step {req.step_str} (attempt {attempts}): {exc}",
                file=sys.stderr,
            )
            time.sleep(wait_interval)
        except (HTTPError, URLError) as exc:
            msg = str(exc)
            not_ready_markers = ("403", "404", "500", "502", "503", "504")
            if any(marker in msg for marker in not_ready_markers):
                if not wait_enabled:
                    print(f"Not ready for step {req.step_str}: {exc}", file=sys.stderr)
                    return False
                elapsed = time.monotonic() - start
                if elapsed >= max_wait:
                    print(
                        f"Timed out waiting for step {req.step_str} after {elapsed:.0f}s: {exc}",
                        file=sys.stderr,
                    )
                    return False
                print(f"Waiting for step {req.step_str} (attempt {attempts}): {exc}", file=sys.stderr)
                time.sleep(wait_interval)
                continue
            print(f"Failed step {req.step_str}: {exc}", file=sys.stderr)
            return False
        except Exception as exc:
            print(f"Failed step {req.step_str}: {exc}", file=sys.stderr)
            return False


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cycle", required=True, help="UTC cycle in YYYYMMDDHH format")
    p.add_argument(
        "--output-root",
        default=str(default_output_root()),
        help="Root output directory (default: data/raster_data/icon)",
    )
    p.add_argument("--overwrite", action="store_true")
    p.add_argument(
        "--steps", type=int, nargs="+", help="Explicit step hours to download"
    )
    p.add_argument("--max-step-hours", type=int, default=None)
    p.add_argument("--step-interval-hours", type=int, default=None)
    p.add_argument("--timeout", type=float, default=120.0)
    p.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Maximum number of parallel download threads (default: {DEFAULT_WORKERS})",
    )

    p.add_argument(
        "--pressure-levels",
        type=int,
        nargs="+",
        default=list(DEFAULT_PRESSURE_LEVELS),
        help="Pressure levels (hPa) for pressure-level variables",
    )
    p.add_argument(
        "--skip-single",
        action="store_true",
        help="Skip single-level (surface) variables",
    )
    p.add_argument(
        "--skip-pressure",
        action="store_true",
        help="Skip pressure-level variables",
    )
    p.add_argument(
        "--model-levels",
        dest="model_levels_flag",
        action="store_true",
        help="Download model-level (native) variables (T, U, V, W on all model levels)",
    )
    p.add_argument(
        "--model-level-list",
        type=int,
        nargs="+",
        help="Specific model levels to download (requires --model-levels)",
    )
    p.add_argument(
        "--auto-discover-levels",
        action="store_true",
        help="Fetch directory listing to discover available pressure/model levels",
    )

    wait_group = p.add_mutually_exclusive_group()
    wait_group.add_argument(
        "--wait",
        dest="wait_enabled",
        action="store_true",
        help="Wait for steps to be published (default)",
    )
    wait_group.add_argument(
        "--no-wait",
        dest="wait_enabled",
        action="store_false",
        help="Do not wait for steps to be published",
    )
    p.set_defaults(wait_enabled=True)
    p.add_argument(
        "--wait-interval-seconds",
        type=float,
        default=DEFAULT_WAIT_INTERVAL_SECONDS,
        help="Seconds between availability checks (default: 60)",
    )
    p.add_argument(
        "--max-wait-seconds",
        type=float,
        default=DEFAULT_MAX_WAIT_SECONDS,
        help="Maximum seconds to wait per step (default: 7200)",
    )
    p.add_argument(
        "--step-delay-seconds",
        type=float,
        default=1.0,
        help="Seconds to wait between downloading successive steps (default: 1)",
    )
    p.add_argument(
        "--keep-bz2",
        action="store_true",
        help="Keep .bz2 files instead of decompressing and concatenating",
    )

    args = p.parse_args(argv)

    try:
        cycle = parse_cycle(args.cycle)
    except ValueError as exc:
        print(f"Argument error: {exc}", file=sys.stderr)
        return 2

    try:
        steps = iter_steps(args.steps, args.max_step_hours, args.step_interval_hours)
    except ValueError as exc:
        print(f"Argument error: {exc}", file=sys.stderr)
        return 2

    pressure_levels = tuple(sorted(set(args.pressure_levels)))

    model_levels: Optional[list[int]] = None
    if args.model_levels_flag:
        if args.model_level_list:
            model_levels = sorted(set(args.model_level_list))
        elif args.auto_discover_levels:
            print("Discovering model levels from directory listing ...")
            model_levels = discover_model_levels(cycle.hour, "t", args.timeout)
            if not model_levels:
                print("Warning: could not discover model levels, using defaults", file=sys.stderr)
                model_levels = list(range(1, 121))
            print(f"  Found {len(model_levels)} model levels: {model_levels[0]}..{model_levels[-1]}")
        else:
            model_levels = list(range(1, 121))

    if args.auto_discover_levels and not args.model_levels_flag:
        print("Discovering available pressure levels ...")
        available = discover_available_pressure_levels(cycle.hour, "t", args.timeout)
        if available:
            requested = set(pressure_levels)
            available_set = set(available)
            pressure_levels = tuple(sorted(requested & available_set))
            missing = requested - available_set
            if missing:
                print(
                    f"  Skipping unavailable pressure levels: {sorted(missing)}",
                    file=sys.stderr,
                )
            print(
                f"  Using {len(pressure_levels)} pressure levels: {pressure_levels}"
            )

    output_root = Path(args.output_root).expanduser().resolve()
    cycle_root = output_root / cycle.strftime("%H")

    failures = 0
    for step in steps:
        req = IconRequest(cycle=cycle, step_hours=step)
        out_path = cycle_root / req.filename
        ok = wait_for_step(
            req=req,
            out_path=out_path,
            overwrite=args.overwrite,
            timeout=args.timeout,
            wait_interval=args.wait_interval_seconds,
            max_wait=args.max_wait_seconds,
            wait_enabled=args.wait_enabled,
            pressure_levels=pressure_levels,
            skip_pressure=args.skip_pressure,
            skip_single=args.skip_single,
            model_levels=model_levels,
            workers=args.workers,
        )
        if not ok:
            failures += 1
        if args.step_delay_seconds > 0 and step != steps[-1]:
            time.sleep(args.step_delay_seconds)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
