# skewt_background

Generate a static Skew-T Log-P diagram background as normalized JSON for browser-based SVG rendering.

## Architecture

```
Python (offline, MetPy + Matplotlib)
    ↓
background.json  (generated once)
    ↓
Browser           (D3.js SVG renderer, zero meteorology logic)
```

All geometry is pre-computed and normalized to `x ∈ [0,1], y ∈ [0,1]`. The browser renderer only needs:

```javascript
const px = x * width;
const py = y * height;
```

No meteorological equations, projection mathematics, or adiabat calculations exist in the browser.

## Installation

```bash
pip install -e .
```

Or run directly from the project directory:

```bash
pip install matplotlib metpy numpy
```

## Usage

### Python API

```python
from skewt_background import BackgroundGenerator

generator = BackgroundGenerator(
    tmin=-50,       # Minimum temperature (°C)
    tmax=50,        # Maximum temperature (°C)
    pmin=100,       # Minimum pressure (hPa)
    pmax=1050,      # Maximum pressure (hPa)
    rotation=30,    # Skew angle (degrees)
)

generator.write("background.json")
```

### CLI

```bash
python -m skewt_background -o background.json
python -m skewt_background --tmin -40 --tmax 40 --rotation 30 --output my_skewt.json
```

## JSON Schema

```
{
  "metadata": {
    "generator": "skewt_background",
    "version": "1.0.0",
    "date_generated": "...",
    "tmin": -50, "tmax": 50,
    "pmin": 100, "pmax": 1050,
    "rotation": 30
  },
  "grid": {
    "isobars": {
      "major": { "style": {...}, "paths": [{"level": 1000, "coords": [[x,y],...]}] },
      "minor": { ... }
    },
    "isotherms": {
      "major": { ... },
      "minor": { ... }
    }
  },
  "adiabats": {
    "dry": { "style": {...}, "paths": [{"ref_temperature": 20, "coords": [[x,y],...]}] },
    "moist": { ... }
  },
  "mixing_ratio": {
    "style": {...},
    "paths": [{"value": 1.0, "coords": [[x,y],...]}]
  },
  "border": {
    "style": {...},
    "coords": [[0,0], [1,0], [1,1], [0,1]]
  },
  "labels": {
    "pressure": [{"value": 1000, "unit": "hPa", "x": 0.0, "y": 0.02, "rotation": 0}],
    "temperature": [{"value": 20, "unit": "°C", "x": 0.7, "y": 0.0, "rotation": 64.6}],
    "dry_adiabat": [{"value": 20, "unit": "°C", "x": 0.74, "y": 0.0, "rotation": 139.7}],
    "moist_adiabat": [...],
    "mixing_ratio": [{"value": 10, "unit": "g/kg", "x": 0.64, "y": 0.0, "rotation": 78.0}]
  }
}
```

### Coordinate Convention

- `(0, 0)` = bottom-left of the visible diagram area
- `(1, 0)` = bottom-right
- `(1, 1)` = top-right
- `(0, 1)` = top-left

All coordinates rounded to 5 decimal places.

### Generated Elements

| Element | Count (defaults) | Description |
|---------|------------------|-------------|
| Major isobars | 11 | 100, 150, 200, 250, 300, 400, 500, 600, 700, 850, 925 hPa |
| Minor isobars | 27 | 25 hPa spacing |
| Major isotherms | 10 | Every 10°C |
| Minor isotherms | 40 | Every 2°C |
| Dry adiabats | 9 | Reference temperatures -30 to 50°C at 1000 hPa |
| Moist adiabats | 9 | Same reference temperatures |
| Mixing ratio lines | 12 | 0.1, 0.2, 0.5, 1, 2, 3, 5, 8, 10, 15, 20, 30 g/kg |
| Border | 1 | Unit square polygon |

## How It Works

1. **`transforms.py`** creates a headless Matplotlib figure with a MetPy `SkewT` axes
2. The axes transform pipeline (`transData`) maps `(T, P)` data coordinates to display pixels
3. Display coordinates are normalized to `[0, 1]` using the axes bounding box
4. **`curves.py`** computes adiabats and mixing ratio lines using MetPy's `calc` module
5. **`grid.py`** generates isobars and isotherms
6. All geometry is clipped to the unit square → only visible portions stored
7. **`labels.py`** computes label positions and tangent rotation angles
8. **`generator.py`** orchestrates the pipeline and assembles the JSON

The browser receives only pre-computed normalized coordinates — no MetPy, no Matplotlib, no thermodynamics.

## Dependencies

- Python ≥ 3.11
- matplotlib ≥ 3.11
- metpy ≥ 1.5
- numpy ≥ 1.26

## Package Structure

```
skewt_background/
    __init__.py        # Public API: BackgroundGenerator
    pyproject.toml     # Package metadata
    generator.py       # BackgroundGenerator — orchestrates full pipeline
    transforms.py      # Matplotlib/MetPy transform extraction & normalization
    curves.py          # Dry adiabats, moist adiabats, mixing ratio (MetPy calc)
    grid.py            # Isobar and isotherm line generation
    labels.py          # Label position & rotation metadata
    border.py          # Diagram border polygon
    schema.py          # JSON serialization helpers
    styles.py          # Line and label style defaults
    defaults.py        # Configurable constants
    __main__.py        # CLI entry point
```
