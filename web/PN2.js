
/**
 * PN2.js — Dataset Module for Tier 2 (National + Local)
 */
window.PN2Module = {
    normalizePosition(posStr) {
        if (!posStr) return "Unknown";
        const upper = String(posStr).toUpperCase().trim().replace(/_/g, " ");

        if (upper.includes("VICE") && upper.includes("PRESIDENT")) return "Vice_President";
        if (upper.includes("PRESIDENT")) return "President";
        if (upper.includes("SENATOR")) return "Senator";
        if (upper.includes("REPRESENTATIVE") || upper.includes("CONGRESSMAN") || upper.includes("HOR")) return "HOR_Member";

        if (upper.includes("PARTYLIST") || upper.includes("PARTY LIST")) return "PARTYLIST";

        if (upper.includes("VICE GOVERNOR")) return "VICE GOVERNOR";
        if (upper.includes("GOVERNOR")) return "GOVERNOR";
        if (upper.includes("VICE MAYOR")) return "VICE MAYOR";
        if (upper.includes("MAYOR")) return "MAYOR";

        return "Unknown";
    },

    getRegionCode(regionStr) {
        if (!regionStr) return "00";
        const upper = regionStr.toUpperCase().trim();

        if (/\bREGION\s+(I|1)\b/.test(upper) || upper.includes("ILOCOS")) return "01";
        if (/\bREGION\s+(II|2)\b/.test(upper) || upper.includes("CAGAYAN VALLEY")) return "02";
        if (/\bREGION\s+(III|3)\b/.test(upper) || upper.includes("CENTRAL LUZON")) return "03";
        if (/\bREGION\s+(IV-A|4A)\b/.test(upper) || upper.includes("CALABARZON")) return "04";
        if (/\bREGION\s+(V|5)\b/.test(upper) || upper.includes("BICOL")) return "05";
        if (/\bREGION\s+(VI|6)\b/.test(upper) || upper.includes("WESTERN VISAYAS")) return "06";
        if (/\bREGION\s+(VII|7)\b/.test(upper) || upper.includes("CENTRAL VISAYAS")) return "07";
        if (/\bREGION\s+(VIII|8)\b/.test(upper) || upper.includes("EASTERN VISAYAS")) return "08";
        if (/\bREGION\s+(IX|9)\b/.test(upper) || upper.includes("ZAMBOANGA PENINSULA")) return "09";
        if (/\bREGION\s+(X|10)\b/.test(upper) || upper.includes("NORTHERN MINDANAO")) return "10";
        if (/\bREGION\s+(XI|11)\b/.test(upper) || upper.includes("DAVAO")) return "11";
        if (/\bREGION\s+(XII|12)\b/.test(upper) || upper.includes("SOCCSKSARGEN")) return "12";
        if (/\bREGION\s+(XIII|13)\b/.test(upper) || upper.includes("CARAGA")) return "16";
        if (/\bREGION\s+(XIV|14)\b/.test(upper) || upper.includes("CORDILLERA") || upper.includes("CAR")) return "14";
        if (/\bREGION\s+(XV|15)\b/.test(upper) || upper.includes("BARMM") || upper.includes("MUSLIM MINDANAO") || upper.includes("ARMM")) return "15";
        if (/\bREGION\s+(XVI|16)\b/.test(upper)) return "16";
        if (/\bREGION\s+(XVII|17)\b/.test(upper) || upper.includes("MIMAROPA")) return "17";
        if (upper.includes("NCR") || upper.includes("NATIONAL CAPITAL REGION")) return "13";

        return "00";
    },

    async loadData(state) {
        const cfg = DATASETS.PN2;

        console.log("[PN2] Loading edges from:", cfg.edges);
        const edges = await fetchCSV(cfg.edges);

        console.log("[PN2] Loading nodes from:", cfg.nodes);
        const nodesCSV = await fetchCSV(cfg.nodes);

        console.log("[PN2] Loading positions...");
        let positionsData = {};

        try {
            const posRes = await fetch(`data/PN2_positions.json?v=${Date.now()}`);
            if (posRes.ok) {
                positionsData = await posRes.json();
            }
        } catch (e) {
            console.warn("Could not load PN2_positions.json, defaulting to seat parsing.");
        }

        const nodes = [];
        const positions = {};

        for (const row of nodesCSV) {
            const posInfo = positionsData[row.person_id] || {};

            // Fallback: parse position from the seat column if JSON is missing it.
            let rawPos = posInfo.position_type;

            if (!rawPos && row.seat) {
                const seatStr = row.seat.toUpperCase();

                if (seatStr.includes("VICE GOVERNOR")) rawPos = "VICE GOVERNOR";
                else if (seatStr.includes("GOVERNOR")) rawPos = "GOVERNOR";
                else if (seatStr.includes("VICE MAYOR")) rawPos = "VICE MAYOR";
                else if (seatStr.includes("MAYOR")) rawPos = "MAYOR";
                else if (seatStr.includes("SENATOR")) rawPos = "Senator";
                else if (seatStr.includes("REPRESENTATIVE") || seatStr.includes("CONGRESSMAN")) rawPos = "HOR_Member";
                else rawPos = row.seat;
            }

            nodes.push({
                person_id: row.person_id,
                full_name_clean: row.full_name_clean,
                last_name: row.last_name,
                home_psgc: row.home_psgc,
                is_incumbent: row.is_incumbent === "True" || row.is_incumbent === true
            });

            positions[row.person_id] = {
                position_type: this.normalizePosition(rawPos),
                is_incumbent: posInfo.is_incumbent !== undefined
                    ? posInfo.is_incumbent
                    : row.is_incumbent === "True"
            };
        }

        state.nodes = nodes;
        state.edges = edges;
        state.positions = positions;
        state.removedNodes = new Set();
        state.simulation = null;

        this._processEdges(state);
    },

    mapNode(n, state, dqSet) {
        const posInfo = state.positions[n.person_id] || {};
        const posType = posInfo.position_type || "Unknown";

        const defaultMeta = {
            shape: "dot",
            size: 12,
            color: "#3498db",
            border: "#2980b9"
        };

        const posMeta = (
            typeof POSITION_META !== "undefined" && POSITION_META[posType]
        ) ? POSITION_META[posType] : defaultMeta;

        const isDQ = dqSet.has(n.person_id);
        const isIncumbent = posInfo.is_incumbent === true;
        const originalLabel = n.full_name_clean || n.person_id;

        return {
            id: n.person_id,
            label: originalLabel,
            originalLabel: originalLabel, // Store original label for zoom out/in
            title: `${originalLabel} | Position: ${posType} | Status: ${isIncumbent ? "Incumbent" : "Predecessor / Kin"}`,
            shape: posMeta.shape,
            size: isDQ ? posMeta.size + 5 : posMeta.size,
            color: isDQ
                ? { background: "#7f0000", border: "#e74c3c" }
                : { background: posMeta.color, border: posMeta.border },
            borderWidth: isDQ ? 3 : (isIncumbent ? 2 : 1),
            shapeProperties: { borderDashes: !isIncumbent },
            widthConstraint: { maximum: 100 },
            margin: 15,
            font: {
                color: "#ecf0f1",
                size: 10,
                strokeWidth: 3,
                strokeColor: "#0f1419",
                face: "arial"
            }
        };
    },

    // ... (keep mapEdge the same)

    getPhysicsOptions(physicsOn) {
        return {
            layout: {
                improvedLayout: true,
                randomSeed: 42
            },
            edges: {
                width: 1,
                smooth: false
            },
            physics: {
                enabled: physicsOn,
                solver: "barnesHut",
                barnesHut: {
                    gravitationalConstant: -3000,
                    centralGravity: 0.1,  // Reduced from 0.8 to stop pulling everything to the center
                    springLength: 200,    // Increased from 80 to spread nodes out
                    springConstant: 0.05, // Reduced from 0.1
                    damping: 0.5,
                    avoidOverlap: 1.0
                },
                stabilization: {
                    enabled: true,
                    iterations: 1500,
                    updateInterval: 25,
                    fit: true
                }
            },
            interaction: {
                hover: true,
                tooltipDelay: 100,
                hideEdgesOnDrag: true
            }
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
            smooth: false
        };
    },

    getFilteredGraph(state, dqSet) {
        // 1. Filter out removed edges and edges below the confidence threshold.
        const validEdges = state.edges.filter(e => {
            if (
                state.removedNodes.has(e.person_a_id) ||
                state.removedNodes.has(e.person_b_id)
            ) {
                return false;
            }

            const probability = Number.parseFloat(e.probability);

            if (Number.isFinite(probability) && probability < 0.45) {
                return false;
            }

            // Invalid edges without both endpoints cannot be displayed.
            if (!e.person_a_id || !e.person_b_id) {
                return false;
            }

            return true;
        });

        // 2. Determine which nodes are within the selected region.
        const regionCode = state.filters ? state.filters.region : "all";
        const regionScopeSet = new Set();

        state.nodes.forEach(n => {
            const posInfo = state.positions[n.person_id] || {};
            const posType = posInfo.position_type || "";
            
            // Force national officials to always be in scope
            const isNational = ["President", "Vice_President", "Senator"].includes(posType);

            const psgc = String(n.home_psgc || "");
            const reg = psgc.substring(0, 2);

            if (regionCode === "all" || reg === regionCode || isNational) {
                regionScopeSet.add(n.person_id);
            }
        });

        // 3. Keep edges only when both endpoints are in the selected region.
        const edges = validEdges.filter(e =>
            regionScopeSet.has(e.person_a_id) &&
            regionScopeSet.has(e.person_b_id)
        );

        // 4. Build the set of nodes that have at least one visible edge.
        const connectedIds = new Set();

        edges.forEach(e => {
            connectedIds.add(e.person_a_id);
            connectedIds.add(e.person_b_id);
        });

        // 5. Render only connected nodes.
        const nodes = state.nodes.filter(n =>
            connectedIds.has(n.person_id)
        );

        return { nodes, edges };
    },

    getPhysicsOptions(physicsOn) {
        return {
            layout: {
                improvedLayout: true,
                randomSeed: 42
            },
            edges: {
                width: 1,
                smooth: false
            },
            physics: {
                enabled: physicsOn,
                solver: "barnesHut",
                barnesHut: {
                    gravitationalConstant: -3000,
                    centralGravity: 0.8,
                    springLength: 80,
                    springConstant: 0.1,
                    damping: 0.5,
                    avoidOverlap: 1.0
                },
                stabilization: {
                    enabled: true,
                    iterations: 1500,
                    updateInterval: 25,
                    fit: true
                }
            },
            interaction: {
                hover: true,
                tooltipDelay: 100,
                hideEdgesOnDrag: true
            }
        };
    },

    _processEdges(state) {
        state.edges.forEach(e => {
            const prob = Number.parseFloat(e.probability);
            e.probability = Number.isNaN(prob) ? 1.0 : prob;
        });
    }
};
