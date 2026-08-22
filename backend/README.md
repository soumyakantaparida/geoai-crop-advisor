# Backend — GeoAI Crop Advisor API

FastAPI service that powers the crop advisory pipeline: village/district
data, AOI analysis, trend diagnostics, weighted recommendation scoring, and
narrative synthesis.

## Setup

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Generate the village GeoJSON data (one-time, or whenever you update the
source file — see repo root README for where to get it):

```bash
python ../scripts/convert_villages.py \
  --source /path/to/vb_soi_rj.GeoJSON \
  --outdir ../data/villages
```

Run the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000/docs` for interactive Swagger docs.

## Data modes

Controlled by the `DATA_MODE` environment variable:

- **`DATA_MODE=demo`** (default) — uses `app/data_sources/offline_climatology.py`,
  a deterministic, seeded synthetic generator based on Rajasthan
  agro-climatic zone normals. No network access or credentials required.
  This is what lets the whole app run end-to-end out of the box, including
  in CI.
- **`DATA_MODE=live`** — calls the real data sources:
  - IMD gridded rainfall/temperature via [IMDLIB](https://imdlib.readthedocs.io/)
  - Sentinel-2 / Landsat via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/) STAC API
  
  If a live call fails (network, rate limit, etc.) the API logs a warning
  and falls back to the offline generator rather than failing the request —
  see `_fetch_series()` in `app/main.py`.

```bash
DATA_MODE=live uvicorn app.main:app --port 8000
```

## Optional: LLM narrative synthesis

Set `ANTHROPIC_API_KEY` to have the final explanation written by Claude
instead of the deterministic template in `app/recommendation/narrative.py`.
Without a key, the template fallback runs — the app is fully functional
either way, just less fluent in its explanation text.

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | data mode + liveness check |
| GET | `/api/districts` | list of Rajasthan districts with village counts |
| GET | `/api/villages/{district_file}` | GeoJSON for one district's villages |
| GET | `/api/crops` | full crop reference table |
| POST | `/api/analyze` | run the full pipeline for an AOI |

### `POST /api/analyze` request body

```json
{
  "bbox": {"min_lon": 71.55, "min_lat": 25.55, "max_lon": 71.556, "max_lat": 25.556},
  "weights": {"climate_fit": 35, "trend_resilience": 25, "traditional_continuity": 15,
              "water_sustainability": 15, "yield_confidence": 10},
  "village_name": "Lookhon Ka Tala",
  "district": "Barmer",
  "is_village_selection": false,
  "start_year": 2015,
  "end_year": 2025
}
```

A hand-drawn `bbox` is capped at 1 km² server-side (`MAX_AOI_KM2` in
`app/main.py`) unless `is_village_selection` is `true`, since whole villages
are naturally larger than that.

## Project layout

```
app/
  main.py                       FastAPI app + endpoint wiring
  data_sources/
    imd_client.py                real IMD gridded rainfall/temp (IMDLIB)
    planetary_computer_client.py real Sentinel-2/Landsat STAC client (NDVI/NDMI/EVI/SAVI/LST)
    offline_climatology.py       deterministic offline fallback (demo mode)
  analytics/
    trends.py                    Mann-Kendall trend test, Sen's slope, anomaly scoring
  recommendation/
    crop_db.py                   traditional + climate-analog candidate crop reference table
    engine.py                    site characterization -> candidates -> scoring -> yield estimate
    narrative.py                 plain-language synthesis (LLM or template)
```

## Tests

There's no formal test suite yet (see repo root README's roadmap) — the
pipeline was validated end-to-end via `fastapi.testclient.TestClient`
during development. Contributions adding `pytest` coverage for
`analytics/trends.py` and `recommendation/engine.py` are very welcome; those
are the two modules where behavior most needs pinning down with unit tests.
