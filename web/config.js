/**
 * Dataset, Geography, Position, and Scenario Configurations
 */

// Shared longitudinal files for succession & term-limit modeling across all tiers
const SHARED_SIM_FILES = {
  history:   "data/electoral_history.csv",
  crosswalk: "data/per_to_pol.csv",
};

const DATASETS = {
  PN1: {
    label: "National Only",
    viewMode: "network",
    description: "President, VP, Senators, House Representatives",
    nodes: "data/PN1_nodes.csv",
    edges: "data/PN1_edges.csv",
    seats: "data/PN1_seats.csv",
    sim: { ...SHARED_SIM_FILES, seatMeta: "data/PN1_seats.csv" },
  },
  PN2: {
    label: "National + Local",
    viewMode: "map",
    description: "National Officials ↔ Governors, Mayors & Vice Mayors",
    nodes: "data/PN2_nodes.csv",
    edges: "data/PN2_edges.csv",
    seats: "data/PN2_positions.json",
    sim: { ...SHARED_SIM_FILES, seatMeta: "data/PN1_seats.csv" },
  },
  PN3: {
    label: "Local Only",
    viewMode: "map",
    description: "Provinces, Cities, Municipalities — Intra-Local Officials",
    nodes: "data/PN3_nodes.csv",
    edges: "data/PN3_edges.csv",
    seats: "data/PN3_seats.csv",
    sim: { ...SHARED_SIM_FILES, seatMeta: "data/PN3_seats.csv" },
  },
};

const REGIONS = {
  "01": "Region I — Ilocos",
  "02": "Region II — Cagayan Valley",
  "03": "Region III — Central Luzon",
  "04": "Region IV-A — CALABARZON",
  "05": "Region V — Bicol",
  "06": "Region VI — Western Visayas",
  "07": "Region VII — Central Visayas",
  "08": "Region VIII — Eastern Visayas",
  "09": "Region IX — Zamboanga Peninsula",
  "10": "Region X — Northern Mindanao",
  "11": "Region XI — Davao",
  "12": "Region XII — SOCCSKSARGEN",
  "13": "NCR — Metro Manila",
  "14": "CAR — Cordillera",
  "15": "BARMM — Bangsamoro",
  "16": "Region XIII — Caraga",
  "17": "Region IV-B — MIMAROPA",
  "19": "BARMM — Bangsamoro",
};

const REGION_CENTERS = {
  "01": [17.6, 120.6],
  "02": [17.6, 121.8],
  "03": [15.3, 120.8],
  "04": [14.1, 121.3],
  "05": [13.4, 123.3],
  "06": [11.0, 122.5],
  "07": [10.3, 123.8],
  "08": [11.2, 125.0],
  "09": [7.8, 122.5],
  "10": [8.0, 124.9],
  "11": [7.1, 125.6],
  "12": [6.5, 124.8],
  "13": [14.6, 121.0],
  "14": [17.0, 121.0],
  "15": [6.9, 124.2],
  "16": [8.8, 125.5],
  "17": [12.0, 120.5],
  "19": [6.9, 124.2],
};

const POSITION_META = {
  President:       { shape: "star",         color: "#FFD700", border: "#B8860B", size: 26, label: "President" },
  Vice_President:  { shape: "star",         color: "#C0C0C0", border: "#808080", size: 24, label: "Vice President" },
  Senator:         { shape: "hexagon",      color: "#3B82F6", border: "#1D4ED8", size: 20, label: "Senator" },
  HOR_Member:      { shape: "triangle",     color: "#8B5CF6", border: "#5B21B6", size: 18, label: "Congressman" },
  PARTYLIST:       { shape: "square",       color: "#F59E0B", border: "#B45309", size: 16, label: "Party-List" },
  GOVERNOR:        { shape: "diamond",      color: "#DC2626", border: "#7F1D1D", size: 18, label: "Governor" },
  "VICE GOVERNOR": { shape: "diamond",      color: "#F97316", border: "#7C2D12", size: 16, label: "Vice Governor" },
  MAYOR:           { shape: "triangleDown", color: "#0D9488", border: "#115E59", size: 16, label: "Mayor" },
  "VICE MAYOR":    { shape: "triangleDown", color: "#06B6D4", border: "#0E7490", size: 14, label: "Vice Mayor" },
  Unknown:         { shape: "dot",          color: "#95A5A6", border: "#7F8C8D", size: 10, label: "Other Official" },
};

const SCENARIOS = {
  S1: {
    label: "HB 8389 Baseline",
    k: 2,
    temporal: "simultaneous",
    jurisdiction: "same_lgu",
    includePartyList: false,
    desc: "2nd civil degree; simultaneous holding only within the same LGU/chamber; Party-List exempt."
  },
  S2: {
    label: "HB 8389 + Succession",
    k: 2,
    temporal: "both",
    jurisdiction: "same_lgu",
    includePartyList: false,
    desc: "2nd civil degree; bans simultaneous holding and immediate succession within the same LGU/chamber."
  },
  S3: {
    label: "Senate Moderate (Vertical)",
    k: 2,
    temporal: "simultaneous",
    jurisdiction: "vertical_interlock",
    includePartyList: true,
    desc: "2nd civil degree; simultaneous ban extended across vertical national-local district interlocks."
  },
  S4: {
    label: "Senate Committee Standard",
    k: 2,
    temporal: "both",
    jurisdiction: "vertical_interlock",
    includePartyList: true,
    desc: "2nd civil degree; bans simultaneous & immediate succession across vertical interlocks + Party-List."
  },
  S5: {
    label: "Expanded Kinship (3rd Degree)",
    k: 3,
    temporal: "both",
    jurisdiction: "vertical_interlock",
    includePartyList: true,
    desc: "Extends prohibition to 3rd civil degree (uncles, aunts, nieces, nephews) with vertical interlock ban."
  },
  S6: {
    label: "Comprehensive Reform (4th Degree)",
    k: 4,
    temporal: "both",
    jurisdiction: "vertical_interlock",
    includePartyList: true,
    desc: "Extends prohibition to 4th civil degree (first cousins) across simultaneous & succession modes."
  },
  S7: {
    label: "Nationwide 2nd Degree",
    k: 2,
    temporal: "both",
    jurisdiction: "nationwide_blanket",
    includePartyList: true,
    desc: "2nd civil degree blanket ban across the entire Philippines regardless of LGU or jurisdiction."
  },
  S8: {
    label: "Maximalist Reform (SK Standard)",
    k: 4,
    temporal: "both",
    jurisdiction: "nationwide_blanket",
    includePartyList: true,
    successionGap: 6,
    desc: "4th civil degree nationwide blanket ban with a 1-term (6-year) cooling-off buffer."
  },
};