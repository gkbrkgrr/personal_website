#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/home/gkbrkgrr/Desktop/personal_website"
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"
CYCLE="$(date -u +%Y%m%d)00"
WORKDIR="/tmp/ecmwf_update_$CYCLE"
RAW_DIR="$WORKDIR/raw"
PREPROC_DIR="$WORKDIR/preprocessed"
CYCLE_HOUR="${CYCLE:8:2}"
LOG_TAG="[$(date -u '+%Y-%m-%d %H:%M:%S')]"

LOCKFILE="$WORKDIR.lock"
exec 200>"$LOCKFILE"
flock -n 200 || { echo "$LOG_TAG Already running, exiting."; exit 0; }

if [ -f "$PROJECT_DIR/data/preprocessed/ecmwf-hres/$CYCLE_HOUR/t2m.json" ]; then
    EXISTING_CYCLE=$("$VENV_PYTHON" -c "
import json
d = json.load(open('$PROJECT_DIR/data/preprocessed/ecmwf-hres/$CYCLE_HOUR/t2m.json'))
print(d.get('cycle', ''))
" 2>/dev/null || echo "")
    if [ "$EXISTING_CYCLE" = "$CYCLE" ]; then
        echo "$LOG_TAG Cycle $CYCLE already processed, skipping."
        exit 0
    fi
fi

echo "$LOG_TAG Starting update for cycle $CYCLE"

rm -rf "$WORKDIR"
mkdir -p "$RAW_DIR" "$PREPROC_DIR"

echo "$LOG_TAG Downloading..."
"$VENV_PYTHON" "$PROJECT_DIR/data_gatherers/ecmwf_forecast_download.py" \
    --cycle "$CYCLE" \
    --model ecmwf-hres \
    --output-root "$RAW_DIR" \
    --max-step-hours 120 \
    --wait

echo "$LOG_TAG Preprocessing..."
"$VENV_PYTHON" "$PROJECT_DIR/data_handlers/preprocess_ecmwf.py" \
    --cycle "$CYCLE" \
    --model ecmwf-hres \
    --grib-dir "$RAW_DIR" \
    --output-dir "$PREPROC_DIR" \
    --steps 0 120

EXPECTED_VARS=(t2m d2m rh700 tmp850 tmp700 tmp500 tmp300 tmp200 prmsl
               hgt500 hgt850 hgt700 hgt300 hgt200 tp rvort850 rvort700
               rvort500 thickness cape wind10m wind850 wind700 wind500 wind300 wind200)
FAILED=0
for var in "${EXPECTED_VARS[@]}"; do
    if [ ! -f "$PREPROC_DIR/ecmwf-hres/$CYCLE_HOUR/$var.dat" ] || \
       [ ! -f "$PREPROC_DIR/ecmwf-hres/$CYCLE_HOUR/$var.json" ]; then
        echo "$LOG_TAG MISSING: $var"
        FAILED=1
    fi
done
if [ "$FAILED" -eq 1 ]; then
    echo "$LOG_TAG Validation failed, not swapping."
    rm -rf "$WORKDIR"
    exit 1
fi

echo "$LOG_TAG Swapping data..."
rm -rf "$PROJECT_DIR/data/raster_data/ecmwf-hres/$CYCLE_HOUR" \
       "$PROJECT_DIR/data/preprocessed/ecmwf-hres/$CYCLE_HOUR"
mkdir -p "$PROJECT_DIR/data/raster_data/ecmwf-hres" \
          "$PROJECT_DIR/data/preprocessed/ecmwf-hres"
mv "$RAW_DIR/ecmwf-hres/$CYCLE_HOUR" "$PROJECT_DIR/data/raster_data/ecmwf-hres/"
mv "$PREPROC_DIR/ecmwf-hres/$CYCLE_HOUR" "$PROJECT_DIR/data/preprocessed/ecmwf-hres/"

echo "$LOG_TAG Clearing tile cache..."
curl -s -X POST http://localhost:8000/admin/clear-cache > /dev/null || true

rm -rf "$WORKDIR"
echo "$LOG_TAG Done."
