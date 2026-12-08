// app.js — Two-Tier Scenario Architecture (Actual Bills vs Hypothetical)

const DATASET_MODULES = {
  PN1: window.PN1Module,
  PN2: window.PN2Module,
  PN3: window.PN3Module,
};

const state = {
  dataset: "PN1",
  nodes: [],
  nodeById: new Map(),
  edges: [],
  positions: {},
  psgcNames: {},
  network: null,
  nodeDataSet: null,
  edgeDataSet: null,
  simData: null,
  simulation: null,
  scenarioCache: null,
  loading: false,
  activeScenario: "S1",
  physicsOn: true,
  removedNodes: new Set(),
  filters: { region: "all" },
};

let map = null;
let mapLayerGroup = null;
let scenarioChartInstance = null;

// ---------------------------------------------------------------------------
// 1. DATA & UTILITIES
// ---------------------------------------------------------------------------
async function fetchCSV(url) {
  const res = await fetch(`${url}?v=${Date.now()}`);
  if (!res.ok) throw new Error(`Failed to load ${url} (${res.status})`);
  const text = await res.text();
  return new Promise((resolve, reject) => {
    Papa.parse(text, {
      header: true, skipEmptyLines: true, dynamicTyping: false,
      complete: (r) => resolve(r.data),
      error: reject,
    });
  });
}

function getLocationName(psgcCode) {
  if (!psgcCode) return "National / Unspecified";
  const clean = String(psgcCode).trim();
  const regCode = clean.substring(0, 2);
  return state.psgcNames[clean] || state.psgcNames[clean + "0"] || REGIONS[regCode] || clean;
}

function buildKinshipFromEdges(edges) {
  const kinship = new Map();
  edges.forEach((e) => {
    if (!e.person_a_id || !e.person_b_id) return;
    kinship.set(pairKey(e.person_a_id, e.person_b_id), {
      relation: e.relation || e.relationship || e.rel_type || "kin",
      degree: parseInt(e.degree, 10) || 2,
    });
  });
  return kinship;
}

async function buildSimData(datasetKey) {
  const cfg = DATASETS[datasetKey];
  const kinship = buildKinshipFromEdges(state.edges);
  let terms = [];
  if (cfg.sim) {
    try {
      const [history, crosswalkRows, seatRows] = await Promise.all([
        fetchCSV(cfg.sim.history), fetchCSV(cfg.sim.crosswalk), fetchCSV(cfg.sim.seatMeta),
      ]);
      const perToPol = new Map();
      crosswalkRows.forEach((r) => {
        const per = r.per_id ?? r.person_id;
        const pol = r.pol_id ?? r.polId;
        if (per && pol) perToPol.set(String(per).trim(), String(pol).trim());
      });
      const seatMeta = new Map();
      seatRows.forEach((r) => { if (r.seat_id) seatMeta.set(r.seat_id, classifySeatId(r.seat_id)); });
      terms = buildTermRecords(history, perToPol, seatMeta);
    } catch (e) {
      console.warn(`[${datasetKey}] longitudinal history optional load skipped:`, e.message);
    }
  }
  return { kinship, terms };
}

function calculateGraphMetrics(nodes, edges) {
  if (!nodes || nodes.length === 0) return null;
  const adj = new Map();
  nodes.forEach((n) => adj.set(n.person_id, []));
  edges.forEach((e) => {
    if (adj.has(e.person_a_id) && adj.has(e.person_b_id)) {
      adj.get(e.person_a_id).push(e.person_b_id);
      adj.get(e.person_b_id).push(e.person_a_id);
    }
  });
  const visited = new Set();
  const components = [];
  nodes.forEach((n) => {
    if (!visited.has(n.person_id)) {
      const comp = [];
      const stack = [n.person_id];
      visited.add(n.person_id);
      while (stack.length) {
        const curr = stack.pop();
        comp.push(curr);
        (adj.get(curr) || []).forEach((neigh) => {
          if (!visited.has(neigh)) { visited.add(neigh); stack.push(neigh); }
        });
      }
      components.push(comp);
    }
  });
  components.sort((a, b) => b.length - a.length);
  const connectedCount = components.filter((c) => c.length > 1).reduce((acc, c) => acc + c.length, 0);
  const densityPct = ((connectedCount / nodes.length) * 100).toFixed(1);
  const multiNodeClans = components.filter((c) => c.length > 1);
  const avgClanSize = multiNodeClans.length > 0
    ? (connectedCount / multiNodeClans.length).toFixed(1) : "0.0";
  const topClans = multiNodeClans.slice(0, 4).map((comp) => {
    const surnameCounts = {};
    comp.forEach((id) => {
      const node = state.nodeById.get(id);
      const ln = String(node?.last_name || "").trim();
      if (ln.length > 1) surnameCounts[ln] = (surnameCounts[ln] || 0) + 1;
    });
    const topSurnames = Object.keys(surnameCounts)
      .sort((a, b) => surnameCounts[b] - surnameCounts[a]).slice(0, 2);
    return {
      size: comp.length,
      name: topSurnames.length > 0 ? `${topSurnames.join(" / ")} Clan` : "Kinship Network",
    };
  });
  return { densityPct, avgClanSize, topClans, totalClans: multiNodeClans.length };
}

