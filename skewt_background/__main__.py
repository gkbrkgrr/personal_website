"""CLI entry point for generating Skew-T background JSON.

Usage:
    python -m skewt_background [--tmin -50] [--tmax 50] [--pmin 100] [--pmax 1050] [--rotation 30] [--output background.json]
    generate-skewt-background [same options]
"""

import argparse
import logging
import sys

from .generator import BackgroundGenerator


def main():
    parser = argparse.ArgumentParser(
        description="Generate a Skew-T background JSON file with normalized coordinates."
    )
    parser.add_argument(
        "--tmin", type=float, default=-50, help="Minimum temperature (C), default: -50"
    )
    parser.add_argument(
        "--tmax", type=float, default=50, help="Maximum temperature (C), default: 50"
    )
    parser.add_argument(
        "--pmin",
        type=float,
        default=100,
        help="Minimum pressure (hPa), default: 100",
    )
    parser.add_argument(
        "--pmax",
        type=float,
        default=1050,
        help="Maximum pressure (hPa), default: 1050",
    )
    parser.add_argument(
        "--rotation",
        type=float,
        default=30,
        help="Skew angle in degrees, default: 30",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="background.json",
        help="Output file path, default: background.json",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(message)s",
    )

    generator = BackgroundGenerator(
        tmin=args.tmin,
        tmax=args.tmax,
        pmin=args.pmin,
        pmax=args.pmax,
        rotation=args.rotation,
    )

    generator.write(args.output)
    print(f"Generated: {args.output}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
