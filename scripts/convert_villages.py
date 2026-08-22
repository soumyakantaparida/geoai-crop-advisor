"""
convert_villages.py
--------------------
One-time / re-runnable ETL script that turns the raw Survey-of-India village
boundary file (EPSG:7755, ~180MB, huge property list) into lightweight,
web-ready GeoJSON that the frontend map and backend API can actually use.

What it does:
  1. Streams the source file (never loads 180MB into memory at once)
  2. Reprojects every geometry from EPSG:7755 (India NSF LCC, meters) to
     EPSG:4326 (WGS84 lat/lon), which is what Leaflet needs
  3. Drops the ~40 census columns we don't need for crop advisory and keeps
     only the fields the app uses (name, codes, admin hierarchy, area, a
     couple of water-source flags that hint at irrigation access)
  4. Simplifies geometry (Douglas-Peucker) to a web-friendly vertex count
  5. Splits output into one file per district, plus a state-wide
     "centroids only" index used to populate the district dropdown and to
     draw a lightweight overview layer before a district is chosen

Run:
    python scripts/convert_villages.py \
        --source /mnt/user-data/uploads/vb_soi_rj.GeoJSON \
        --outdir data/villages
"""
import argparse
import json
import os
from collections import defaultdict

import ijson
from decimal import Decimal
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform as shapely_transform

SOURCE_CRS = "EPSG:7755"   # WGS 84 / India NSF LCC (meters) - confirmed from file's crs block
TARGET_CRS = "EPSG:4326"   # WGS84 lat/lon - what Leaflet expects

# Properties we keep. The source file has ~40 census columns per feature;
# most aren't relevant to crop suitability, so we prune aggressively to keep
# the web payload small. Keys in the source have stray trailing "\n" chars -
# we normalize those away.
KEEP_FIELDS = {
    "village": "village",
    "vlcode": "vlcode",
    "block": "block",
    "bkcode": "bkcode",
    "subdistric": "subdistrict",
    "sdcode": "sdcode",
    "district": "district",
    "dtcode": "dtcode",
    "state": "state",
    "total_geographical_area\n": "area_ha",
    "total_population_village\n": "population",
    "total_households\n": "households",
    "covered_well_status\n": "covered_well",
    "tubewell_borehole_status\n": "tubewell",
    "river_canal_status\n": "river_canal",
    "tank_pond_lake_status\n": "tank_pond",
}


def clean_properties(props: dict) -> dict:
    out = {}
    for src_key, dst_key in KEEP_FIELDS.items():
        val = props.get(src_key)
        if isinstance(val, str):
            val = val.strip()
        elif isinstance(val, Decimal):
            val = float(val)
        out[dst_key] = val
    return out


def build_transformer():
    return Transformer.from_crs(SOURCE_CRS, TARGET_CRS, always_xy=True).transform


def simplify_tolerance_for(area_ha):
    """Coarser tolerance for larger villages, finer for small ones, so tiny
    villages don't collapse to a triangle while huge ones stay lightweight."""
    if area_ha is None:
        return 0.0002
    if area_ha > 2000:
        return 0.0006
    if area_ha > 500:
        return 0.0003
    return 0.00012


def process(source_path: str, outdir: str, districts_filter=None):
    os.makedirs(outdir, exist_ok=True)
    reproject = build_transformer()

    by_district = defaultdict(list)
    centroid_index = []  # lightweight state-wide index: name, district, lon, lat

    n_in, n_out, n_err = 0, 0, 0

    with open(source_path, "rb") as f:
        for feat in ijson.items(f, "features.item"):
            n_in += 1
            props_raw = feat.get("properties", {})
            district = (props_raw.get("district") or "UNKNOWN").strip()

            if districts_filter and district not in districts_filter:
                continue

            geom_raw = feat.get("geometry")
            if not geom_raw or not geom_raw.get("coordinates"):
                n_err += 1
                continue

            try:
                geom = shape(geom_raw)
                geom_wgs84 = shapely_transform(reproject, geom)
                if not geom_wgs84.is_valid:
                    geom_wgs84 = geom_wgs84.buffer(0)

                props = clean_properties(props_raw)
                tol = simplify_tolerance_for(props.get("area_ha"))
                geom_simplified = geom_wgs84.simplify(tol, preserve_topology=True)
                if geom_simplified.is_empty:
                    geom_simplified = geom_wgs84  # fall back to unsimplified

                centroid = geom_wgs84.centroid

                out_feature = {
                    "type": "Feature",
                    "properties": props,
                    "geometry": mapping(geom_simplified),
                }
                by_district[district].append(out_feature)
                centroid_index.append({
                    "village": props.get("village"),
                    "district": district,
                    "subdistrict": props.get("subdistrict"),
                    "lon": round(centroid.x, 5),
                    "lat": round(centroid.y, 5),
                })
                n_out += 1
            except Exception:
                n_err += 1
                continue

            if n_in % 20000 == 0:
                print(f"  processed {n_in} features...")

    # Write one file per district
    manifest = []
    for district, features in sorted(by_district.items()):
        safe_name = district.lower().replace(" ", "_").replace("/", "-")
        path = os.path.join(outdir, f"{safe_name}.geojson")
        fc = {"type": "FeatureCollection", "name": district, "features": features}
        with open(path, "w") as out:
            json.dump(fc, out)
        manifest.append({
            "district": district,
            "file": f"{safe_name}.geojson",
            "village_count": len(features),
        })
        print(f"  wrote {path} ({len(features)} villages)")

    with open(os.path.join(outdir, "_manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    with open(os.path.join(outdir, "_centroids_index.json"), "w") as f:
        json.dump(centroid_index, f)

    print(f"\nDone. read={n_in} written={n_out} skipped/errors={n_err}")
    print(f"Districts: {len(by_district)} -> see {outdir}/_manifest.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="path to raw vb_soi_rj.GeoJSON")
    ap.add_argument("--outdir", default="data/villages")
    ap.add_argument("--districts", nargs="*", default=None,
                     help="optional: only process these districts (for quick testing)")
    args = ap.parse_args()
    process(args.source, args.outdir, set(args.districts) if args.districts else None)