// ---------------------------------------------------------------------------
// 2. VIEW ROUTING
// ---------------------------------------------------------------------------
function renderActiveView() {
  const viewMode = DATASETS[state.dataset]?.viewMode || "network";
  const graphDiv = document.getElementById("graph");
  const mapDiv = document.getElementById("map");
  const badge = document.getElementById("view-badge");

  renderLegend(viewMode);

  if (viewMode === "network") {
    mapDiv.style.display = "none";
    graphDiv.style.display = "block";
    badge.textContent = "🕸️ Kinship Network Graph";
    renderNetworkGraph();
  } else {
    if (state.network) { state.network.destroy(); state.network = null; }
    graphDiv.style.display = "none";
    mapDiv.style.display = "block";
    document.getElementById("empty-state").style.display = "none";
    badge.textContent = "🗺️ Regional Impact Map";
    renderRegionalMap();
  }
}

function renderLegend(viewMode) {
  const legend = document.getElementById("legend");
  if (!legend) return;
  if (viewMode === "network") {
    const items = ["President", "Vice_President", "Senator", "HOR_Member", "PARTYLIST"];
    legend.innerHTML = items.map((k) => {
      const m = POSITION_META[k];
      return `<div class="legend-item"><span class="legend-dot" style="background:${m.color}"></span>${m.label}</div>`;
    }).join("") + `<div class="legend-item"><span class="legend-dot" style="background:#e74c3c;border:2px solid #fff"></span>Disqualified</div>`;
  } else {
    const isSim = !!state.simulation;
    legend.innerHTML = isSim
      ? `<div class="legend-item"><span class="legend-dot" style="background:#c0392b"></span>High DQ Impact (&gt;60% of peak)</div>
         <div class="legend-item"><span class="legend-dot" style="background:#e67e22"></span>Moderate Impact</div>
         <div class="legend-item"><span class="legend-dot" style="background:#f1c40f"></span>Low Impact</div>`
      : `<div class="legend-item"><span class="legend-dot" style="background:#3498db"></span>Baseline Connected Incumbents (Click bubble to filter region)</div>`;
  }
}

// ---------------------------------------------------------------------------
// 3. KINSHIP NETWORK GRAPH
// ---------------------------------------------------------------------------
function renderNetworkGraph() {
  const container = document.getElementById("graph");
  const module = DATASET_MODULES[state.dataset];
  if (!container || !module) return;

  const dqSet = state.simulation?.disqualified || new Set();
  const flaggedKeys = state.simulation?.flaggedPairKeys || new Set();
  const { nodes, edges } = module.getFilteredGraph(state, dqSet);

  if (nodes.length === 0) {
    if (state.network) { state.network.destroy(); state.network = null; }
    document.getElementById("empty-state").style.display = "flex";
    return;
  }
  document.getElementById("empty-state").style.display = "none";

  const visNodes = nodes.map((n) => module.mapNode(n, state, dqSet));
  const visEdges = edges.map((e, idx) => module.mapEdge(e, idx, flaggedKeys));

  state.nodeDataSet = new vis.DataSet(visNodes);
  state.edgeDataSet = new vis.DataSet(visEdges);
  const options = module.getPhysicsOptions(true);

  if (state.network) {
    state.network.setData({ nodes: state.nodeDataSet, edges: state.edgeDataSet });
    state.network.setOptions(options);
    setTimeout(() => state.network.fit({ animation: true }), 500);
  } else {
    state.network = new vis.Network(
      container,
      { nodes: state.nodeDataSet, edges: state.edgeDataSet },
      options
    );
    state.network.on("stabilizationIterationsDone", () => {
      state.network.setOptions({ physics: { enabled: false } });
      state.network.fit({ animation: { duration: 800, easingFunction: "easeInOutQuad" } });
    });
    state.network.on("click", (params) => {
      if (params.nodes.length > 0) showNodeInfo(params.nodes[0]);
    });
  }
}

