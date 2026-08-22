"""
crop_db.py
----------
Reference knowledge base for the recommendation engine.

Two tables:

1. TRADITIONAL_CROPS - crops already grown across Rajasthan's agro-climatic
   zones today. Sourced from ICAR / Rajasthan Dept. of Agriculture
   agro-climatic zone descriptions. Used as the "continuity" candidate set
   and as the baseline the engine compares any new suggestion against.

2. CANDIDATE_CROPS - a broader set of crops (including non-traditional /
   cash crops grown in climatically analogous regions worldwide - e.g.
   semi-arid West Africa, the Sahel, southern Mediterranean, parts of
   Australia and Israel's Negev) with their agro-climatic requirement
   envelopes. The climate-analog matcher in engine.py scores AOI conditions
   against these envelopes.

Numbers are reasonable agronomic ranges compiled from FAO crop ecological
requirement sheets and ICAR package-of-practices documents; they are meant
as a *starting* reference table for the engine, not a substitute for
agronomic field verification. Treat this file as the thing you'd hand to a
domain expert to refine - swap in state Agri-department numbers if you have
them.

Fields per crop:
  rainfall_mm        : (min, optimal, max) seasonal rainfall/irrigation need, mm
  temp_c              : (min, optimal, max) growing-season mean temperature, C
  gdd                 : approximate growing degree days needed (base 10C)
  water_stress_tol    : 0-1, higher = more drought tolerant (helps under a
                         drying trend)
  soil                : rough soil preference tag
  duration_days       : typical crop duration
  season              : kharif / rabi / zaid
  category            : "traditional" | "cash_crop" | "analog"
  origin_region       : where this is a well-proven analog (for cash crops)
  ndvi_peak_range     : expected peak-season NDVI range for a healthy stand,
                         used to sanity-check yield model inputs
"""

TRADITIONAL_CROPS = {
    "bajra": {
        "name": "Pearl Millet (Bajra)",
        "rainfall_mm": (300, 450, 600), "temp_c": (25, 32, 40), "gdd": 1700,
        "water_stress_tol": 0.85, "soil": "sandy/sandy-loam", "duration_days": 80,
        "season": "kharif", "category": "traditional",
        "ndvi_peak_range": (0.35, 0.55),
    },
    "moth_bean": {
        "name": "Moth Bean (Moth)",
        "rainfall_mm": (250, 400, 550), "temp_c": (25, 30, 38), "gdd": 1500,
        "water_stress_tol": 0.9, "soil": "sandy/arid", "duration_days": 70,
        "season": "kharif", "category": "traditional",
        "ndvi_peak_range": (0.25, 0.45),
    },
    "guar": {
        "name": "Cluster Bean (Guar)",
        "rainfall_mm": (300, 450, 600), "temp_c": (25, 32, 40), "gdd": 1600,
        "water_stress_tol": 0.85, "soil": "sandy/loamy", "duration_days": 90,
        "season": "kharif", "category": "traditional",
        "ndvi_peak_range": (0.3, 0.5),
    },
    "mustard": {
        "name": "Mustard (Rai/Sarson)",
        "rainfall_mm": (350, 500, 650), "temp_c": (15, 20, 27), "gdd": 1300,
        "water_stress_tol": 0.6, "soil": "loamy", "duration_days": 130,
        "season": "rabi", "category": "traditional",
        "ndvi_peak_range": (0.4, 0.65),
    },
    "wheat": {
        "name": "Wheat",
        "rainfall_mm": (400, 550, 750), "temp_c": (15, 20, 25), "gdd": 1600,
        "water_stress_tol": 0.35, "soil": "loamy/irrigated", "duration_days": 140,
        "season": "rabi", "category": "traditional",
        "ndvi_peak_range": (0.5, 0.75),
    },
    "gram": {
        "name": "Chickpea (Chana)",
        "rainfall_mm": (300, 450, 600), "temp_c": (15, 22, 30), "gdd": 1400,
        "water_stress_tol": 0.55, "soil": "loamy", "duration_days": 120,
        "season": "rabi", "category": "traditional",
        "ndvi_peak_range": (0.35, 0.55),
    },
    "groundnut": {
        "name": "Groundnut",
        "rainfall_mm": (500, 650, 850), "temp_c": (24, 28, 33), "gdd": 1900,
        "water_stress_tol": 0.5, "soil": "sandy-loam", "duration_days": 120,
        "season": "kharif", "category": "traditional",
        "ndvi_peak_range": (0.4, 0.6),
    },
}

