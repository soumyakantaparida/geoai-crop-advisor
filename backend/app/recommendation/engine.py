"""
engine.py
---------
The recommendation pipeline. Deliberately structured as explicit stages
(not a single opaque scoring function) so every recommendation the app
gives is auditable: you can see the site characterization it derived, the
full candidate list it considered and why, and the weighted breakdown
behind the final ranking - not just a number.

Stages:
  1. characterize_site()   - compress trend-analyzed time series into a
                              climate/land "signature" for the AOI
  2. generate_candidates()  - union of traditional crops for the zone +
                              climate-analog matches from the global
                              candidate table
  3. score_candidates()     - weighted multi-criteria suitability score
                              per candidate, fully attributable
  4. estimate_yield()       - lightweight yield model per candidate
  5. recommend()             - orchestrates 1-4 and returns the full,
                              structured decision trace
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List

from app.recommendation.crop_db import ALL_CROPS, TRADITIONAL_CROPS


DEFAULT_WEIGHTS = {
    "climate_fit": 0.35,       # how well current rainfall/temp/GDD match the crop's needs
    "trend_resilience": 0.25,  # does the crop tolerate where the 10-yr trend is heading
    "traditional_continuity": 0.15,  # bonus for staying with a locally-proven crop
    "water_sustainability": 0.15,    # penalize water-hungry crops where moisture trend is negative
    "yield_confidence": 0.10,  # how confident the yield estimate is, given data quality
}


def characterize_site(series: dict, trend_summaries: dict) -> dict:
    """
    series: raw yearly series from either the live clients or the offline
            fallback (same shape either way)
    trend_summaries: dict of analytics.trends.summarize_series() outputs,
                      keyed by parameter name
    """
    years = series["years"]
    rainfall_vals = list(series["annual_rainfall_mm"].values())
    temp_vals = list(series["mean_temp_c"].values())
    ndvi_vals = list(series["ndvi_peak"].values())
    ndmi_vals = list(series["ndmi_peak"].values())

    mean_rainfall = sum(rainfall_vals) / len(rainfall_vals)
    mean_temp = sum(temp_vals) / len(temp_vals)
    # crude GDD proxy (base 10C) assuming ~180 day growing window per year
    gdd_proxy = max(0, (mean_temp - 10)) * 180

    return {
        "years_analyzed": f"{years[0]}-{years[-1]}",
        "mean_annual_rainfall_mm": round(mean_rainfall, 1),
        "mean_temp_c": round(mean_temp, 2),
        "gdd_proxy": round(gdd_proxy, 0),
        "rainfall_trend": trend_summaries["rainfall"]["trend"],
        "rainfall_sen_slope_mm_per_year": trend_summaries["rainfall"]["sen_slope_per_year"],
        "temp_trend": trend_summaries["temp"]["trend"],
        "temp_sen_slope_c_per_year": trend_summaries["temp"]["sen_slope_per_year"],
        "vegetation_trend": trend_summaries["ndvi"]["trend"],
        "vegetation_sen_slope_per_year": trend_summaries["ndvi"]["sen_slope_per_year"],
        "moisture_trend": trend_summaries["ndmi"]["trend"],
        "current_year_rainfall_anomaly_z": trend_summaries["rainfall"]["current_year_anomaly_z"],
        "current_year_vegetation_anomaly_z": trend_summaries["ndvi"]["current_year_anomaly_z"],
        "is_drying": trend_summaries["rainfall"]["sen_slope_per_year"] < -0.5
                      and trend_summaries["ndmi"]["sen_slope_per_year"] <= 0,
        "zone": series.get("zone", "unknown"),
    }


def generate_candidates(site: dict, zone: str) -> List[str]:
    """
    Union of:
      - all traditional crops (always shown, so 'stay traditional' is
        always a genuine option the engine evaluates, not just a default)
      - candidate/cash crops within a plausible climate envelope of this
        AOI's rainfall+temp signature ("climate analog" match) - this is
        what surfaces crops grown elsewhere under similar conditions
        rather than a hardcoded regional list
    """
    candidates = set(TRADITIONAL_CROPS.keys())

    site_rain = site["mean_annual_rainfall_mm"]
    site_temp = site["mean_temp_c"]

    for crop_id, crop in ALL_CROPS.items():
        if crop["category"] != "cash_crop":
            continue
        rmin, ropt, rmax = crop["rainfall_mm"]
        tmin, topt, tmax = crop["temp_c"]
        # climate-analog admission test: AOI's rainfall/temp signature must
        # fall within a widened tolerance band of the candidate crop's
        # known-good envelope (widened because a single-point climatology
        # is coarser than a real match against a reference-region database)
        rain_ok = (rmin * 0.7) <= site_rain <= (rmax * 1.3)
        temp_ok = (tmin - 3) <= site_temp <= (tmax + 3)
        if rain_ok and temp_ok:
            candidates.add(crop_id)

    return sorted(candidates)


def _climate_fit_score(crop: dict, site: dict) -> float:
    rmin, ropt, rmax = crop["rainfall_mm"]
    tmin, topt, tmax = crop["temp_c"]

    rain_score = _triangular_fit(site["mean_annual_rainfall_mm"], rmin, ropt, rmax)
    temp_score = _triangular_fit(site["mean_temp_c"], tmin, topt, tmax)
    return 0.6 * rain_score + 0.4 * temp_score


def _triangular_fit(x, lo, opt, hi) -> float:
    """1.0 at the optimum, tapering linearly to 0 at/outside the min/max bounds."""
    if x <= lo or x >= hi:
        return 0.0
    if x <= opt:
        return (x - lo) / (opt - lo) if opt != lo else 1.0
    return (hi - x) / (hi - opt) if hi != opt else 1.0


def _trend_resilience_score(crop: dict, site: dict) -> float:
    """Rewards drought-tolerant crops when the AOI is trending drier/hotter;
    for a stable/wetting trend, tolerance matters less."""
    tol = crop["water_stress_tol"]
    if site["is_drying"]:
        return tol
    # even without a strong drying trend, mild credit for resilience as a hedge
    return 0.4 + 0.6 * tol * 0.5


def _water_sustainability_score(crop: dict, site: dict) -> float:
    """Penalize high water-requirement crops in AOIs with negative moisture trend."""
    rmin, ropt, rmax = crop["rainfall_mm"]
    water_intensity = ropt / 800.0  # normalize roughly against wheat-level demand
    moisture_declining = site["moisture_trend"] == "decreasing"
    if moisture_declining:
        return max(0.0, 1.0 - water_intensity)
    return max(0.2, 1.0 - 0.5 * water_intensity)


def _traditional_bonus(crop_id: str) -> float:
    return 1.0 if crop_id in TRADITIONAL_CROPS else 0.3


def estimate_yield(crop_id: str, crop: dict, site: dict, climate_fit: float) -> dict:
    """
    Lightweight yield estimate. In production this is the natural place to
    swap in a trained regression (historical NDVI/rainfall -> reported
    district yield, e.g. from Rajasthan Agriculture Dept / ICRISAT yield
    records) per crop. Here we use an interpretable proxy: expected NDVI
    at peak season (from the crop's known-good NDVI range, scaled by
    climate fit) mapped to a relative yield index, since NDVI-yield
    correlation is well established agronomically for most field crops.
    """
    ndvi_lo, ndvi_hi = crop["ndvi_peak_range"]
    expected_ndvi = ndvi_lo + (ndvi_hi - ndvi_lo) * climate_fit
    site_ndvi_ceiling = max(site.get("mean_annual_rainfall_mm", 0), 1)  # guard

    # relative yield index: 0-100, where 100 = crop performing at the top
    # of its known-good NDVI range under ideal climate fit
    relative_yield_index = round(100 * (expected_ndvi - ndvi_lo) / max(1e-6, (ndvi_hi - ndvi_lo)) * climate_fit + 100 * climate_fit * 0.3, 1)
    relative_yield_index = max(0.0, min(100.0, relative_yield_index))

    confidence = "medium"
    if crop["category"] == "traditional":
        confidence = "high"  # more agronomic data / local precedent
    elif climate_fit < 0.3:
        confidence = "low"

    return {
        "relative_yield_index_0_100": relative_yield_index,
        "expected_peak_ndvi": round(expected_ndvi, 3),
        "confidence": confidence,
        "note": "Relative index for comparing candidates in this AOI, not an absolute t/ha figure. "
                "Wire in ICRISAT/state Agri-department historical yield records for calibrated t/ha output.",
    }


def score_candidates(site: dict, candidate_ids: List[str], weights: Dict[str, float] = None) -> List[dict]:
    weights = weights or DEFAULT_WEIGHTS
    # normalize weights defensively in case the frontend sends unnormalized sliders
    total_w = sum(weights.values()) or 1.0
    weights = {k: v / total_w for k, v in weights.items()}

    results = []
    for crop_id in candidate_ids:
        crop = ALL_CROPS[crop_id]
        climate_fit = _climate_fit_score(crop, site)
        trend_res = _trend_resilience_score(crop, site)
        continuity = _traditional_bonus(crop_id)
        water_sus = _water_sustainability_score(crop, site)
        yield_info = estimate_yield(crop_id, crop, site, climate_fit)
        yield_conf_score = {"high": 1.0, "medium": 0.6, "low": 0.25}[yield_info["confidence"]]

        composite = (
            weights["climate_fit"] * climate_fit
            + weights["trend_resilience"] * trend_res
            + weights["traditional_continuity"] * continuity
            + weights["water_sustainability"] * water_sus
            + weights["yield_confidence"] * yield_conf_score
        )

        results.append({
            "crop_id": crop_id,
            "name": crop["name"],
            "category": crop["category"],
            "season": crop["season"],
            "composite_score_0_1": round(composite, 4),
            "score_breakdown": {
                "climate_fit": round(climate_fit, 3),
                "trend_resilience": round(trend_res, 3),
                "traditional_continuity": round(continuity, 3),
                "water_sustainability": round(water_sus, 3),
                "yield_confidence": round(yield_conf_score, 3),
            },
            "yield_estimate": yield_info,
            "requirements": {
                "rainfall_mm": crop["rainfall_mm"],
                "temp_c": crop["temp_c"],
                "water_stress_tolerance": crop["water_stress_tol"],
                "duration_days": crop["duration_days"],
            },
            "origin_note": crop.get("origin_region"),
        })

    results.sort(key=lambda r: r["composite_score_0_1"], reverse=True)
    return results


def recommend(series: dict, trend_summaries: dict, weights: Dict[str, float] = None) -> dict:
    """Full pipeline entry point - orchestrates stages 1-4 and returns the
    complete, structured decision trace the API/frontend renders."""
    site = characterize_site(series, trend_summaries)
    candidates = generate_candidates(site, site["zone"])
    scored = score_candidates(site, candidates, weights)

    top = scored[0]
    current_best_traditional = next((c for c in scored if c["category"] == "traditional"), None)

    switch_recommended = (
        top["category"] != "traditional"
        and current_best_traditional is not None
        and top["composite_score_0_1"] - current_best_traditional["composite_score_0_1"] > 0.08
    )

    return {
        "site_characterization": site,
        "candidates_considered": len(scored),
        "ranked_candidates": scored,
        "top_recommendation": top,
        "best_traditional_option": current_best_traditional,
        "switch_recommended": switch_recommended,
        "weights_used": weights or DEFAULT_WEIGHTS,
    }