// ---------------------------------------------------------------------------
// 4. REGIONAL IMPACT MAP
// ---------------------------------------------------------------------------
function initMap() {
  if (map) return;
  map = L.map("map", { zoomControl: false }).setView([12.8797, 121.7740], 6);
  L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    { attribution: "Tiles &copy; Esri", maxZoom: 14 }
  ).addTo(map);
  L.control.zoom({ position: "bottomright" }).addTo(map);
  mapLayerGroup = L.layerGroup().addTo(map);
}

function getRegionalStats() {
  const dqSet = state.simulation?.disqualified || new Set();
  const regionData = {};
  state.nodes.forEach((n) => {
    const psgc = String(n.home_psgc || "").trim();
    const regCode = psgc.substring(0, 2);
    if (psgc.length < 2 || !REGION_CENTERS[regCode]) return;
    if (!regionData[regCode]) {
      regionData[regCode] = { code: regCode, name: REGIONS[regCode] || regCode, total: 0, dq: 0 };
    }
    regionData[regCode].total += 1;
    if (dqSet.has(n.person_id)) regionData[regCode].dq += 1;
  });
  return regionData;
}

function renderRegionalMap() {
  if (typeof L === "undefined") return;
  if (!map) initMap();
  mapLayerGroup.clearLayers();

  const isSim = !!state.simulation;
  const regionData = getRegionalStats();
  const selectedReg = state.filters.region;
  const entries = Object.values(regionData).filter((d) =>
    selectedReg === "all" ? true : d.code === selectedReg
  );
  const maxCount = Math.max(1, ...entries.map((d) => (isSim ? d.dq : d.total)));

  entries.forEach((data) => {
    const displayCount = isSim ? data.dq : data.total;
    if (isSim && displayCount === 0) return;
    const center = REGION_CENTERS[data.code];
    const ratio = displayCount / maxCount;
    let fillColor = "#3498db";
    if (isSim) {
      fillColor = ratio > 0.6 ? "#c0392b" : ratio > 0.25 ? "#e67e22" : "#f1c40f";
    }
    const radius = 28000 + Math.sqrt(ratio) * 67000;
    const circle = L.circle(center, {
      color: fillColor, fillColor, fillOpacity: 0.55, radius, weight: 2,
    }).addTo(mapLayerGroup);
    const shortName = data.name.split("—")[0].trim();
    const labelHtml = isSim
      ? `<strong>${shortName}</strong><br><span style="color:#ff7675;font-size:13px;">-${displayCount} DQ'd</span>`
      : `<strong>${shortName}</strong><br><span style="color:#74b9ff;font-size:12px;">${displayCount}</span>`;
    circle.bindTooltip(`<div style="text-align:center;color:#fff;">${labelHtml}</div>`, {
      permanent: true, direction: "center", className: "map-label",
    });
    circle.on("click", () => {
      const nextReg = state.filters.region === data.code ? "all" : data.code;
      state.filters.region = nextReg;
      document.getElementById("region-filter").value = nextReg;
      renderRegionalMap();
      returnToInfo();
    });
  });

  if (selectedReg !== "all" && REGION_CENTERS[selectedReg]) {
    map.setView(REGION_CENTERS[selectedReg], 8);
  } else {
    map.setView([12.8797, 121.7740], 6);
  }
  setTimeout(() => map.invalidateSize(), 150);
}