CANDIDATE_CROPS = {
    # Cash / non-traditional crops proven in climatically similar semi-arid
    # regions worldwide - these are what the "climate analog" step draws from.
    "isabgol": {
        "name": "Psyllium (Isabgol)",
        "rainfall_mm": (250, 350, 450), "temp_c": (15, 22, 30), "gdd": 1200,
        "water_stress_tol": 0.75, "soil": "sandy-loam, well-drained", "duration_days": 130,
        "season": "rabi", "category": "cash_crop",
        "origin_region": "Already a proven NW-Rajasthan cash crop; analog to Gujarat semi-arid belt",
        "ndvi_peak_range": (0.3, 0.45),
    },
    "cumin": {
        "name": "Cumin (Jeera)",
        "rainfall_mm": (250, 350, 450), "temp_c": (15, 22, 28), "gdd": 1200,
        "water_stress_tol": 0.7, "soil": "sandy-loam", "duration_days": 110,
        "season": "rabi", "category": "cash_crop",
        "origin_region": "NW India / Iranian plateau analog",
        "ndvi_peak_range": (0.25, 0.4),
    },
    "pomegranate": {
        "name": "Pomegranate (orchard)",
        "rainfall_mm": (400, 550, 800), "temp_c": (18, 25, 35), "gdd": None,
        "water_stress_tol": 0.75, "soil": "loamy, tolerates saline/sandy", "duration_days": 365,
        "season": "perennial", "category": "cash_crop",
        "origin_region": "Mediterranean / Deccan plateau semi-arid analog",
        "ndvi_peak_range": (0.3, 0.55),
    },
    "aloe_vera": {
        "name": "Aloe Vera",
        "rainfall_mm": (200, 350, 500), "temp_c": (20, 28, 38), "gdd": None,
        "water_stress_tol": 0.9, "soil": "sandy, arid-tolerant", "duration_days": 365,
        "season": "perennial", "category": "cash_crop",
        "origin_region": "Arabian Peninsula / North African arid analog",
        "ndvi_peak_range": (0.2, 0.35),
    },
    "sesame": {
        "name": "Sesame (Til)",
        "rainfall_mm": (350, 500, 650), "temp_c": (25, 30, 37), "gdd": 1600,
        "water_stress_tol": 0.6, "soil": "sandy-loam", "duration_days": 90,
        "season": "kharif", "category": "cash_crop",
        "origin_region": "Sahel / Sudan savanna analog",
        "ndvi_peak_range": (0.3, 0.5),
    },
    "date_palm": {
        "name": "Date Palm (orchard)",
        "rainfall_mm": (100, 200, 350), "temp_c": (24, 30, 42), "gdd": None,
        "water_stress_tol": 0.95, "soil": "sandy, saline-tolerant, needs groundwater access", "duration_days": 365,
        "season": "perennial", "category": "cash_crop",
        "origin_region": "Negev desert (Israel) / Gulf arid analog - proven in Barmer/Jaisalmer trials",
        "ndvi_peak_range": (0.15, 0.3),
    },
    "castor": {
        "name": "Castor",
        "rainfall_mm": (400, 550, 700), "temp_c": (20, 28, 35), "gdd": 1700,
        "water_stress_tol": 0.7, "soil": "sandy-loam to loamy", "duration_days": 150,
        "season": "kharif", "category": "cash_crop",
        "origin_region": "East African semi-arid analog; already expanding in Gujarat-Rajasthan border belt",
        "ndvi_peak_range": (0.35, 0.55),
    },
    "moringa": {
        "name": "Moringa (drumstick, orchard)",
        "rainfall_mm": (250, 400, 600), "temp_c": (25, 30, 40), "gdd": None,
        "water_stress_tol": 0.85, "soil": "sandy, well-drained, arid-tolerant", "duration_days": 365,
        "season": "perennial", "category": "cash_crop",
        "origin_region": "Sub-Saharan semi-arid analog; fast-growing drought-tolerant cash tree crop",
        "ndvi_peak_range": (0.3, 0.5),
    },
}

ALL_CROPS = {**TRADITIONAL_CROPS, **CANDIDATE_CROPS}


def get_crop(crop_id: str):
    return ALL_CROPS.get(crop_id)


def list_crops(category: str = None):
    if category is None:
        return ALL_CROPS
    return {k: v for k, v in ALL_CROPS.items() if v["category"] == category}
