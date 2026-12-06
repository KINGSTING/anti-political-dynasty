// PN3.js — Intra-Local Municipal Module (pre-clustered for performance)
//
// Strategy: PN3 has ~17,805 officials. Rendering them raw with vis.js physics
// crashes the browser. This module pre-aggregates the kinship graph into
// dynasty clusters using union-find, then renders clusters (plus small
// singleton groups) on a static grid layout with physics disabled.

window.PN3Module = {
  // ---------------------------------------------------------------------------
  // Position normalization
  // ---------------------------------------------------------------------------
  normalizePosition(posStr) {
    if (!posStr) return "Unknown";
    const upper = String(posStr).toUpperCase().trim();

    if (upper.includes("PRES") || upper.includes("PRESIDENT")) return "President";
    if (upper.includes("VICE_PRESIDENT") || upper.includes("VP")) return "Vice_President";
    if (upper.includes("SENATOR") || upper.includes("SEN")) return "Senator";
    if (upper.includes("PARTY_LIST") || upper.includes("PL-") || upper.includes("DISTRICT_REP") || upper.includes("DIST-") || upper.includes("CONGRESS") || upper.includes("HOR_MEMBER")) return "HOR_Member";

    if (upper.includes("GOVERNOR") && !upper.includes("VICE")) return "Governor";
    if (upper.includes("VICE_GOVERNOR") || upper.includes("VICE GOVERNOR")) return "Vice_Governor";
    if (upper.includes("CITY_MAYOR") || (upper.includes("MAYOR") && upper.includes("CITY") && !upper.includes("VICE"))) return "City_Mayor";
    if (upper.includes("CITY_VICE_MAYOR")) return "City_Vice_Mayor";
    if (upper.includes("MUNICIPAL_MAYOR") || (upper.includes("MAYOR") && !upper.includes("VICE"))) return "Municipal_Mayor";
    if (upper.includes("MUNICIPAL_VICE_MAYOR") || upper.includes("VICE_MAYOR")) return "Municipal_Vice_Mayor";
    if (upper.includes("CITY_COUNCILOR")) return "City_Councilor";
    if (upper.includes("MUNICIPAL_COUNCILOR") || upper.includes("COUNCILOR")) return "Municipal_Councilor";

    return "Unknown";
  },

  // ---------------------------------------------------------------------------
  // Data loading
  // ---------------------------------------------------------------------------
  async loadData(state) {
    const cfg = DATASETS.PN3;
    const [nodes, edges] = await Promise.all([
      fetchCSV(cfg.nodes),
      fetchCSV(cfg.edges),
    ]);

    let seatMap = new Map();
    try {
      const seats = await fetchCSV(cfg.seats);
      seats.forEach((s) => {
        if (s.seat_id && s.position_type && s.seat_id !== "seat_id") {
          seatMap.set(s.seat_id, s.position_type);
        }
      });
    } catch (e) {
      console.warn("[PN3] seats file missing — falling back to CSV position_type");
    }

    let positions = {};
    try {
      positions = await (await fetch(`data/PN3_positions.json?v=${Date.now()}`)).json();
    } catch (e) {
      console.warn("[PN3] positions JSON missing — using CSV fallback");
    }

    state.nodes = nodes;
    state.edges = edges;

    nodes.forEach((n) => {
      if (!positions[n.person_id]) positions[n.person_id] = {};
      const rawPos =
        positions[n.person_id].position_type ||
        n.position_type ||
        seatMap.get(n.seat_id) ||
        n.seat_id ||
        "";
      positions[n.person_id].position_type = this.normalizePosition(rawPos);
    });

    state.positions = positions;
    state.removedNodes = new Set();
    state.simulation = null;
    state.clusterMembers = null; // invalidate any cached clusters

    this._processEdges(state);
  },

  // ---------------------------------------------------------------------------
  // Filtering (region scope + edge confidence + connectivity)
  // ---------------------------------------------------------------------------
  getFilteredGraph(state, dqSet) {
    const regionCode = state.filters.region;
    const regionScopeSet = new Set();

    state.nodes.forEach((n) => {
      const reg = (n.home_psgc || "").substring(0, 2);
      const pos = state.positions[n.person_id]?.position_type || "";
      const isNational = ["President", "Vice_President", "Senator", "HOR_Member"].includes(pos);

      if (isNational || regionCode === "all" || reg === regionCode) {
        regionScopeSet.add(n.person_id);
      }
    });

    const edges = state.edges.filter((e) => {
      if (state.removedNodes.has(e.person_a_id) || state.removedNodes.has(e.person_b_id)) return false;
      if (e.probability < 0.75) return false;
      return true;
    });

    const connectedIds = new Set();
    edges.forEach((e) => {
      connectedIds.add(e.person_a_id);
      connectedIds.add(e.person_b_id);
    });

    // Keep nodes that are either inside the region scope AND connected,
    // or that are external endpoints of an edge connecting to the region.
    const renderSet = new Set(regionScopeSet);
    edges.forEach((e) => {
      if (connectedIds.has(e.person_a_id) && regionScopeSet.has(e.person_b_id)) renderSet.add(e.person_a_id);
      if (connectedIds.has(e.person_b_id) && regionScopeSet.has(e.person_a_id)) renderSet.add(e.person_b_id);
    });

    const nodes = state.nodes.filter(
      (n) =>
        renderSet.has(n.person_id) &&
        connectedIds.has(n.person_id) &&
        !state.removedNodes.has(n.person_id)
    );

    return { nodes, edges };
  },

  // ---------------------------------------------------------------------------
  // Vis.js node/edge mappers (used for singletons)
  // ---------------------------------------------------------------------------
  mapNode(n, state, dqSet) {
    const posMeta = POSITION_META[state.positions[n.person_id]?.position_type] || POSITION_META.Unknown;
    const isDQ = dqSet.has(n.person_id);
    const label = n.full_name_clean || n.person_id;
    return {
      id: n.person_id,
      label: label,
      originalLabel: label, // preserved so the zoom handler can restore it
      shape: posMeta.shape,
      size: isDQ ? posMeta.size + 5 : posMeta.size,
      color: isDQ
        ? { background: "#7f0000", border: "#e74c3c" }
        : { background: posMeta.color, border: posMeta.border },
      borderWidth: isDQ ? 3 : 1,
      widthConstraint: { maximum: 95 },
      margin: 12,
      font: { color: "#ecf0f1", size: 10, strokeWidth: 3, strokeColor: "#0f1419", face: "arial" },
    };
  },

  mapEdge(e, idx, flaggedKeys) {
    const isFlagged = flaggedKeys.has(pairKey(e.person_a_id, e.person_b_id));
    return {
      id: `e${idx}`,
      from: e.person_a_id,
      to: e.person_b_id,
      color: isFlagged ? "#e74c3c" : "rgba(110, 140, 180, 0.4)",
      width: isFlagged ? 3 : 1,
      dashes: isFlagged,
      smooth: false,
    };
  },

  // ---------------------------------------------------------------------------
  // Physics options — only used if someone renders raw nodes (fallback path)
  // ---------------------------------------------------------------------------
  getPhysicsOptions(physicsOn) {
    return {
      layout: { improvedLayout: true, randomSeed: 42 },
      edges: { width: 1, smooth: false },
      physics: {
        enabled: physicsOn,
        solver: "barnesHut",
        barnesHut: {
          gravitationalConstant: -16000,
          centralGravity: 0.25,
          springLength: 150,
          springConstant: 0.04,
          damping: 0.09,
          avoidOverlap: 1.0,
        },
        stabilization: {
          enabled: true,
          iterations: 800,
          updateInterval: 25,
          fit: true,
        },
      },
      interaction: {
        hover: true,
        tooltipDelay: 100,
        hideEdgesOnDrag: true,
        zoomView: true,
        dragView: true,
      },
    };
  },

  // ---------------------------------------------------------------------------
  // PUBLIC ENTRY POINT — used by renderGraph()
  // ---------------------------------------------------------------------------
  // Returns { nodes, edges, physicsEnabled } where nodes are already positioned
  // and pinned. Never run physics on the result.
  //
  //   const { nodes, edges, physicsEnabled } = PN3Module.getRenderGraph(state, dqSet, flaggedKeys);
  //   options.physics.enabled = physicsEnabled; // false for clusters
    getRenderGraph(state, dqSet = new Set(), flaggedKeys = new Set()) {
    const { nodes, edges } = this.getFilteredGraph(state, dqSet);
    
    // HYBRID LOGIC: If the region is small, use normal physics.
    // If it's huge (like "All Regions"), cluster it.
    if (nodes.length < 400) {
      console.log(`[PN3] Rendering ${nodes.length} raw nodes with physics.`);
      const visNodes = nodes.map(n => this.mapNode(n, state, dqSet));
      const visEdges = edges.map((e, i) => this.mapEdge(e, i, flaggedKeys));
      return { nodes: visNodes, edges: visEdges, physicsEnabled: true };
    }

    // Otherwise, fallback to clustering
    const { nodes: visNodes, edges: visEdges } = this._buildClusterGraph(state, dqSet, flaggedKeys);
    const laidOut = this._computeStaticLayout(visNodes);
    return {
      nodes: laidOut,
      edges: visEdges,
      physicsEnabled: false,
    };
  },

  // ---------------------------------------------------------------------------
  // INTERNAL: Union-Find + cluster aggregation
  // ---------------------------------------------------------------------------
  _buildClusterGraph(state, dqSet = new Set(), flaggedKeys = new Set()) {
    const { nodes, edges } = this.getFilteredGraph(state, dqSet);

    if (nodes.length === 0) {
      state.clusterMembers = {};
      return { nodes: [], edges: [] };
    }

    // Adaptive threshold: bigger graph → higher cluster threshold
    // (fewer singletons, more aggregation → smaller vis dataset)
    const minClusterSize = nodes.length > 2000 ? 8
      : nodes.length > 500 ? 5
      : 3;

    // ---- Union-Find over the kinship graph ----
    const parent = {};
    nodes.forEach((n) => { parent[n.person_id] = n.person_id; });
    const find = (x) => (parent[x] === x ? x : (parent[x] = find(parent[x])));
    const union = (a, b) => {
      const ra = find(a), rb = find(b);
      if (ra !== rb) parent[ra] = rb;
    };

    edges.forEach((e) => {
      if (parent[e.person_a_id] !== undefined && parent[e.person_b_id] !== undefined) {
        union(e.person_a_id, e.person_b_id);
      }
    });

    // ---- Group nodes into connected components ----
    const components = new Map();
    nodes.forEach((n) => {
      const root = find(n.person_id);
      if (!components.has(root)) components.set(root, []);
      components.get(root).push(n);
    });

    // ---- Build vis nodes ----
    const nodeToCluster = {};
    const clusterMembers = {};
    const visNodes = [];

    for (const [root, members] of components.entries()) {
      if (members.length < minClusterSize) {
        // Render individual officials
        members.forEach((m) => {
          const visNode = this.mapNode(m, state, dqSet);
          visNodes.push(visNode);
          nodeToCluster[m.person_id] = m.person_id;
        });
        continue;
      }

      // ---- Render as a cluster bubble ----
      const clusterId = `c_${root}`;
      clusterMembers[clusterId] = members.map((m) => m.person_id);
      members.forEach((m) => { nodeToCluster[m.person_id] = clusterId; });

      // Dominant position for the label
      const posCount = {};
      members.forEach((m) => {
        const pos = state.positions[m.person_id]?.position_type || "Unknown";
        posCount[pos] = (posCount[pos] || 0) + 1;
      });
      const topPos = Object.entries(posCount).sort((a, b) => b[1] - a[1])[0]?.[0] || "Mixed";

      // Flag the cluster if any of its members got DQ'd by simulation
      const hasDQ = members.some((m) => dqSet.has(m.person_id));

      const labelText = `${members.length} officials\n${topPos}`;

      visNodes.push({
        id: clusterId,
        label: labelText,
        originalLabel: labelText,
        shape: "hexagon",
        size: 15 + Math.sqrt(members.length) * 4,
        color: hasDQ
          ? { background: "#4a1010", border: "#e74c3c" }
          : { background: "#2c3e50", border: "#3498db" },
        font: {
          color: "#ecf0f1",
          size: 11,
          strokeWidth: 3,
          strokeColor: "#0f1419",
          face: "arial",
        },
        borderWidth: hasDQ ? 4 : 3,
        _isCluster: true,
        _memberCount: members.length,
      });
    }

    // ---- Rebuild edges at cluster level (deduplicated) ----
    const edgeMap = new Map();
    edges.forEach((e) => {
      const ca = nodeToCluster[e.person_a_id];
      const cb = nodeToCluster[e.person_b_id];
      if (!ca || !cb || ca === cb) return;

      const key = ca < cb ? `${ca}|${cb}` : `${cb}|${ca}`;
      if (edgeMap.has(key)) return;

      const isFlagged = flaggedKeys.has(pairKey(e.person_a_id, e.person_b_id));
      edgeMap.set(key, {
        from: ca,
        to: cb,
        color: isFlagged ? "#e74c3c" : "rgba(110, 140, 180, 0.35)",
        width: isFlagged ? 3 : 1,
        dashes: isFlagged,
        smooth: false,
      });
    });

    // Cache for drill-down
    state.clusterMembers = clusterMembers;

    console.log(
      `[PN3] ${nodes.length} filtered nodes → ${visNodes.length} vis nodes ` +
      `(${Object.keys(clusterMembers).length} clusters, ${visNodes.length - Object.keys(clusterMembers).length} singletons)`
    );

    return {
      nodes: visNodes,
      edges: Array.from(edgeMap.values()),
    };
  },

  // ---------------------------------------------------------------------------
  // INTERNAL: Deterministic static grid layout (no physics required)
  // ---------------------------------------------------------------------------
  _computeStaticLayout(visNodes) {
    // Sort biggest clusters first so they land top-left (visual hierarchy)
    const sorted = visNodes.slice().sort((a, b) => {
      const sa = a._memberCount || 1;
      const sb = b._memberCount || 1;
      return sb - sa;
    });

    const cols = Math.max(8, Math.ceil(Math.sqrt(sorted.length)));
    const spacingX = 140;
    const spacingY = 130;

    return sorted.map((n, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      // Deterministic jitter so it doesn't look like a spreadsheet
      const jx = ((i * 37) % 20) - 10;
      const jy = ((i * 53) % 16) - 8;
      return {
        ...n,
        x: col * spacingX + jx,
        y: row * spacingY + jy,
        fixed: { x: true, y: true }, // pin — physics can't move it
      };
    });
  },

  // ---------------------------------------------------------------------------
  // Edge probability normalization
  // ---------------------------------------------------------------------------
  _processEdges(state) {
    state.edges.forEach((e) => {
      const prob = parseFloat(e.probability);
      e.probability = Number.isNaN(prob) ? 1.0 : prob;
    });
  },
};