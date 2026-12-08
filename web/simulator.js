// simulator.js — Pure Ex-Ante Legislative Rule Engine (No DOM dependencies)

const TERM_LENGTH = {
  SENATOR: 6, PRESIDENT: 6, VICE_PRESIDENT: 6,
  PARTY_LIST: 3, MEMBER_HOUSE_OF_REPRESENTATIVES: 3,
  GOVERNOR: 3, VICE_GOVERNOR: 3, BOARD_MEMBER: 3,
  CITY_MAYOR: 3, CITY_VICE_MAYOR: 3, CITY_COUNCILOR: 3,
  MAYOR: 3, VICE_MAYOR: 3, COUNCILOR: 3
};

function classifySeatId(seatId) {
  const s = (seatId || "").toUpperCase().replace(/-{2,}/g, "-").replace(/^-|-$/g, "");
  if (s.startsWith("PH-NAT-SEN") || s.startsWith("PH-SENATOR")) return { posClass: "SENATOR", geo: "PH", chamber: "SENATE" };
  if (s.startsWith("PH-NAT-PRES") || s.startsWith("PH-PRESIDENT")) return { posClass: "PRESIDENT", geo: "PH", chamber: "EXEC" };
  if (s.startsWith("PH-NAT-VP") || s.startsWith("PH-VICE_PRESIDENT")) return { posClass: "VICE_PRESIDENT", geo: "PH", chamber: "EXEC" };
  if (s.startsWith("PH-PL-") || s.startsWith("PH-PARTY_LIST")) return { posClass: "PARTY_LIST", geo: "PH", chamber: "HOUSE" };
  if (s.startsWith("PH-DIST-") || s.startsWith("PH-MEMBER_HOUSE") || s.startsWith("PH-REPRESENTATIVE")) {
    const parts = s.split("-");
    return { posClass: "MEMBER_HOUSE_OF_REPRESENTATIVES", geo: parts[2] || "", chamber: "HOUSE" };
  }
  const parts = s.split("-");
  if (parts.length >= 2) {
    return { posClass: parts[1], geo: parts[2] || "UNKNOWN", chamber: "LOCAL" };
  }
  return null;
}

function pairKey(a, b) {
  return a < b ? `${a}|${b}` : `${b}|${a}`;
}

function buildTermRecords(history, perToPol, seatMeta) {
  const out = [];
  for (const h of history) {
    if (String(h.is_winner).toLowerCase() !== "true") continue;
    const year = parseInt(h.election_year, 10);
    if (!year || year < 2000) continue;
    const pol = perToPol.get(h.person_id);
    if (!pol) continue;
    const seat = seatMeta.get(h.seat_id) || classifySeatId(h.seat_id);
    if (!seat || !seat.posClass) continue;
    const termLen = TERM_LENGTH[seat.posClass] || 3;
    out.push({
      personId: pol, perId: h.person_id, seatId: h.seat_id, posClass: seat.posClass,
      geo: seat.geo, chamber: seat.chamber, electionYear: year, termStart: year, termEnd: year + termLen,
    });
  }
  return out;
}

const BARANGAY_POSITION_RE = /barangay|punong|sk_|sangguniang[_\s]?kabataan/i;

function isOfficeInScope(posType, officeScope) {
  if (!officeScope || officeScope === "all" || officeScope === "include_barangay") return true;
  if (officeScope === "exclude_barangay") return !BARANGAY_POSITION_RE.test(String(posType || ""));
  return true;
}

function passesJurisdiction(nodeA, nodeB, posA, posB, jurisdiction) {
  if (!jurisdiction || jurisdiction === "nationwide_blanket") return true;

  const psgcA = String(nodeA?.home_psgc || "").trim();
  const psgcB = String(nodeB?.home_psgc || "").trim();
  
  const isNatA = /President|Vice|Senator|Party|HOR|Representative|Congressman|MEMBER_HOUSE/i.test(String(posA || ""));
  const isNatB = /President|Vice|Senator|Party|HOR|Representative|Congressman|MEMBER_HOUSE/i.test(String(posB || ""));

  if (jurisdiction === "same_lgu") {
    if (isNatA && isNatB) return true; 
    if (psgcA.length >= 6 && psgcB.length >= 6) return psgcA.substring(0, 6) === psgcB.substring(0, 6);
    return psgcA.length >= 4 && psgcA.substring(0, 4) === psgcB.substring(0, 4);
  }

  if (jurisdiction === "tiered_grid" || jurisdiction === "vertical_interlock") {
    if (isNatA || isNatB) return true;
    if (psgcA.length >= 4 && psgcB.length >= 4) return psgcA.substring(0, 4) === psgcB.substring(0, 4);
    return psgcA.substring(0, 2) === psgcB.substring(0, 2);
  }

  return true;
}