// ---------------------------------------------------------------------------
// 5. SIDEBAR DASHBOARD
// ---------------------------------------------------------------------------
function renderGenInfo() {
  const box = document.getElementById("info-box");
  const module = DATASET_MODULES[state.dataset];
  const { nodes, edges } = module ? module.getFilteredGraph(state, new Set()) : { nodes: [], edges: [] };
  const datasetLabel = DATASETS[state.dataset]?.label || state.dataset;
  const metrics = calculateGraphMetrics(nodes, edges);

  const clanHtml = metrics && metrics.topClans.length > 0
    ? `<div class="panel-card">
        <h4>Largest Kinship Clusters</h4>
        <ul class="panel-list">
          ${metrics.topClans.map((c, i) => `<li><span>${i + 1}. ${c.name}</span><span class="badge-red">${c.size} officials</span></li>`).join("")}
        </ul>
      </div>` : "";

  const grouped = { actual: [], hypothetical: [] };
  Object.entries(SCENARIOS).forEach(([key, sc]) => {
    grouped[sc.group].push(`<div class="scenario-card ${sc.group}">
        <div class="scenario-header">
          <span class="scenario-id">${key}</span>
          <span class="scenario-name">${sc.label}</span>
        </div>
        <div class="scenario-details">${sc.desc}</div>
        ${sc.reference ? `<div class="scenario-ref">${sc.reference}</div>` : ""}
      </div>`);
  });

  box.innerHTML = `
    <div class="info-section">
      <h3>Baseline: ${datasetLabel}</h3>
      <div class="metric-grid">
        <div class="metric-card">
          <div class="metric-value">${state.nodes.length.toLocaleString()}</div>
          <div class="metric-label">Total Officials</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${metrics ? metrics.densityPct : 0}%</div>
          <div class="metric-label">Dynasty Density</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${metrics ? metrics.avgClanSize : 0}</div>
          <div class="metric-label">Avg Clan Size</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${metrics ? metrics.totalClans : 0}</div>
          <div class="metric-label">Active Clans</div>
        </div>
      </div>
      ${clanHtml}
    </div>

    <div class="info-section" style="margin-top: 22px;">
      <h3>Policy Scenarios</h3>
      <div class="group-section-header actual">● Actual Bills — 20th Congress (${grouped.actual.length})</div>
      <div class="scenario-list">${grouped.actual.join("")}</div>
      <div class="group-section-header hypothetical">● Hypothetical Amendments (${grouped.hypothetical.length})</div>
      <div class="scenario-list">${grouped.hypothetical.join("")}</div>
    </div>
  `;
}

function renderSimSummary(result, axes) {
  const box = document.getElementById("info-box");
  const sc = SCENARIOS[state.activeScenario] || { label: "Custom Policy", group: "actual" };
  const s = result.summary;

  const regionalList = Object.values(getRegionalStats())
    .filter((r) => r.dq > 0).sort((a, b) => b.dq - a.dq).slice(0, 5);

  const regionalHtml = regionalList.length > 0
    ? `<div class="panel-card">
        <h4>Most Affected Regions (Click to Zoom)</h4>
        <ul class="panel-list">
          ${regionalList.map((r) => `
            <li class="clickable" onclick="focusRegion('${r.code}')">
              <span>${r.name}</span>
              <span class="badge-red">-${r.dq} DQ'd</span>
            </li>`).join("")}
        </ul>
      </div>` : "";

  const groupBadge = `<span class="scenario-id" style="background:${SCENARIO_GROUPS[sc.group].accent};">${sc.group.toUpperCase()}</span>`;

  box.innerHTML = `
    <div class="info-section">
      <h3>Ex-Ante Simulation Results</h3>
      <p class="dataset-desc" style="margin-bottom: 12px;">
        ${groupBadge} <strong>${state.activeScenario}: ${sc.label}</strong><br>
        k = ${axes.k} &middot; ${axes.temporal} &middot; ${(axes.jurisdiction || "").replace("_", " ")}<br>
        ${sc.reference ? `<em style="color:#7f8c8d;">${sc.reference}</em>` : ""}
      </p>

      <!-- NEW DIAGNOSTICS BLOCK -->
      <div style="background:#2c3e50; padding:10px; border-radius:4px; font-size:11px; margin-bottom:12px; color:#bdc3c7;">
        <strong>Diagnostic Data:</strong><br>
        Historical Terms Loaded: ${s.termsLoaded?.toLocaleString() || 0}<br>
        Prior Seat Holders Found: ${s.successionCandidates?.toLocaleString() || 0}
      </div>

      <div class="metric-grid">
        <div class="metric-card alert-card">
          <div class="metric-value">${s.disqualifiedCount.toLocaleString()}</div>
          <div class="metric-label">Officials Disqualified</div>
        </div>
        <div class="metric-card alert-card">
          <div class="metric-value">${s.dqRate}%</div>
          <div class="metric-label">Seat Vacancy Rate</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${s.simultaneousCount.toLocaleString()}</div>
          <div class="metric-label">Simultaneous Flags</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${s.successionCount.toLocaleString()}</div>
          <div class="metric-label">Succession Flags</div>
        </div>
      </div>

      <div class="impact-bar">
        <div class="impact-label">Incumbent Removal Rate: ${s.dqRate}%</div>
        <div class="impact-track">
          <div class="impact-fill" style="width: ${Math.min(100, s.dqRate)}%"></div>
        </div>
      </div>

      <div style="margin-top: 18px;">
        <h4 style="color:#95a5a6; font-size:11px; text-transform:uppercase;">Scenario Comparison — Actual vs Hypothetical</h4>
        <div class="chart-box">
          <canvas id="scenarioChart"></canvas>
        </div>
        <div class="legend" style="position:static; margin-top:6px; padding:4px 0; background:none; border:none; font-size:10px;">
          <div class="legend-item"><span class="legend-dot" style="background:${SCENARIO_GROUPS.actual.accent}"></span>Actual Bills</div>
          <div class="legend-item"><span class="legend-dot" style="background:${SCENARIO_GROUPS.hypothetical.accent}"></span>Hypothetical</div>
        </div>
      </div>

      ${regionalHtml}
    </div>

    <div style="margin-top: auto; padding-top: 18px;">
      <button onclick="clearSimulation()" class="btn-secondary" style="width:100%; padding:10px; border:1px solid #e74c3c; color:#e74c3c; background:transparent;">
        &larr; Clear Simulation Results
      </button>
    </div>
  `;

  drawScenarioChart();
}

