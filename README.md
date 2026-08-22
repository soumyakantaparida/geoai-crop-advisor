# GeoAI Crop Advisor — Rajasthan

A GeoAI decision-support tool for farmers considering a crop switch. You
draw a plot (or pick a village) on a web map, and it analyzes 10 years of
rainfall, temperature, and satellite vegetation/moisture trends for that
exact spot to recommend whether to stick with the traditional crop or
switch to a better-suited alternative — cash crop or otherwise — with the
reasoning shown, not just a score.

<p align="center"><i>Draw a box (≤1 km²) or click a village → 10-year climate & satellite trend analysis → weighted crop suitability ranking → plain-language recommendation</i></p>

## Why this isn't "just a WebGIS app"

Most GIS tools stop at "here's the NDVI for your polygon." This one is
built around an explicit multi-stage reasoning pipeline:

1. **Site characterization** — 10 years of rainfall, temperature, NDVI,
   NDMI, EVI, SAVI, and land surface temperature are run through a
   Mann-Kendall trend test and Sen's slope estimator, not just averaged.
   The system knows whether a plot is *drying*, not just how much rain it
   got last year.
2. **Candidate generation** — traditional crops for the zone are always
   considered (so "keep doing what you're doing" is a genuine, scored
   option), plus a **climate-analog match** against a reference table of
   cash crops proven in similarly arid/semi-arid regions worldwide (Negev,
   Sahel, Deccan plateau, etc.) — not a hardcoded regional list.
3. **Weighted multi-criteria scoring** — climate fit, trend resilience,
   traditional continuity, water sustainability, and yield confidence, with
   user-adjustable weights so an advisor can see how the ranking shifts.
4. **Yield estimation** per candidate, with an honest confidence label.
5. **Narrative synthesis** — the structured trace above is turned into a
   plain-language explanation (Claude if `ANTHROPIC_API_KEY` is set,
   otherwise a deterministic template), so a farmer gets a reason, not a
   spreadsheet.

Every stage's output is returned by the API — you can inspect the full
decision trace, not just the final answer.

## Architecture

```
frontend/           Leaflet web map (vanilla JS, no build step)
  index.html           dual basemap (Esri satellite + OpenTopoMap), bbox draw tool, village layer, results panel
  app.js               map logic, AOI capture, weight sliders, results rendering
  style.css

backend/             FastAPI service
  app/main.py           endpoints, AOI validation, pipeline orchestration
  app/data_sources/      IMD (rainfall/temp) + Microsoft Planetary Computer (NDVI/NDMI/EVI/SAVI/LST) clients,
                          plus an offline deterministic fallback for demo/dev use
  app/analytics/         Mann-Kendall trend test, Sen's slope, anomaly scoring
  app/recommendation/    crop reference DB, scoring engine, narrative synthesis

data/villages/        Web-ready per-district GeoJSON (generated from your source file, see below)
scripts/               convert_villages.py — reprojects/simplifies/splits the raw village boundary file
```

## Getting started

### 1. Village boundary data

This repo's `data/villages/` is generated from a Survey-of-India village
boundary file for Rajasthan (`vb_soi_rj.GeoJSON`, EPSG:7755, ~45,000
villages). If you have your own copy:

```bash
python scripts/convert_villages.py --source /path/to/vb_soi_rj.GeoJSON --outdir data/villages
```

This reprojects to WGS84, prunes to the ~15 fields the app actually uses,
simplifies geometry, and splits into one file per district (a few MB each)
so the frontend lazy-loads only the district a user selects instead of a
180MB blob.

### 2. Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Runs in `DATA_MODE=demo` by default (no external credentials needed — see
`backend/README.md` for switching to `DATA_MODE=live` for real IMD /
Planetary Computer data).

### 3. Frontend

No build step — it's static HTML/JS. Serve it any way you like:

```bash
cd frontend
python -m http.server 5500
```

Then open `http://localhost:5500`. If your backend isn't on
`localhost:8000`, edit `frontend/config.js`.

## Data sources

| Parameter | Source | Access |
|---|---|---|
| Rainfall (daily, 1901–present, 0.25°) | IMD Pune gridded data | [IMDLIB](https://imdlib.readthedocs.io/) |
| Temperature (daily, 1951–present, 1°) | IMD Pune gridded data | IMDLIB |
| NDVI / NDMI / EVI / SAVI | Sentinel-2 L2A | [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/) STAC |
| Land surface temperature | Landsat Collection 2 L2 thermal band | Microsoft Planetary Computer STAC |
| Village boundaries | Survey of India | user-supplied |

All free/open. No API keys required for demo mode; `DATA_MODE=live` needs
only network access (Planetary Computer's STAC API is unauthenticated for
read access; IMDLIB pulls from IMD Pune's public gridded-data servers).

## Known limitations / roadmap

This is a working v0.1, not a finished agronomic authority. Being upfront
about what's approximate:

- **Crop reference table** (`backend/app/recommendation/crop_db.py`) uses
  reasonable agronomic ranges compiled as a starting point — it should be
  reviewed/extended with ICAR or Rajasthan Agriculture Department figures
  before this is used for real advisory decisions.
- **Yield model** is a relative NDVI-based index, not a calibrated t/ha
  figure. Wiring in historical district-level yield records (ICRISAT,
  state Agri-department) to train a real regression is the natural next
  step — the hook is `estimate_yield()` in `engine.py`.
- **Offline/demo mode** uses zone-level synthetic climatology, not real
  pixel data. It exists so the app is testable and demoable without
  network access to IMD/Planetary Computer; switch to `DATA_MODE=live` for
  real deployments.
- **No soil data yet** — SoilGrids or Bhuvan LULC integration would
  meaningfully improve suitability scoring (water-holding capacity, in
  particular) and isn't in this version.
- **No automated test suite yet** — see `backend/README.md`.
- **No auth/rate-limiting** — fine for a public demo, not for production
  traffic without adding some.

Contributions on any of the above are welcome.

## License

MIT — see `LICENSE`.
