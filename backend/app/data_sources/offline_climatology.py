"""
offline_climatology.py
------------------------
Fallback data source used when DATA_MODE=demo (default), or when live calls
to IMD / Planetary Computer fail (no network, rate limit, etc).

This is NOT a substitute for real data - it exists so that:
  (a) the app is fully runnable/demoable without any credentials or network
      access to external geodata providers,
  (b) contributors can develop/test the analytics and recommendation layers
      without waiting on slow live satellite queries,
  (c) CI can run the full pipeline end-to-end.

It generates a deterministic, seeded 10-year synthetic time series per AOI
using published Rajasthan agro-climatic zone normals as the baseline, plus
a mild trend so the trend-analysis layer has something real to detect. The
baseline table below is approximate zone-level climatology (IMD normals /
published agro-climatic zone descriptions for Rajasthan), NOT pixel-level
truth - swap DATA_MODE=live in production once IMDLIB / Planetary Computer
network access is configured.
"""
import hashlib
import math
import random
from datetime import date

# Very rough agro-climatic zone baselines for Rajasthan (annual rainfall mm,
# mean temp C, typical NDVI peak). Real deployments should replace this
# lookup with the live data_sources clients.
ZONE_BASELINES = {
    "arid_west":      {"rainfall_mm": 300, "temp_c": 27, "ndvi_peak": 0.30, "lon_max": 72.5},
    "semi_arid":      {"rainfall_mm": 500, "temp_c": 26, "ndvi_peak": 0.40, "lon_max": 75.0},
    "sub_humid_east":  {"rainfall_mm": 750, "temp_c": 25, "ndvi_peak": 0.52, "lon_max": 78.0},
}


def _zone_for(lon):
    for zone, params in ZONE_BASELINES.items():
        if lon <= params["lon_max"]:
            return zone, params
    return "sub_humid_east", ZONE_BASELINES["sub_humid_east"]


def _seed_from_bbox(bbox):
    key = "_".join(f"{v:.4f}" for v in bbox)
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % (2**32)


def generate_series(bbox, start_year: int, end_year: int, drying_trend: bool = True):
    """
    Returns a full synthetic-but-plausible 10-year dataset shaped exactly
    like what the live clients would return, for the same AOI, so the
    analytics + recommendation layers downstream don't need to know or
    care whether they're looking at live or offline data.
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    center_lon = (min_lon + max_lon) / 2
    zone, base = _zone_for(center_lon)

    rng = random.Random(_seed_from_bbox(bbox))
    years = list(range(start_year, end_year + 1))
    n = len(years)

    # mild region-appropriate long-term trend: west Rajasthan skews drier/
    # hotter in recent IMD records, so default the synthetic trend that way
    # unless the caller disables it.
    rain_trend_per_year = -4.0 if drying_trend else 0.0
    temp_trend_per_year = 0.03 if drying_trend else 0.0

    annual_rainfall, mean_temp, ndvi_peak, ndmi_peak, evi_peak, savi_peak, lst = ({} for _ in range(7))

    for i, yr in enumerate(years):
        r_noise = rng.gauss(0, base["rainfall_mm"] * 0.18)
        t_noise = rng.gauss(0, 0.6)

        annual_rainfall[yr] = round(max(50, base["rainfall_mm"] + rain_trend_per_year * i + r_noise), 1)
        mean_temp[yr] = round(base["temp_c"] + temp_trend_per_year * i + t_noise, 2)

        moisture_factor = annual_rainfall[yr] / base["rainfall_mm"]
        ndvi_peak[yr] = round(max(0.05, min(0.9, base["ndvi_peak"] * (0.6 + 0.4 * moisture_factor) + rng.gauss(0, 0.02))), 3)
        ndmi_peak[yr] = round(max(-0.2, min(0.6, ndvi_peak[yr] * 0.55 + rng.gauss(0, 0.02))), 3)
        evi_peak[yr] = round(max(0.03, min(0.8, ndvi_peak[yr] * 0.85 + rng.gauss(0, 0.015))), 3)
        savi_peak[yr] = round(max(0.03, min(0.8, ndvi_peak[yr] * 0.9 + rng.gauss(0, 0.015))), 3)
        lst[yr] = round(mean_temp[yr] + 8 + rng.gauss(0, 1.0), 2)  # LST typically reads warmer than air temp

    return {
        "zone": zone,
        "years": years,
        "annual_rainfall_mm": annual_rainfall,
        "mean_temp_c": mean_temp,
        "ndvi_peak": ndvi_peak,
        "ndmi_peak": ndmi_peak,
        "evi_peak": evi_peak,
        "savi_peak": savi_peak,
        "lst_c": lst,
        "source": "offline_climatology (synthetic, seeded from AOI - replace with DATA_MODE=live for production)",
    }