function drawScenarioChart() {
  const ctx = document.getElementById("scenarioChart");
  if (!ctx || typeof Chart === "undefined") return;
  if (scenarioChartInstance) { scenarioChartInstance.destroy(); scenarioChartInstance = null; }

  if (!state.scenarioCache) {
    state.scenarioCache = {};
    Object.entries(SCENARIOS).forEach(([key, sc]) => {
      const res = runScenario(state, {
        temporal: sc.temporal,
        k: sc.k,
        jurisdiction: sc.jurisdiction,
        includePartyList: sc.includePartyList,
        officeScope: sc.officeScope || "all",
        successionGap: sc.successionGap || 3,
      });
      state.scenarioCache[key] = res.summary.disqualifiedCount;
    });
  }

  const labels = Object.keys(SCENARIOS);
  const dqCounts = labels.map((k) => state.scenarioCache[k] || 0);
  const groups = labels.map((k) => SCENARIOS[k].group);
  const bgColors = labels.map((k, i) => {
    const isActive = k === state.activeScenario;
    const base = groups[i] === "actual" ? "#3498db" : "#9b59b6";
    const active = groups[i] === "actual" ? "#5dade2" : "#c39bd3";
    return isActive ? active : base;
  });

  scenarioChartInstance = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Officials Disqualified",
        data: dqCounts,
        backgroundColor: bgColors,
        borderRadius: 4,
        borderWidth: labels.map((k) => k === state.activeScenario ? 2 : 0),
        borderColor: "#ffffff",
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      onClick: (_, elements) => {
        if (elements.length > 0) {
          const clickedKey = labels[elements[0].index];
          applyScenarioPreset(clickedKey);
          runSimulation();
        }
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => {
              const k = items[0].label;
              const sc = SCENARIOS[k];
              return `${k} [${sc.group.toUpperCase()}] — ${sc.label}`;
            },
            label: (item) => [
              `Disqualified: ${item.raw.toLocaleString()} officials`
            ],
          },
        },
      },
      scales: {
        y: { grid: { color: "#2c3e50" }, ticks: { color: "#95a5a6", font: { size: 10 } } },
        x: { grid: { display: false }, ticks: { color: "#ecf0f1", font: { weight: "bold", size: 10 } } },
      },
    },
  });
}

