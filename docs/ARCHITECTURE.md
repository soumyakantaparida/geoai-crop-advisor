# GeoAI Crop Advisor — Architecture Report

**Version 0.1 · Rajasthan pilot**

---

## 1. Executive Summary

GeoAI Crop Advisor is a decision-support system that helps a farmer or
agricultural extension officer decide whether a specific plot of land
should continue growing its traditional crop or switch to a better-suited
alternative, based on ten years of climate and satellite-derived land
condition data for that exact location.

The distinguishing claim of this report is that the system is **GeoAI**,
not a WebGIS application with a map on top. Section 4 makes that case in
detail. Section 5 gives a concept-by-concept account of every AI technique
used, mapped to the specific module that implements it, so the "AI" label
is verifiable against the code rather than asserted.

---

## 2. Problem Statement — what this actually solves

Rajasthan's traditional cropping pattern (bajra, moth, guar, mustard, and
similar hardy kharif/rabi staples) was tuned to a climate regime that is
measurably shifting. Farmers deciding whether to keep growing a declining
traditional crop or switch to something else currently face several
compounding problems:

| Problem | Why existing tools don't solve it |
|---|---|
| **Yield decline is felt, but its cause is invisible.** A farmer knows this year's bajra yield was poor, but can't tell whether that's a bad year or a ten-year trend, because nobody is running trend statistics on their specific plot. | District-level agriculture bulletins report averages over hundreds of villages — far too coarse to explain one farmer's field. |
| **Climate risk is a moving target.** A crop that made sense a decade ago may no longer be the lowest-risk choice, but there's no mechanism translating a rainfall/temperature trend into "should I switch." | Weather apps and IMD bulletins report conditions, not decisions. |
| **Cash-crop alternatives are known by word-of-mouth or none at all.** A farmer might never hear that a crop thriving in the Negev desert or the Sahel — climatically similar to arid Rajasthan — could work on their own land. | There's no systematic way to search "what grows elsewhere under my conditions" without agronomic literature access most farmers don't have. |
| **Switching crops is risky, and nobody quantifies the trade-off.** Farmers weigh continuity against a new crop's promise with no structured way to compare them on the same footing. | Advisory is typically anecdotal ("my neighbor tried X") rather than scored against the plot's actual climate and vegetation history. |
| **Remote sensing data exists but is inaccessible.** Landsat/Sentinel imagery and IMD gridded climate data are free and public, but require GIS/remote-sensing expertise most farmers and even many extension officers don't have. | Raw STAC catalogs and gridded NetCDF files are not farmer-facing. |
| **Recommendations, when they exist, are opaque.** Even where an "expert system" exists, it rarely shows *why* — which matters for a farmer risking a season's income on the advice. | Black-box scoring erodes trust and prevents an extension officer from sanity-checking the logic. |

The system addresses each of these by doing, automatically and per-plot,
what would otherwise require a remote-sensing analyst, a climatologist, and
an agronomist collaborating on that one field: pull the plot's own 10-year
history, statistically characterize its trajectory, search a global
reference set of proven crops under matching conditions, score every
candidate transparently, and explain the result in plain language.

---

## 3. System Architecture

### 3.1 Layered view

```mermaid
flowchart TB
    subgraph L1["Layer 1 — Presentation"]
        A1[Leaflet Web Map<br/>dual basemap, bbox draw, village layer]
        A2[Weight Controls & Results Panel]
    end

    subgraph L2["Layer 2 — AOI Definition"]
        B1[Village GeoJSON Service<br/>45,012 Rajasthan villages]
        B2[Bounding Box Validator<br/>≤1 km² enforcement]
    end

    subgraph L3["Layer 3 — Data Acquisition"]
        C1[IMD Client<br/>rainfall + temperature, 1901/1951–present]
        C2[Planetary Computer Client<br/>Sentinel-2: NDVI/NDMI/EVI/SAVI]
        C3[Planetary Computer Client<br/>Landsat thermal: LST]
        C4[Offline Climatology<br/>seeded fallback, demo mode]
    end

    subgraph L4["Layer 4 — Analytics"]
        D1[Mann-Kendall Trend Test]
        D2[Sen's Slope Estimator]
        D3[Anomaly Z-Score]
    end

    subgraph L5["Layer 5 — Reasoning / Recommendation"]
        E1[Site Characterization]
        E2[Climate-Analog Candidate Generation]
        E3[Weighted Multi-Criteria Scoring]
        E4[Yield Estimation]
        E5[Narrative Synthesis — LLM or template]
    end

    A1 --> B1
    A1 --> B2
    B1 --> C1
    B2 --> C1
    C1 --> D1
    C2 --> D1
    C3 --> D1
    C4 -.fallback.-> D1
    D1 --> D2 --> D3 --> E1
    E1 --> E2 --> E3 --> E4 --> E5
    E5 --> A2
```

