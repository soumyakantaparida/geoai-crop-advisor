"""
main.py
-------
FastAPI app. Endpoints:

  GET  /api/districts                  -> list of Rajasthan districts (from data/villages manifest)
  GET  /api/villages/{district}        -> GeoJSON FeatureCollection for that district (lazy-loaded by the frontend)
  POST /api/analyze                    -> the full pipeline: AOI -> data fetch -> trend analysis -> recommendation -> narrative
  GET  /api/crops                      -> full crop reference table (for frontend info panels)

Run:
    uvicorn app.main:app --reload --port 8000
"""
import json
import os
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.analytics.trends import summarize_series
from app.data_sources import offline_climatology
from app.recommendation import engine
from app.recommendation.crop_db import ALL_CROPS
from app.recommendation.narrative import generate_narrative

DATA_MODE = os.environ.get("DATA_MODE", "demo")  # "demo" | "live"
VILLAGES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "villages")
MAX_AOI_KM2 = 1.0

app = FastAPI(title="GeoAI Crop Advisor API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten before production deployment
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- request/response models ----------

class BBox(BaseModel):
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float


class AnalyzeRequest(BaseModel):
    bbox: BBox
    weights: Optional[dict] = Field(
        default=None,
        description="Optional override for scoring weights: climate_fit, trend_resilience, "
                    "traditional_continuity, water_sustainability, yield_confidence",
    )
    start_year: int = 2015
    end_year: int = 2025
    village_name: Optional[str] = None
    district: Optional[str] = None
    is_village_selection: bool = False  # true when AOI = a whole selected village (not size-capped)


# ---------- helpers ----------

def _bbox_area_km2(bbox: BBox) -> float:
    """Approximate area in km2 for a small bbox using an equirectangular
    approximation (fine at this scale, avoids a heavy geodesic dependency)."""
    import math
    lat_mid = (bbox.min_lat + bbox.max_lat) / 2
    km_per_deg_lat = 111.32
    km_per_deg_lon = 111.32 * math.cos(math.radians(lat_mid))
    width_km = (bbox.max_lon - bbox.min_lon) * km_per_deg_lon
    height_km = (bbox.max_lat - bbox.min_lat) * km_per_deg_lat
    return abs(width_km * height_km)


def _fetch_series(bbox_tuple, start_year, end_year):
    if DATA_MODE == "live":
        try:
            return _fetch_series_live(bbox_tuple, start_year, end_year)
        except Exception as e:
            # Fail soft to offline data rather than 500ing the whole request -
            # a real deployment should log this, not just swallow it silently.
            print(f"[warn] live data fetch failed, falling back to offline climatology: {e}")
    return offline_climatology.generate_series(bbox_tuple, start_year, end_year)


def _fetch_series_live(bbox_tuple, start_year, end_year):
    """Wires the real IMD + Planetary Computer clients together into the
    same shape offline_climatology.generate_series() returns, so the rest
    of the pipeline is agnostic to the source."""
    from app.data_sources import imd_client, planetary_computer_client

    rainfall = imd_client.fetch_rainfall_series(bbox_tuple, start_year, end_year)
    temps = imd_client.fetch_temperature_series(bbox_tuple, start_year, end_year)
    veg = planetary_computer_client.fetch_vegetation_indices(
        bbox_tuple, f"{start_year}-01-01", f"{end_year}-12-31"
    )
    lst = planetary_computer_client.fetch_land_surface_temperature(
        bbox_tuple, f"{start_year}-01-01", f"{end_year}-12-31"
    )

    years = list(range(start_year, end_year + 1))
    # aggregate scene-level veg indices to annual peak values
    ndvi_by_year, ndmi_by_year, evi_by_year, savi_by_year = {}, {}, {}, {}
    for yr in years:
        yr_scenes = [s for s in veg if s["date"].startswith(str(yr))]
        if yr_scenes:
            ndvi_by_year[yr] = max(s["ndvi"] for s in yr_scenes)
            ndmi_by_year[yr] = max(s["ndmi"] for s in yr_scenes)
            evi_by_year[yr] = max(s["evi"] for s in yr_scenes)
            savi_by_year[yr] = max(s["savi"] for s in yr_scenes)

    lst_by_year = {}
    for yr in years:
        yr_scenes = [s for s in lst if s["date"].startswith(str(yr))]
        if yr_scenes:
            lst_by_year[yr] = sum(s["lst_celsius"] for s in yr_scenes) / len(yr_scenes)

    mean_temp_by_year = {
        yr: (temps["tmax"].get(yr, 0) + temps["tmin"].get(yr, 0)) / 2 for yr in years
        if yr in temps["tmax"] and yr in temps["tmin"]
    }

    return {
        "zone": "live",
        "years": years,
        "annual_rainfall_mm": rainfall["annual_mm"],
        "mean_temp_c": mean_temp_by_year,
        "ndvi_peak": ndvi_by_year,
        "ndmi_peak": ndmi_by_year,
        "evi_peak": evi_by_year,
        "savi_peak": savi_by_year,
        "lst_c": lst_by_year,
        "source": "live (IMD + Microsoft Planetary Computer)",
    }


def _build_trend_summaries(series):
    years = series["years"]

    def series_for(key):
        d = series[key]
        yrs = [y for y in years if y in d]
        vals = [d[y] for y in yrs]
        return yrs, vals

    out = {}
    for key, label in [
        ("annual_rainfall_mm", "rainfall"), ("mean_temp_c", "temp"),
        ("ndvi_peak", "ndvi"), ("ndmi_peak", "ndmi"),
        ("evi_peak", "evi"), ("savi_peak", "savi"), ("lst_c", "lst"),
    ]:
        yrs, vals = series_for(key)
        if len(vals) >= 3:
            out[label] = summarize_series(yrs, vals, label=label)
        else:
            out[label] = {"trend": "insufficient_data", "sen_slope_per_year": 0,
                           "current_year_anomaly_z": None}
    return out


# ---------- endpoints ----------

@app.get("/api/districts")
def list_districts():
    manifest_path = os.path.join(VILLAGES_DIR, "_manifest.json")
    if not os.path.exists(manifest_path):
        raise HTTPException(404, "Village data not generated yet. Run scripts/convert_villages.py first.")
    with open(manifest_path) as f:
        return json.load(f)


@app.get("/api/villages/{district_file}")
def get_villages(district_file: str):
    path = os.path.join(VILLAGES_DIR, district_file)
    if not os.path.exists(path):
        raise HTTPException(404, f"No village file for '{district_file}'")
    with open(path) as f:
        return json.load(f)


@app.get("/api/crops")
def list_crops():
    return ALL_CROPS


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    area_km2 = _bbox_area_km2(req.bbox)
    if not req.is_village_selection and area_km2 > MAX_AOI_KM2 * 1.05:  # small tolerance for draw imprecision
        raise HTTPException(
            400,
            f"AOI is {area_km2:.3f} km2, exceeds the {MAX_AOI_KM2} km2 limit for a hand-drawn box. "
            f"Select a whole village instead if you need a larger area.",
        )

    bbox_tuple = (req.bbox.min_lon, req.bbox.min_lat, req.bbox.max_lon, req.bbox.max_lat)
    series = _fetch_series(bbox_tuple, req.start_year, req.end_year)
    trend_summaries = _build_trend_summaries(series)
    recommendation = engine.recommend(series, trend_summaries, req.weights)
    narrative = generate_narrative(recommendation)

    return {
        "aoi": {
            "bbox": req.bbox.dict(),
            "area_km2": round(area_km2, 4),
            "village_name": req.village_name,
            "district": req.district,
        },
        "data_mode": DATA_MODE,
        "data_source": series.get("source"),
        "raw_series": series,
        "trend_summaries": trend_summaries,
        "recommendation": recommendation,
        "narrative": narrative,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "data_mode": DATA_MODE}