function showNodeInfo(nodeId) {
  const node = state.nodeById.get(nodeId);
  if (!node) return;
  const pos = state.positions[nodeId]?.position_type || "Unknown";
  const flagReasons = [];
  if (state.simulation?.flags) {
    state.simulation.flags.forEach((f) => {
      if (f.person_a.polId === nodeId || f.person_b.polId === nodeId) {
        const otherId = f.person_a.polId === nodeId ? f.person_b.polId : f.person_a.polId;
        const otherName = state.nodeById.get(otherId)?.full_name_clean || otherId;
        flagReasons.push(`<div class="flag-reason">
            <strong>${f.rule}</strong> with ${otherName}<br>
            <span style="color:#bdc3c7;font-size:11px;">Relation: ${f.relation} (Degree ${f.degree})</span>
          </div>`);
      }
    });
  }
  const flagHtml = state.simulation
    ? flagReasons.length > 0
      ? `<div class="panel-card" style="border-color:#e74c3c; background:rgba(231,76,60,0.1);">
           <h4 style="color:#e74c3c;">⚠ Statutory Violations</h4>
           ${flagReasons.join("")}
         </div>`
      : `<div class="panel-card" style="color:#2ecc71;">✔ Eligible — No dynasty conflict detected.</div>`
    : "";

  document.getElementById("info-box").innerHTML = `
    <div class="info-section">
      <h3>Official Profile</h3>
      <p style="font-size:16px; color:#ecf0f1; font-weight:700; margin-bottom:8px;">${node.full_name_clean || nodeId}</p>
      <p class="dataset-desc">Position: <strong style="color:#ecf0f1;">${pos}</strong></p>
      <p class="dataset-desc">Jurisdiction: <strong style="color:#ecf0f1;">${getLocationName(node.home_psgc)}</strong></p>
    </div>
    ${flagHtml}
    <div style="margin-top: auto; padding-top: 20px;">
      <button onclick="returnToInfo()" class="btn-secondary" style="width:100%; padding:10px;">
        &larr; Back to Dashboard
      </button>
    </div>
  `;
}

function focusRegion(regCode) {
  state.filters.region = regCode;
  document.getElementById("region-filter").value = regCode;
  renderActiveView();
}

function clearSimulation() {
  state.simulation = null;
  renderGenInfo();
  renderActiveView();
}

function returnToInfo() {
  if (state.simulation) renderSimSummary(state.simulation, state.simulation.axes);
  else renderGenInfo();
}

// ---------------------------------------------------------------------------
// 6. DATASET LOADING & SIMULATION
// ---------------------------------------------------------------------------
async function loadDataset(key) {
  const module = DATASET_MODULES[key];
  if (!module) return;
  state.dataset = key;
  state.simData = null;
  state.simulation = null;
  state.scenarioCache = null;
  state.loading = true;

  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.key === key);
  });
  document.getElementById("loading-text").textContent = `Loading ${DATASETS[key].label}...`;
  document.getElementById("loading").classList.remove("hidden");

  try {
    await module.loadData(state);
    state.nodeById = new Map(state.nodes.map((n) => [n.person_id, n]));
    state.simData = await buildSimData(key);
  } catch (err) {
    console.error(`Failed to load ${key}:`, err);
    document.getElementById("loading").classList.add("hidden");
    alert(`Could not load ${key}: ${err.message}`);
    state.loading = false;
    return;
  }

  const regionSelect = document.getElementById("region-filter");
  if (DATASETS[key].viewMode === "map") {
    regionSelect.style.display = "inline-block";
    populateRegionFilter();
  } else {
    regionSelect.style.display = "none";
    state.filters.region = "all";
  }

  renderActiveView();
  renderGenInfo();
  document.getElementById("loading").classList.add("hidden");
  state.loading = false;
}

function runSimulation() {
  if (state.loading || !state.simData) return;

  const sim = document.getElementById("axis-simultaneous").checked;
  const suc = document.getElementById("axis-succession").checked;
  const temporal = sim && suc ? "both" : sim ? "simultaneous" : suc ? "succession" : "none";

  const scenarioMeta = SCENARIOS[state.activeScenario] || {};

  const axes = {
    temporal,
    k: parseInt(document.getElementById("axis-degree").value, 10) || 4,
    jurisdiction: document.getElementById("axis-jurisdiction").value,
    includePartyList: document.getElementById("axis-partylist").checked,
    officeScope: scenarioMeta.officeScope || "all",
    successionGap: scenarioMeta.successionGap || 3,
  };

  const result = runScenario(state, axes);
  state.simulation = {
    ...result,
    axes,
    flaggedPairKeys: new Set(result.flags.map((f) => pairKey(f.person_a.polId, f.person_b.polId))),
  };

  document.getElementById("menu-modal").classList.add("hidden");
  renderActiveView();
  renderSimSummary(result, axes);
}

