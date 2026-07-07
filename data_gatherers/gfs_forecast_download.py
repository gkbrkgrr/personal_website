#!/usr/bin/env python3
"""
Download GFS GRIB2 files from NOAA NOMADS (filter_gfs_0p25.pl).

Forecast subset:
- Temperature: 2m, 850mb, 700mb
- Dew point: 2m
- Relative humidity: 700mb
- U/V wind: 10m, 850, 700, 500, 300, 250, 200mb
- Absolute vorticity: 850mb, 700mb, 500mb
- MSLP
- 500mb geopotential height
- Accumulated total precipitation

Files are saved as:
  gfs_<yyyymmddhh>_f<fff>.grib2
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
DEFAULT_WAIT_INTERVAL_SECONDS = 60.0
DEFAULT_MAX_WAIT_SECONDS = 7200.0
FORECAST_LEVELS = (
    "2_m_above_ground",
    "10_m_above_ground",
    "surface",
    "mean_sea_level",
    "1000_mb",
    "925_mb",
    "850_mb",
    "700_mb",
    "500_mb",
    "300_mb",
    "250_mb",
    "200_mb",
)
FORECAST_VARIABLES = ("TMP", "DPT", "RH", "UGRD", "VGRD", "ABSV", "PRMSL", "HGT", "APCP", "CAPE")
DEFAULT_STEPS = list(range(0, 121))


class NotReadyError(RuntimeError):
    pass


@dataclass(frozen=True)
class GFSRequest:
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
        return f"gfs_{self.cycle_str}_f{self.step_str}.grib2"

    @property
    def nomads_file(self) -> str:
        return f"gfs.t{self.cycle.hour:02d}z.pgrb2.0p25.f{self.step_str}"

    @property
    def nomads_dir(self) -> str:
        return f"/gfs.{self.cycle.strftime('%Y%m%d')}/{self.cycle.hour:02d}/atmos"


def parse_cycle(cycle_str: str) -> datetime:
    try:
        return datetime.strptime(cycle_str, "%Y%m%d%H")
    except ValueError as exc:
        raise ValueError("cycle must be in YYYYMMDDHH format") from exc


def default_output_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "raster_data" / "gfs"


def parse_area(area: Optional[str]) -> Optional[tuple[float, float, float, float]]:
    if not area:
        return None
    parts = area.replace("/", ",").split(",")
    if len(parts) != 4:
        raise ValueError("area must be N/W/S/E (use commas or slashes)")
    top, left, bottom, right = (float(p.strip()) for p in parts)
    if top < bottom:
        raise ValueError("area north must be >= south")
    if left > right:
        raise ValueError("area west must be <= east")
    return top, left, bottom, right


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
            max_step = 240
        if interval is None:
            interval = 3
        if max_step < 0:
            raise ValueError("max-step-hours must be >= 0")
        if interval <= 0:
            raise ValueError("step-interval-hours must be > 0")
        steps = list(range(0, max_step + 1, interval))
    return steps


def build_url(
    req: GFSRequest,
    area: tuple[float, float, float, float] | None = None,
    *,
    no_subset: bool = False,
    all_vars: bool = False,
) -> str:
    params: dict[str, str] = {
        "file": req.nomads_file,
        "dir": req.nomads_dir,
    }
    if not no_subset and area is not None:
        top, left, bottom, right = area
        params["subregion"] = ""
        params["leftlon"] = f"{left:.2f}"
        params["rightlon"] = f"{right:.2f}"
        params["toplat"] = f"{top:.2f}"
        params["bottomlat"] = f"{bottom:.2f}"
    if not all_vars:
        for level in FORECAST_LEVELS:
            params[f"lev_{level}"] = "on"
        for var in FORECAST_VARIABLES:
            params[f"var_{var}"] = "on"
    return f"{BASE_URL}?{urlencode(params)}"


def filter_apcp_0t(file_path: Path) -> None:
    """Remove interval APCP records, keeping only 0-to-t accumulations."""
    filtered = file_path.with_name(file_path.name.replace(".grib2", "_filtered.grib2"))

    subprocess.run(
        ["wgrib2", str(file_path), "-not", ":APCP:", "-grib", str(filtered)],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["wgrib2", str(file_path), "-match", ":APCP:surface:0-", "-append",
         "-grib", str(filtered)],
        check=True, capture_output=True,
    )

    file_path.unlink()
    filtered.replace(file_path)


def download_step(
    *,
    req: GFSRequest,
    out_path: Path,
    area: tuple[float, float, float, float] | None = None,
    overwrite: bool,
    timeout: float,
    no_subset: bool = False,
    all_vars: bool = False,
    filter_apcp: bool = False,
) -> None:
    if out_path.exists() and not overwrite:
        print(f"Exists, skipping: {out_path}")
        return

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".part")
    url = build_url(req, area, no_subset=no_subset, all_vars=all_vars)

    if tmp_path.exists():
        tmp_path.unlink()

    request = Request(url, headers={"User-Agent": "gfs-forecast-download"})
    try:
        with urlopen(request, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            if status != 200:
                raise RuntimeError(f"HTTP {status} for {url}")
            with open(tmp_path, "wb") as f:
                shutil.copyfileobj(resp, f)
        if tmp_path.stat().st_size == 0:
            raise NotReadyError("Downloaded file is empty")
        tmp_path.replace(out_path)
        if filter_apcp:
            filter_apcp_0t(out_path)
        print(f"Saved: {out_path}")
    except HTTPError as exc:
        if exc.code in {403, 404, 500, 502, 503, 504}:
            raise NotReadyError(f"HTTP {exc.code} for {url}") from exc
        raise
    except URLError as exc:
        raise NotReadyError(f"Network error for {url}: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


def wait_for_step(
    *,
    req: GFSRequest,
    out_path: Path,
    area: tuple[float, float, float, float] | None = None,
    overwrite: bool,
    timeout: float,
    wait_interval: float,
    max_wait: float,
    wait_enabled: bool,
    no_subset: bool = False,
    all_vars: bool = False,
    filter_apcp: bool = False,
) -> bool:
    start = time.monotonic()
    attempts = 0
    while True:
        attempts += 1
        try:
            download_step(
                req=req,
                out_path=out_path,
                area=area,
                overwrite=overwrite,
                timeout=timeout,
                no_subset=no_subset,
                all_vars=all_vars,
                filter_apcp=filter_apcp,
            )
            return True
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
        except (HTTPError, URLError, RuntimeError) as exc:
            print(f"Failed step {req.step_str}: {exc}", file=sys.stderr)
            return False
        except Exception as exc:
            print(f"Failed step {req.step_str}: {exc}", file=sys.stderr)
            return False


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--cycle", required=True, help="UTC cycle in YYYYMMDDHH format")
    p.add_argument(
        "--output-root",
        default=str(default_output_root()),
        help="Root output directory (default: data/raster_data/gfs)",
    )
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--steps", type=int, nargs="+", help="Explicit step hours to download")
    p.add_argument("--max-step-hours", type=int, default=None)
    p.add_argument("--step-interval-hours", type=int, default=None)
    p.add_argument(
        "--area",
        help=(
            "Subset area as N/W/S/E (commas or slashes). "
            "Example: 60/10/30/40. Default: no subset (full global grid)."
        ),
    )
    p.add_argument(
        "--no-subset",
        action="store_true",
        help="Download full global grid without spatial subsetting (default when --area is not given).",
    )
    p.add_argument(
        "--all-vars",
        action="store_true",
        help="Download all available variables and levels instead of the predefined subset.",
    )
    p.add_argument(
        "--no-filter-apcp-0t",
        dest="filter_apcp_0t",
        action="store_false",
        default=True,
        help="Keep interval APCP records alongside 0-to-t accumulations.",
    )
    p.add_argument("--timeout", type=float, default=120.0)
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

    args = p.parse_args(argv)

    try:
        cycle = parse_cycle(args.cycle)
    except ValueError as exc:
        print(f"Argument error: {exc}", file=sys.stderr)
        return 2

    area: tuple[float, float, float, float] | None = None
    if args.area:
        try:
            area = parse_area(args.area)
        except ValueError as exc:
            print(f"Argument error: {exc}", file=sys.stderr)
            return 2

    no_subset = args.no_subset or area is None

    try:
        steps = iter_steps(args.steps, args.max_step_hours, args.step_interval_hours)
    except ValueError as exc:
        print(f"Argument error: {exc}", file=sys.stderr)
        return 2

    output_root = Path(args.output_root).expanduser().resolve()
    cycle_root = output_root / cycle.strftime("%H")

    for step in steps:
        req = GFSRequest(cycle=cycle, step_hours=step)
        out_path = cycle_root / req.filename
        ok = wait_for_step(
            req=req,
            out_path=out_path,
            area=area,
            overwrite=args.overwrite,
            timeout=args.timeout,
            wait_interval=args.wait_interval_seconds,
            max_wait=args.max_wait_seconds,
            wait_enabled=args.wait_enabled,
            no_subset=no_subset,
            all_vars=args.all_vars,
            filter_apcp=args.filter_apcp_0t,
        )
        if not ok:
            print(f"Failed step {step:03d}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