### 3.2 Component responsibilities

| Component | File | Responsibility |
|---|---|---|
| Web map | `frontend/app.js`, `index.html` | AOI capture (draw or village click), dual basemap rendering, weight sliders, results display |
| Village service | `backend/app/main.py` (`/api/villages`) | Serves pre-processed per-district GeoJSON, lazy-loaded to avoid shipping 180MB to the browser |
| AOI validator | `backend/app/main.py` (`_bbox_area_km2`) | Rejects hand-drawn boxes over 1 km²; exempts whole-village selections |
| IMD client | `backend/app/data_sources/imd_client.py` | Retrieves gridded daily rainfall (0.25°) and temperature (1°) for the AOI, 1901/1951–present |
| Planetary Computer client | `backend/app/data_sources/planetary_computer_client.py` | STAC search + per-scene NDVI/NDMI/EVI/SAVI and thermal-band LST, clipped to the AOI |
| Offline fallback | `backend/app/data_sources/offline_climatology.py` | Deterministic, AOI-seeded synthetic series matching the live schema, for demo/dev/CI use |
| Trend engine | `backend/app/analytics/trends.py` | Mann-Kendall test, Sen's slope, anomaly z-score, per parameter |
| Crop reference DB | `backend/app/recommendation/crop_db.py` | Traditional Rajasthan crops + global climate-analog cash crops with agro-climatic envelopes |
| Recommendation engine | `backend/app/recommendation/engine.py` | Site characterization → candidate generation → scoring → yield estimate |
| Narrative layer | `backend/app/recommendation/narrative.py` | Converts the structured decision trace into plain-language explanation |

### 3.3 Data flow, end to end

1. User draws a box or clicks a village → frontend sends a bounding box + optional weights to `POST /api/analyze`.
2. Backend validates AOI size, then requests a 10-year time series per parameter from either the live clients or the offline fallback.
3. Each parameter's series is run through `analytics/trends.py` — the output is not "here's the data" but "here's the trend, its statistical significance, its rate of change, and how anomalous this year is."
4. The recommendation engine compresses those trend summaries into a **site signature** (a small feature vector: mean rainfall, mean temperature, GDD proxy, trend directions, drying flag).
5. That signature is used twice: to admit climate-analog candidates from the global crop reference table, and to score every candidate (traditional + candidate) on five weighted criteria.
6. Each candidate also receives a yield estimate derived from where its expected NDVI would sit given the site's climate fit.
7. The full ranked list, plus the top pick and the best traditional option, is handed to the narrative layer, which explains the result in the terms a farmer would actually read.
8. The frontend renders the ranked list, the score breakdown, the site's trend statistics, and the narrative — the entire reasoning chain, not just a final number.

---

## 4. Why this is GeoAI, not a WebGIS tool

The distinction is not branding — it's a difference in what the system
*does* with the location a user selects.