// ---------------------------------------------------------------------------
// 7. UI INITIALIZATION
// ---------------------------------------------------------------------------
function applyScenarioPreset(key) {
  const sc = SCENARIOS[key];
  if (!sc) return;

  state.activeScenario = key;

  document.querySelectorAll(".scenario-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.key === key);
  });

  document.getElementById("axis-simultaneous").checked = sc.temporal === "simultaneous" || sc.temporal === "both";
  document.getElementById("axis-succession").checked = sc.temporal === "succession" || sc.temporal === "both";
  document.getElementById("axis-partylist").checked = !!sc.includePartyList;
  document.getElementById("axis-degree").value = String(sc.k);
  document.getElementById("axis-jurisdiction").value = sc.jurisdiction;

  const groupMeta = SCENARIO_GROUPS[sc.group] || SCENARIO_GROUPS.actual;
  const banner = document.getElementById("scenario-desc-banner");
  banner.style.borderLeftColor = groupMeta.accent;
  banner.innerHTML = `<span class="scenario-id" style="background:${groupMeta.accent};">${key}</span>
    <strong>${sc.label}</strong> — ${sc.desc}
    ${sc.reference ? `<br><span class="scenario-ref">${sc.reference}</span>` : ""}`;
}

function buildScenarioGrid() {
  const grid = document.getElementById("scenario-grid");
  grid.innerHTML = "";

  const grouped = { actual: [], hypothetical: [] };
  Object.entries(SCENARIOS).forEach(([key, sc]) => {
    grouped[sc.group].push({ key, sc });
  });

  ["actual", "hypothetical"].forEach((groupKey) => {
    const items = grouped[groupKey];
    if (items.length === 0) return;

    const groupMeta = SCENARIO_GROUPS[groupKey];
    const groupEl = document.createElement("div");
    groupEl.className = `scenario-group ${groupKey}`;
    groupEl.innerHTML = `
      <div class="scenario-group-header">
        <span class="group-indicator"></span>
        <span>${groupMeta.label}</span>
        <span class="group-count">(${items.length} scenarios)</span>
      </div>
      <div class="scenario-grid"></div>
    `;

    const btnContainer = groupEl.querySelector(".scenario-grid");

    items.forEach(({ key, sc }) => {
      const btn = document.createElement("button");
      btn.className = `scenario-btn ${groupKey}` + (key === state.activeScenario ? " active" : "");
      btn.textContent = sc.shortLabel || key;
      btn.dataset.key = key;
      btn.dataset.group = groupKey;
      btn.title = `${sc.label} — ${sc.desc}`;
      btn.onclick = () => applyScenarioPreset(key);
      btnContainer.appendChild(btn);
    });

    grid.appendChild(groupEl);
  });

  applyScenarioPreset(state.activeScenario);
}

function populateRegionFilter() {
  const headerSel = document.getElementById("region-filter");
  headerSel.innerHTML = '<option value="all">All Regions (Nationwide)</option>';
  Object.entries(REGIONS)
    .filter(([code]) => code !== "19")
    .sort((a, b) => a[0].localeCompare(b[0]))
    .forEach(([code, name]) => {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = name;
      headerSel.appendChild(opt);
    });
}

function wireEvents() {
  document.getElementById("open-menu-btn").onclick = () =>
    document.getElementById("menu-modal").classList.remove("hidden");
  document.getElementById("close-menu-btn").onclick = () =>
    document.getElementById("menu-modal").classList.add("hidden");
  document.getElementById("run-btn").onclick = runSimulation;
  document.getElementById("region-filter").onchange = (e) => {
    state.filters.region = e.target.value;
    renderActiveView();
    returnToInfo();
  };
  document.querySelectorAll(".modal").forEach((m) => {
    m.addEventListener("click", (e) => {
      if (e.target === m) m.classList.add("hidden");
    });
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  wireEvents();
  buildTabs();
  buildScenarioGrid();
  try {
    const res = await fetch("data/psgc_names.json?v=" + Date.now());
    if (res.ok) state.psgcNames = await res.json();
  } catch (_) {}
  await loadDataset("PN1");
});

function buildTabs() {
  const container = document.getElementById("dataset-tabs");
  container.innerHTML = "";
  Object.keys(DATASETS).forEach((key, index) => {
    const btn = document.createElement("button");
    btn.className = "tab" + (index === 0 ? " active" : "");
    btn.textContent = DATASETS[key].label;
    btn.dataset.key = key;
    btn.onclick = () => loadDataset(key);
    container.appendChild(btn);
  });
}