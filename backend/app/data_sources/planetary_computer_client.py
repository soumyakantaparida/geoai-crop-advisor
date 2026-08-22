"""
planetary_computer_client.py
-----------------------------
Pulls Sentinel-2 L2A (for NDVI/NDMI/EVI/SAVI) and Landsat Collection-2 L2
(for thermal band / LST) scenes from Microsoft Planetary Computer's STAC
API for the AOI, over a 10-year window, and reduces each scene to a single
mean-per-index value clipped to the AOI polygon.

Requires network access to planetarycomputer.microsoft.com (not reachable
from this sandboxed build environment - see offline_climatology.py for the
fallback used during local/demo testing).

Install: pip install pystac-client planetary-computer odc-stac rioxarray
"""
from typing import Tuple

try:
    import planetary_computer as pc
    from pystac_client import Client
    from odc.stac import stac_load
except ImportError:  # pragma: no cover
    pc = None
    Client = None
    stac_load = None

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"

# Sentinel-2 L2A common band names as used by odc-stac
S2_BANDS = ["red", "green", "blue", "nir", "swir16", "scl"]
# Landsat C2 L2 thermal band
LANDSAT_BANDS = ["lwir11"]


def _catalog():
    if Client is None:
        raise RuntimeError(
            "pystac-client / planetary-computer / odc-stac not installed. "
            "Run `pip install pystac-client planetary-computer odc-stac rioxarray`, "
            "or run the API in DATA_MODE=demo."
        )
    return Client.open(STAC_URL, modifier=pc.sign_inplace)


def fetch_vegetation_indices(bbox: Tuple[float, float, float, float], start_date: str, end_date: str,
                              max_cloud_cover: int = 20):
    """
    bbox: (min_lon, min_lat, max_lon, max_lat)
    start_date / end_date: 'YYYY-MM-DD'

    Returns a list of {date, ndvi, ndmi, evi, savi} dicts, one per usable
    scene, ready to hand to analytics.trends.summarize_series after
    aggregating to annual/seasonal composites.
    """
    catalog = _catalog()
    search = catalog.search(
        collections=["sentinel-2-l2a"],
        bbox=list(bbox),
        datetime=f"{start_date}/{end_date}",
        query={"eo:cloud_cover": {"lt": max_cloud_cover}},
    )
    items = list(search.item_collection())
    if not items:
        return []

    ds = stac_load(
        items,
        bands=S2_BANDS,
        bbox=bbox,
        chunks={"x": 512, "y": 512},
        resolution=10,
    )

    results = []
    for t in ds.time.values:
        scene = ds.sel(time=t)
        red = scene["red"].astype("float32")
        nir = scene["nir"].astype("float32")
        blue = scene["blue"].astype("float32")
        swir = scene["swir16"].astype("float32")

        ndvi = (nir - red) / (nir + red)
        ndmi = (nir - swir) / (nir + swir)
        evi = 2.5 * (nir - red) / (nir + 6 * red - 7.5 * blue + 1)
        L = 0.5
        savi = (nir - red) / (nir + red + L) * (1 + L)

        results.append({
            "date": str(t)[:10],
            "ndvi": float(ndvi.mean().values),
            "ndmi": float(ndmi.mean().values),
            "evi": float(evi.mean().values),
            "savi": float(savi.mean().values),
        })
    return results


def fetch_land_surface_temperature(bbox: Tuple[float, float, float, float], start_date: str, end_date: str,
                                    max_cloud_cover: int = 20):
    """Landsat C2 L2 thermal band -> approximate LST (Kelvin -> Celsius).
    Collection 2 Level-2 thermal band is already scaled/calibrated surface
    temperature, so no separate atmospheric correction step is needed for
    a first-pass regional estimate."""
    catalog = _catalog()
    search = catalog.search(
        collections=["landsat-c2-l2"],
        bbox=list(bbox),
        datetime=f"{start_date}/{end_date}",
        query={"eo:cloud_cover": {"lt": max_cloud_cover}},
    )
    items = list(search.item_collection())
    if not items:
        return []

    ds = stac_load(items, bands=LANDSAT_BANDS, bbox=bbox, chunks={"x": 512, "y": 512})

    results = []
    for t in ds.time.values:
        scene = ds.sel(time=t)
        # Landsat C2 L2 ST_B10 scale/offset per USGS product guide
        kelvin = scene["lwir11"].astype("float32") * 0.00341802 + 149.0
        celsius = kelvin - 273.15
        results.append({"date": str(t)[:10], "lst_celsius": float(celsius.mean().values)})
    return results