| | Classic WebGIS | GeoAI Crop Advisor |
|---|---|---|
| **What happens after you select a location** | A stored or computed value is displayed (an NDVI raster value, a rainfall figure, a layer's attribute table) | Ten years of multiple parameters are statistically analyzed for *trend*, then reasoned over across five weighted criteria to produce a ranked decision |
| **Role of history** | Usually a single snapshot, or a slider between snapshots | The system explicitly tests whether the location is trending drier/hotter/greener using non-parametric trend statistics (Mann-Kendall, Sen's slope) — the decision changes based on the trend, not just the current value |
| **Candidate generation** | None — a WebGIS shows what you asked for | The system searches a reference space of crops proven under similar conditions elsewhere in the world and proposes candidates the user never queried for |
| **Output** | A map, a chart, a table | A ranked recommendation with an explicit, auditable scoring breakdown and a natural-language justification |
| **Reasoning transparency** | N/A — there is no reasoning step | Every score is decomposed into its five weighted components; the site characterization that drove candidate admission is shown |
| **Adaptivity** | Static computation given fixed formulas | User-adjustable weights change which criteria dominate the ranking — the system re-reasons, not just re-displays |
| **Generative output** | N/A | The final explanation is synthesized (via LLM when configured) from the structured facts, not templated boilerplate copy |

A useful test: **if you removed all the reasoning code and just showed the
raw NDVI/rainfall/temperature values for the selected polygon, would the
farmer's question — "should I switch crops?" — be answered?** No. That gap
between *display* and *decision* is exactly what Sections 3.1's Layer 4 and
Layer 5 exist to close, and it's why this qualifies as GeoAI: geospatial
data feeding an inference pipeline that plans (candidate search), reasons
(weighted multi-criteria scoring under trend constraints), predicts (yield
estimate), and communicates a decision — rather than a geospatial data
viewer.

---

## 5. AI Concepts Utilized

This section maps every AI/ML concept in the system to its concrete
implementation, so each claim is checkable against actual code rather than
being a label.

### 5.1 Time-series pattern recognition & statistical inference

**Where:** `backend/app/analytics/trends.py`

- **Mann-Kendall trend test** — a non-parametric hypothesis test (no
  assumption of a normal distribution, which climate data rarely satisfies)
  used to determine whether a 10-year series has a statistically
  significant monotonic trend, and in which direction. This is the same
  class of technique used in climate science and hydrology to detect
  long-term signal amid noisy annual data — pattern recognition applied to
  a spatiotemporal signal.
- **Sen's slope estimator** — a robust (outlier-resistant) estimate of the
  *rate* of the trend (mm/year for rainfall, °C/year for temperature),
  computed as the median of all pairwise slopes rather than a single
  least-squares fit, which is sensitive to the noise inherent in a 10-year
  agricultural climate record.
- **Anomaly scoring (z-score against historical baseline)** — flags
  whether the current year is unusual *for this specific plot's own
  history*, a form of unsupervised outlier detection relative to a learned
  (empirical) baseline rather than a fixed global threshold.

### 5.2 Feature engineering from remote sensing

**Where:** `backend/app/data_sources/planetary_computer_client.py`

NDVI, NDMI, EVI, and SAVI are not raw satellite bands — they are engineered
features, each a nonlinear combination of spectral bands designed to
isolate a specific physical signal (chlorophyll/greenness, moisture
content, atmospherically-corrected vegetation vigor, soil-adjusted
vegetation). Feature engineering of this kind — transforming raw sensor
input into features with higher predictive relevance to the target
question — is a foundational ML practice, here applied in its remote
sensing form. Land Surface Temperature, derived from calibrated Landsat
thermal-band radiance, is the thermal-domain equivalent.

### 5.3 Analog/case-based reasoning for candidate generation

**Where:** `backend/app/recommendation/engine.py::generate_candidates()`

Rather than a hardcoded regional crop list, candidate cash crops are
admitted by testing whether the AOI's derived climate signature (mean
rainfall, mean temperature) falls within a tolerance band of each
candidate crop's known-good agro-climatic envelope — envelopes drawn from
crops proven in analogous global regions (Negev desert, Sahel, Deccan
plateau). This is a form of **case-based / analog reasoning**: matching a
new situation against a library of known cases (crop-region pairings) by
similarity in feature space, conceptually the same principle behind
nearest-neighbor methods in machine learning, applied here as an explicit,
interpretable rule rather than a learned distance metric — an intentional
choice for early-stage auditability, with a clear upgrade path to a
learned similarity model (Section 7).

### 5.4 Multi-criteria decision analysis (weighted utility-based reasoning)

**Where:** `backend/app/recommendation/engine.py::score_candidates()`

Every candidate crop is scored as a weighted sum across five criteria
(climate fit, trend resilience, traditional continuity, water
sustainability, yield confidence), each independently computed and then
combined under user-adjustable weights. This is a classical AI decision-
theory pattern — a **utility-based agent** that ranks actions (crop
choices) by a weighted combination of attribute scores — the same
underlying principle behind AHP (Analytic Hierarchy Process) and other
multi-criteria decision frameworks used in agricultural and environmental
decision support. Making the weights user-adjustable and the breakdown
visible is what turns this from a black-box score into an interactive
reasoning tool.

### 5.5 Predictive modeling (yield estimation)

**Where:** `backend/app/recommendation/engine.py::estimate_yield()`

The current implementation is an interpretable proxy model: expected
peak-season NDVI (scaled by the computed climate fit score) is mapped to a
relative yield index, grounded in the well-established agronomic
correlation between vegetation index and crop yield. It is explicitly
built as the seam for a supervised learning upgrade — swapping in a
regression trained on historical district-level yield records (ICRISAT,
state Agriculture Department) against the same NDVI/rainfall features,
turning today's rule-based estimate into a learned one without touching
the rest of the pipeline.

### 5.6 Generative AI for grounded explanation synthesis

**Where:** `backend/app/recommendation/narrative.py`

When `ANTHROPIC_API_KEY` is configured, the final explanation is generated
by an LLM (Claude) constrained by a system prompt to reason **only** over
the structured output already computed by the deterministic pipeline — the
trend summary, the score breakdown, the yield estimate. This is a
retrieval/grounding pattern (structurally similar to RAG): the model is
not free-generating agronomic claims, it is synthesizing natural language
from facts it's handed, which keeps the generative layer's output
traceable to the numbers a user can independently verify. The template
fallback guarantees the app remains fully functional without any LLM
dependency.

### 5.7 Agentic, multi-stage pipeline design

**Where:** `backend/app/recommendation/engine.py::recommend()`

The recommendation isn't one function — it's an explicit chain of stages
(*characterize → generate candidates → score → estimate yield →
synthesize*), each consuming the previous stage's structured output. This
mirrors the perceive → reason → decide → communicate loop common to
agentic AI system design, deliberately kept as inspectable stages (each
returns its own structured artifact) rather than collapsed into a single
opaque function — a design choice made specifically so the system's
"thinking" is auditable end-to-end, as called for in the original
project brief.

### 5.8 Explainable AI (XAI) by construction

Every score in the system decomposes into its constituent parts (see the
`score_breakdown` field in the API response); every recommendation states
which traditional crop it's being compared against and by how much; every
climate-analog candidate carries the region its envelope was drawn from.
This wasn't retrofitted — it's why the pipeline was built as discrete
stages rather than a single scoring function; explainability here is an
architectural property, not a post-hoc report.

### 5.9 Summary table

| AI Concept | Technique | Module |
|---|---|---|
| Statistical trend inference | Mann-Kendall test, Sen's slope | `analytics/trends.py` |
| Unsupervised anomaly detection | Z-score vs. empirical baseline | `analytics/trends.py` |
| Feature engineering | NDVI/NDMI/EVI/SAVI/LST derivation | `data_sources/planetary_computer_client.py` |
| Analog / case-based reasoning | Climate-envelope similarity matching | `recommendation/engine.py` |
| Multi-criteria decision analysis | Weighted utility scoring | `recommendation/engine.py` |
| Predictive modeling | NDVI-grounded yield proxy (upgradeable to supervised regression) | `recommendation/engine.py` |
| Generative AI, grounded synthesis | LLM narrative constrained to structured facts | `recommendation/narrative.py` |
| Agentic pipeline design | Multi-stage perceive→reason→decide→communicate chain | `recommendation/engine.py` |
| Explainable AI | Full score decomposition, always returned | across API response |

---

## 6. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | Leaflet.js, Leaflet.draw, turf.js — no build step |
| Basemaps | Esri World Imagery (satellite), OpenTopoMap (topographic) |
| Backend | Python, FastAPI, Pydantic |
| Climate data | IMD gridded rainfall/temperature via IMDLIB |
| Remote sensing | Sentinel-2 L2A, Landsat Collection 2 L2 via Microsoft Planetary Computer STAC API |
| Geospatial processing | pyproj, shapely, odc-stac, rioxarray, xarray |
| Statistics | Custom Mann-Kendall / Sen's slope implementation (no heavy stats dependency) |
| Generative AI (optional) | Claude (Anthropic API) |

---

## 7. Current Limitations & AI Roadmap

Being direct about what's a starting point versus a finished system:

- **Candidate matching is rule-based, not learned.** The climate-analog
  admission test uses a fixed tolerance band. A natural evolution is a
  learned similarity function (e.g. a small embedding model or clustering
  over a larger reference database of global agro-climatic zones) trained
  to weight which climate dimensions matter most for analog quality.
- **Yield estimation is a proxy, not a trained model.** Swapping in a
  regression trained on historical district yield records is the single
  highest-value upgrade for prediction accuracy.
- **No spatial/deep learning yet.** A CNN-based land-cover or crop-type
  classifier over the Sentinel-2 time series (rather than mean-per-scene
  index values) would let the system detect what's *currently* growing in
  the AOI, not just infer conditions — closing the loop between observed
  and recommended cropping.
- **Weights are user-set, not learned.** A feedback loop (farmers reporting
  actual outcomes after following a recommendation) could support
  reinforcement-learning-style weight tuning over time, turning the static
  MCDA weights into an adaptive policy.
- **No automated zone delineation.** Agro-climatic zones are currently a
  fixed lookup; unsupervised clustering over the climate signature across
  all of Rajasthan could derive data-driven zones instead.

---

## 8. Conclusion

The system's map interface is the smallest part of what makes it useful.
The actual work happens in Layers 4 and 5: turning a decade of noisy
climate and satellite signal into a statistically defensible trend,
searching a reasoned candidate space rather than a fixed list, scoring
every option transparently under adjustable priorities, and explaining the
result in language a farmer can act on. That inference chain — not the
tile layer underneath it — is what makes this GeoAI.
