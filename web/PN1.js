// PN1.js
window.PN1Module = {
  async loadData(state) {
    const cfg = DATASETS.PN1;
    const [nodes, edges] = await Promise.all([
      fetchCSV(cfg.nodes),
      fetchCSV(cfg.edges)
    ]);

    let positions = {};
    try {
      positions = await (await fetch(`data/PN1_positions.json?v=${Date.now()}`)).json();
    } catch (e) {
      console.warn("PN1 positions missing, falling back to Unknown.");
    }

    state.nodes = nodes;
    state.edges = edges;
    state.positions = positions;
    state.removedNodes = new Set();
    state.simulation = null;

    this._processEdges(state);
  },

  getFilteredGraph(state, dqSet) {
    const edges = state.edges.filter(e =>
      !state.removedNodes.has(e.person_a_id) &&
      !state.removedNodes.has(e.person_b_id)
    );

    const connectedIds = new Set();
    edges.forEach(e => {
      connectedIds.add(e.person_a_id);
      connectedIds.add(e.person_b_id);
    });

    const nodes = state.nodes.filter(n =>
      connectedIds.has(n.person_id) &&
      !state.removedNodes.has(n.person_id)
    );

    return { nodes, edges };
  },

  mapNode(n, state, dqSet) {
    const posMeta = POSITION_META[state.positions[n.person_id]?.position_type] || POSITION_META.Unknown;
    const isDQ = dqSet.has(n.person_id);
    return {
      id: n.person_id, label: n.full_name_clean,
      shape: posMeta.shape, size: isDQ ? posMeta.size + 5 : posMeta.size,
      color: isDQ ? { background: "#7f0000", border: "#e74c3c" } : { background: posMeta.color, border: posMeta.border },
      borderWidth: isDQ ? 3 : 1,
      widthConstraint: { maximum: 95 }, margin: 12,
      font: { color: "#ecf0f1", size: 10, strokeWidth: 3, strokeColor: "#0f1419", face: "arial" }
    };
  },

  mapEdge(e, idx, flaggedKeys) {
    const isFlagged = flaggedKeys.has(pairKey(e.person_a_id, e.person_b_id));
    return {
      id: `e${idx}`, from: e.person_a_id, to: e.person_b_id,
      color: isFlagged ? "#e74c3c" : "rgba(110, 140, 180, 0.4)",
      width: isFlagged ? 3 : 1, dashes: isFlagged,
      smooth: false // <-- Changed to false for straight 1-line edges
    };
  },

  getPhysicsOptions(physicsOn) {
    return {
      layout: {
        improvedLayout: true,
        randomSeed: 42
      },
      edges: { width: 1, smooth: { type: "continuous" } },
      physics: {
        enabled: physicsOn, 
        solver: 'barnesHut',
        barnesHut: { 
          gravitationalConstant: -16000, 
          centralGravity: 0.25,          
          springLength: 150,             
          springConstant: 0.04,          
          damping: 0.09, // Standard friction allowing nodes to reach true equilibrium
          avoidOverlap: 1.0              
        },
        stabilization: {
          enabled: true,
          iterations: 1200,
          updateInterval: 25,
          fit: true
        }
      },
      interaction: { 
        hover: true, 
        tooltipDelay: 100, 
        hideEdgesOnDrag: true,
        zoomView: true,
        dragView: true
      }
    };
  },

  _processEdges(state) {
    state.edges.forEach(e => {
      let prob = parseFloat(e.probability);
      e.probability = isNaN(prob) ? 1.0 : prob;
    });
  }
};