function runScenario(state, axes) {
  const flags = [];
  const disqualifiedSet = new Set();
  const seen = new Set();

  const jurisdiction = axes.jurisdiction || "vertical_interlock";
  const kLimit = Number(axes.k) || 2;
  const officeScope = axes.officeScope || "all";

  // Diagnostics tracking
  let termsLoaded = state.simData?.terms?.length || 0;
  let successionCandidates = 0;

  const isIncumbent = (id) => {
    const posInfo = state.positions[id];
    if (!posInfo) return false;
    const posStr = String(posInfo.position_type || "");
    if (/party/i.test(posStr)) return true;
    return posInfo.is_incumbent !== false;
  };

  // 1. SIMULTANEOUS
  if (axes.temporal === "simultaneous" || axes.temporal === "both") {
    state.edges.forEach((e) => {
      const a = e.person_a_id;
      const b = e.person_b_id;
      if (!isIncumbent(a) || !isIncumbent(b)) return;

      const link = state.simData?.kinship?.get(pairKey(a, b));
      if (!link || link.degree > kLimit) return;

      const posA = state.positions[a]?.position_type || "Unknown";
      const posB = state.positions[b]?.position_type || "Unknown";

      if (!isOfficeInScope(posA, officeScope) || !isOfficeInScope(posB, officeScope)) return;

      const isPartyListA = /party/i.test(String(posA || ""));
      const isPartyListB = /party/i.test(String(posB || ""));
      if (!axes.includePartyList && (isPartyListA || isPartyListB)) return;

      const nodeA = state.nodeById?.get(a);
      const nodeB = state.nodeById?.get(b);
      if (!passesJurisdiction(nodeA, nodeB, posA, posB, jurisdiction)) return;

      const key = `SIMULTANEOUS|${pairKey(a, b)}`;
      if (seen.has(key)) return;
      seen.add(key);

      flags.push({
        rule: "SIMULTANEOUS",
        person_a: { polId: a, positionClass: posA },
        person_b: { polId: b, positionClass: posB },
        relation: link.relation,
        degree: link.degree,
      });
    });
  }

  // 2. SUCCESSION
  if ((axes.temporal === "succession" || axes.temporal === "both") && state.simData?.terms?.length) {
    const target = state.simData.terms.filter((r) => r.termStart <= 2025 && 2025 <= r.termEnd);
    const gap = axes.successionGap || 3;

    for (const t of target) {
      if (!isOfficeInScope(t.posClass, officeScope)) continue;

      const prior = state.simData.terms.filter(
        (p) =>
          p.electionYear >= 2025 - gap &&
          p.electionYear < 2025 &&
          p.seatId === t.seatId &&
          p.personId !== t.personId
      );

      if (prior.length > 0) successionCandidates += prior.length;

      for (const p of prior) {
        if (!isOfficeInScope(p.posClass, officeScope)) continue;

        const link = state.simData.kinship.get(pairKey(t.personId, p.personId));
        if (!link || link.degree > kLimit) continue;

        const key = `SUCCESSION|${pairKey(t.personId, p.personId)}|${t.seatId}`;
        if (seen.has(key)) continue;
        seen.add(key);

        flags.push({
          rule: "SUCCESSION",
          person_a: { polId: p.personId, positionClass: p.posClass },
          person_b: { polId: t.personId, positionClass: t.posClass },
          relation: link.relation,
          degree: link.degree,
        });
      }
    }
  }

  // 3. APPLY PENALTY (Standard: Bar junior entrant)
  let simViolations = 0;
  let sucViolations = 0;

  for (const f of flags) {
    if (f.rule === "SUCCESSION") {
      sucViolations++;
      disqualifiedSet.add(f.person_b.polId);
    } else {
      simViolations++;
      disqualifiedSet.add(f.person_b.polId);
    }
  }

  const totalNodes = state.nodes.length || 1;
  const dqRate = ((disqualifiedSet.size / totalNodes) * 100).toFixed(1);

  return {
    flags,
    disqualified: disqualifiedSet,
    summary: {
      targetYear: 2025,
      totalOfficials: state.nodes.length,
      flaggedPairs: flags.length,
      simultaneousCount: simViolations,
      successionCount: sucViolations,
      disqualifiedCount: disqualifiedSet.size,
      dqRate,
      officeScope,
      jurisdiction,
      k: kLimit,
      temporal: axes.temporal,
      includePartyList: !!axes.includePartyList,
      termsLoaded: termsLoaded,
      successionCandidates: successionCandidates
    },
  };
}