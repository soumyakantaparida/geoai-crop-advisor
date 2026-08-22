// ---------- map setup ----------

const map = L.map("map", { zoomControl: true }).setView([26.9, 73.5], 7); // Rajasthan center

const satellite = L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
  { attribution: "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics", maxZoom: 19 }
);

const topo = L.tileLayer(
  "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
  { attribution: "Map data: © OpenStreetMap contributors, SRTM | Map style: © OpenTopoMap (CC-BY-SA)", maxZoom: 17 }
).addTo(map);

L.control.layers(
  { "Topographic": topo, "Satellite": satellite },
  {},
  { collapsed: false, position: "topright" }
).addTo(map);

L.control.scale({ imperial: false }).addTo(map);

// ---------- draw control (rectangle only, area-capped) ----------

const drawnItems = new L.FeatureGroup().addTo(map);

const drawControl = new L.Control.Draw({
  edit: { featureGroup: drawnItems, edit: false, remove: false },
  draw: {
    polygon: false, polyline: false, circle: false, marker: false, circlemarker: false,
    rectangle: { shapeOptions: { color: "#2f6b45", weight: 2 } },
  },
});
map.addControl(drawControl);

let currentAOI = null; // { bbox: {min_lon,min_lat,max_lon,max_lat}, isVillage: bool, name, district }
let villageLayer = null;

map.on(L.Draw.Event.CREATED, (e) => {
  const layer = e.layer;
  const gj = layer.toGeoJSON();
  const areaKm2 = turf.area(gj) / 1_000_000;

  if (areaKm2 > MAX_AOI_KM2 * 1.05) {
    setAoiStatus(
      `That box is ${areaKm2.toFixed(3)} km² — bigger than the ${MAX_AOI_KM2} km² limit. Draw a smaller box.`,
      true
    );
    return; // reject: don't add to map, don't set as AOI
  }

  drawnItems.clearLayers();
  clearVillageSelection();
  drawnItems.addLayer(layer);

  const bounds = layer.getBounds();
  currentAOI = {
    bbox: {
      min_lon: bounds.getWest(), min_lat: bounds.getSouth(),
      max_lon: bounds.getEast(), max_lat: bounds.getNorth(),
    },
    isVillage: false, name: null, district: currentDistrictName(),
  };
  setAoiStatus(`Custom box selected — ${areaKm2.toFixed(3)} km². Ready to analyze.`);
  enableAnalyze(true);
});

function clearVillageSelection() {
  if (villageLayer) villageLayer.resetStyle();
  villageLayer = null;
}

document.getElementById("clear-aoi-btn").addEventListener("click", () => {
  drawnItems.clearLayers();
  clearVillageSelection();
  currentAOI = null;
  setAoiStatus("No plot selected yet.");
  enableAnalyze(false);
  document.getElementById("clear-aoi-btn").disabled = true;
  hideResults();
});

function setAoiStatus(msg, warn = false) {
  const el = document.getElementById("aoi-status");
  el.textContent = msg;
  el.classList.toggle("warn", warn);
  document.getElementById("clear-aoi-btn").disabled = !currentAOI && !warn;
}

function enableAnalyze(on) {
  document.getElementById("analyze-btn").disabled = !on;
}

function currentDistrictName() {
  const sel = document.getElementById("district-select");
  return sel.options[sel.selectedIndex]?.dataset.districtName || null;
}

// ---------- backend health / mode badge ----------

async function checkHealth() {
  const badge = document.getElementById("mode-badge");
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    const data = await res.json();
    badge.textContent = data.data_mode === "live" ? "● live satellite/climate data" : "● demo data mode";
    badge.className = "badge " + (data.data_mode === "live" ? "live" : "demo");
  } catch (e) {
    badge.textContent = "⚠ backend unreachable — check API_BASE in config.js";
    badge.className = "badge error";
  }
}
checkHealth();

// ---------- district / village loading ----------

async function loadDistricts() {
  const sel = document.getElementById("district-select");
  try {
    const res = await fetch(`${API_BASE}/api/districts`);
    const districts = await res.json();
    sel.innerHTML = `<option value="">Select a district…</option>` + districts
      .sort((a, b) => a.district.localeCompare(b.district))
      .map(d => `<option value="${d.file}" data-district-name="${d.district}">${d.district} (${d.village_count} villages)</option>`)
      .join("");
  } catch (e) {
    sel.innerHTML = `<option value="">Could not load districts — is the backend running?</option>`;
  }
}
loadDistricts();

let currentVillageGeoJsonLayer = null;

document.getElementById("district-select").addEventListener("change", async (e) => {
  const file = e.target.value;
  if (!file) return;

  if (currentVillageGeoJsonLayer) {
    map.removeLayer(currentVillageGeoJsonLayer);
    currentVillageGeoJsonLayer = null;
  }

  const res = await fetch(`${API_BASE}/api/villages/${file}`);
  const geojson = await res.json();

  currentVillageGeoJsonLayer = L.geoJSON(geojson, {
    style: { color: "#4c9a63", weight: 1, fillOpacity: 0.05 },
    onEachFeature: (feature, layer) => {
      layer.bindTooltip(feature.properties.village, { sticky: true, className: "village-tooltip" });
      layer.on("mouseover", () => layer.setStyle({ weight: 2.5, fillOpacity: 0.25, color: "#1b3a2b" }));
      layer.on("mouseout", () => { if (layer !== villageLayer) layer.setStyle({ weight: 1, fillOpacity: 0.05, color: "#4c9a63" }); });
      layer.on("click", () => selectVillage(layer, feature));
    },
  }).addTo(map);

  map.fitBounds(currentVillageGeoJsonLayer.getBounds());
});

