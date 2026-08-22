"""
imd_client.py
-------------
Pulls IMD gridded daily rainfall (0.25 deg, 1901-present) and temperature
(1 deg, 1951-present) data for an AOI, using the open-source IMDLIB package
which interfaces directly with IMD Pune's public gridded-data servers.

Docs / source: https://imdlib.readthedocs.io/

This module requires network access to imdpune.gov.in, which is NOT
reachable from this sandboxed build environment - the code is written
against IMDLIB's real API and is meant to run on your deployment
server/host. When network access isn't available, the API layer falls back
to data_sources.offline_climatology (see app/api/analyze.py) so the rest of
the app is still testable end-to-end.

Install: pip install imdlib
"""
from datetime import date
from typing import Tuple

try:
    import imdlib as imd
except ImportError:  # pragma: no cover - optional dependency at dev time
    imd = None


def fetch_rainfall_series(bbox: Tuple[float, float, float, float], start_year: int, end_year: int):
    """
    bbox: (min_lon, min_lat, max_lon, max_lat)
    Returns: {year: total_annual_rainfall_mm, ...} plus monthly breakdown.

    IMDLIB downloads yearly binary grids and lets you subset by lat/lon
    bounds directly - see get_data(var, start_yr, end_yr, fn_format, ...)
    followed by .get_xarray() and a .sel(lat=..., lon=...) bounding-box crop.
    """
    if imd is None:
        raise RuntimeError(
            "imdlib is not installed. Run `pip install imdlib`, or run the "
            "API in DATA_MODE=demo to use the offline climatology fallback."
        )

    min_lon, min_lat, max_lon, max_lat = bbox
    data = imd.get_data("rain", start_year, end_year, fn_format="yearwise")
    ds = data.get_xarray()
    subset = ds.sel(lat=slice(min_lat, max_lat), lon=slice(min_lon, max_lon))

    daily = subset["rain"].mean(dim=["lat", "lon"])
    df = daily.to_dataframe().reset_index()
    df["year"] = df["time"].dt.year
    df["month"] = df["time"].dt.month

    annual = df.groupby("year")["rain"].sum().to_dict()
    monthly = (
        df.groupby(["year", "month"])["rain"].sum().unstack(fill_value=0).to_dict("index")
    )
    return {"annual_mm": annual, "monthly_mm": monthly}


def fetch_temperature_series(bbox: Tuple[float, float, float, float], start_year: int, end_year: int):
    """Same pattern as rainfall, for tmax/tmin (1 deg grid, coarser than rainfall)."""
    if imd is None:
        raise RuntimeError(
            "imdlib is not installed. Run `pip install imdlib`, or run the "
            "API in DATA_MODE=demo to use the offline climatology fallback."
        )

    min_lon, min_lat, max_lon, max_lat = bbox
    results = {}
    for var in ("tmax", "tmin"):
        data = imd.get_data(var, start_year, end_year, fn_format="yearwise")
        ds = data.get_xarray()
        subset = ds.sel(lat=slice(min_lat, max_lat), lon=slice(min_lon, max_lon))
        daily = subset[var].mean(dim=["lat", "lon"])
        df = daily.to_dataframe().reset_index()
        df["year"] = df["time"].dt.year
        results[var] = df.groupby("year")[var].mean().to_dict()

    return results