function selectVillage(layer, feature) {
  drawnItems.clearLayers(); // a village selection replaces any custom box
  clearVillageSelection();

  villageLayer = layer;
  layer.setStyle({ weight: 2.5, fillOpacity: 0.25, color: "#1b3a2b" });

  const bounds = layer.getBounds();
  currentAOI = {
    bbox: {
      min_lon: bounds.getWest(), min_lat: bounds.getSouth(),
      max_lon: bounds.getEast(), max_lat: bounds.getNorth(),
    },
    isVillage: true,
    name: feature.properties.village,
    district: feature.properties.district,
  };

  const areaHa = feature.properties.area_ha;
  setAoiStatus(
    `Village selected: ${feature.properties.village}` +
    (areaHa ? ` (~${(areaHa / 100).toFixed(2)} km² geographical area)` : "")
  );
  enableAnalyze(true);
  document.getElementById("clear-aoi-btn").disabled = false;
}

// ---------- weight sliders ----------

const WEIGHT_KEYS = ["climate_fit", "trend_resilience", "traditional_continuity", "water_sustainability", "yield_confidence"];
WEIGHT_KEYS.forEach((key) => {
  const slider = document.getElementById(`w-${key}`);
  const label = document.getElementById(`w-${key}-val`);
  slider.addEventListener("input", () => { label.textContent = `${slider.value}%`; });
});

function currentWeights() {
  const raw = {};
  WEIGHT_KEYS.forEach((key) => { raw[key] = parseFloat(document.getElementById(`w-${key}`).value); });
  return raw; // backend normalizes these itself
}

// ---------- analyze ----------

document.getElementById("analyze-btn").addEventListener("click", runAnalysis);

async function runAnalysis() {
  if (!currentAOI) return;
  const btn = document.getElementById("analyze-btn");
  const status = document.getElementById("analyze-status");
  btn.disabled = true;
  status.textContent = "Fetching climate/satellite history and scoring candidates…";

  try {
    const res = await fetch(`${API_BASE}/api/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        bbox: currentAOI.bbox,
        weights: currentWeights(),
        village_name: currentAOI.name,
        district: currentAOI.district,
        is_village_selection: currentAOI.isVillage,
      }),
    });

    if (!res.ok) {
      const err = await res.json();
      status.textContent = `Error: ${err.detail || res.statusText}`;
      btn.disabled = false;
      return;
    }

    const data = await res.json();
    renderResults(data);
    status.textContent = "";
  } catch (e) {
    status.textContent = `Request failed: ${e.message}`;
  }
  btn.disabled = false;
}

// ---------- results rendering ----------

function hideResults() {
  document.getElementById("results").classList.add("results-hidden");
  document.getElementById("results-content").innerHTML = "";
}

function trendClass(trend) {
  if (trend === "decreasing") return "trend-decreasing";
  if (trend === "increasing") return "trend-increasing";
  return "";
}

function renderResults(data) {
  const el = document.getElementById("results");
  const content = document.getElementById("results-content");
  el.classList.remove("results-hidden");

  const site = data.recommendation.site_characterization;
  const top = data.recommendation.top_recommendation;
  const trad = data.recommendation.best_traditional_option;
  const narrative = data.narrative;

  const candidateRows = data.recommendation.ranked_candidates.slice(0, 8).map((c, i) => `
    <div class="candidate-row ${i === 0 ? "top" : ""}">
      <div>
        <div class="name">${c.name}</div>
        <div class="cat">${c.category.replace("_", " ")} · ${c.season}</div>
      </div>
      <div class="score">${(c.composite_score_0_1 * 100).toFixed(0)}%</div>
    </div>
  `).join("");

  content.innerHTML = `
    <div class="rec-header">
      <div class="crop-name">${top.name}</div>
      <div class="crop-meta">${top.category.replace("_", " ")} · ${top.season} season · ~${top.requirements.duration_days} days</div>
      <span class="score-pill">Suitability ${(top.composite_score_0_1 * 100).toFixed(0)}% · Yield index ${top.yield_estimate.relative_yield_index_0_100}/100</span>
      ${data.recommendation.switch_recommended
        ? `<div class="hint" style="margin-top:8px;color:#b3452f;font-weight:600;">⇄ Switch recommended from ${trad ? trad.name : "traditional crop"}</div>`
        : `<div class="hint" style="margin-top:8px;color:#2f6b45;font-weight:600;">✓ Traditional crop remains competitive</div>`}
    </div>

    <div class="narrative-box">
      <span class="mode-tag">${narrative.mode === "llm" ? "AI-synthesized explanation" : "Explanation (template mode)"}</span>
      ${narrative.narrative}
    </div>

    <h3 class="section-title">10-year site characterization</h3>
    <div class="site-grid">
      <div class="stat-card"><div class="k">Avg rainfall</div><div class="v">${site.mean_annual_rainfall_mm} mm</div></div>
      <div class="stat-card"><div class="k">Avg temp</div><div class="v">${site.mean_temp_c} °C</div></div>
      <div class="stat-card"><div class="k">Rainfall trend</div><div class="v ${trendClass(site.rainfall_trend)}">${site.rainfall_trend}</div></div>
      <div class="stat-card"><div class="k">Vegetation trend</div><div class="v ${trendClass(site.vegetation_trend)}">${site.vegetation_trend}</div></div>
      <div class="stat-card"><div class="k">Sen's slope (rain)</div><div class="v">${site.rainfall_sen_slope_mm_per_year} mm/yr</div></div>
      <div class="stat-card"><div class="k">Data source</div><div class="v" style="font-size:11px;">${data.data_source}</div></div>
    </div>

    <h3 class="section-title">Ranked candidates (${data.recommendation.candidates_considered} evaluated)</h3>
    <div class="candidate-list">${candidateRows}</div>
  `;
}
