import json
import re
import itertools
import os
import pandas as pd

# ==================== PATHS ====================
INPUT_JSON = r"C:\Users\HP\Desktop\JJ\anti-political-dynasty\data\politicians.json"
OUT_CSV    = r"C:\Users\HP\Desktop\JJ\anti-political-dynasty\data\probabilistic_edges.csv"

# ==================== CONFIG ====================
# Geographic Tiers
TIER_GEO_BONUS = {1: 0.30, 2: 0.10, 3: 0.05, 4: 0.02} # 1=LGU, 2=Province, 3=Region, 4=National
SUFFIX_TOKENS = {"JR", "JR.", "SR", "SR.", "II", "III", "IV", "V", "VI"}

COMMON_SURNAMES = {
    "DELA CRUZ", "DELACRUZ", "REYES", "SANTOS", "GARCIA", "RAMOS", "MENDOZA",
    "BAUTISTA", "CASTILLO", "VILLANUEVA", "AQUINO", "CRUZ", "SANTIAGO",
    "GONZALES", "PEREZ", "RODRIGUEZ", "TORRES", "FLORES", "RIVERA",
    "DIAZ", "MARTINEZ", "AGUILAR", "NAVARRO", "MORALES", "DOMINGUEZ",
    "VILLAREAL", "MAGBANUA", "JAVIER", "TOLENTINO", "SALAZAR",
}

# ==================== HELPERS ====================
def normalize_name(name):
    if not name:
        return ""
    s = str(name).upper().strip()
    s = re.sub(r"[^A-Z\s]", " ", s)
    return " ".join(s.split())

def normalize_surname(name):
    s = normalize_name(name)
    return re.sub(r"\b(JR\.?|SR\.?|II|III|IV|V|VI)\b", "", s).strip()

def extract_suffix(first_name, middle_name, last_name):
    combined = f"{first_name} {middle_name} {last_name}".upper().replace(".", " ").split()
    found = [t for t in combined if t in SUFFIX_TOKENS]
    return found[-1] if found else ""

# ==================== CORE LOGIC ====================
def load_politicians(json_path):
    print(f"Loading JSON: {json_path}", flush=True)
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    nodes = []
    for pid, pol in data.items():
        province = ""
        city = ""
        region = ""
        
        # 1. Try to get location from their most recent election
        elections = pol.get("elections", [])
        if elections:
            latest = sorted(elections, key=lambda x: x.get("year", 0), reverse=True)[0]
            province = str(latest.get("province", "") or "").strip()
            city = str(latest.get("city", "") or "").strip()
            region = str(latest.get("region", "") or "").strip()
            
        # 2. Fallback: If election data was empty (e.g., Senators/Execs), use current_location
        if not province and not city and not region:
            loc = str(pol.get("current_location", "") or "").strip()
            if "," in loc:
                parts = [p.strip() for p in loc.split(",")]
                city = parts[0]
                province = parts[1] if len(parts) > 1 else ""
            else:
                province = loc
        
        # Determine geographic tier keys (safely)
        lgu_key = f"{province}|{city}" if city else province
        prov_key = f"{region.upper()} | {province.upper()}" if (province or region) else ""
        reg_key = region.upper() if region else ""

        # Prevent empty locations from accidentally grouping unrelated people nationally
        if not lgu_key: lgu_key = None
        if not prov_key or prov_key == " | ": prov_key = None
        if not reg_key: reg_key = None

        # Get a default full name if elections are empty
        full_name = f"{pol.get('last_name', '')}, {pol.get('first_name', '')}"
        if elections:
            full_name = elections[-1].get("full_name", full_name)

        nodes.append({
            "person_id": pid,
            "full_name": full_name,
            "first_name": normalize_name(pol.get("first_name", "")),
            "middle_name": normalize_surname(pol.get("middle_name", "")),
            "last_name": normalize_surname(pol.get("last_name", "")),
            "suffix": extract_suffix(pol.get("first_name", ""), pol.get("middle_name", ""), pol.get("last_name", "")),
            "lgu_key": lgu_key,
            "prov_key": prov_key,
            "reg_key": reg_key,
            "is_incumbent": pol.get("is_incumbent", False)
        })
    return nodes

def get_tier(a, b):
    # Check for None to prevent grouping empty strings
    if a["lgu_key"] and a["lgu_key"] == b["lgu_key"]:
        return 1
    if a["prov_key"] and a["prov_key"] == b["prov_key"]:
        return 2
    if a["reg_key"] and a["reg_key"] == b["reg_key"]:
        return 3
    return 4

def score_pair(a, b, tier):
    if a["person_id"] == b["person_id"]:
        return 0.0, "Same_Person", False

    last_a, last_b = a["last_name"], b["last_name"]
    mid_a, mid_b = a["middle_name"], b["middle_name"]
    first_a, first_b = a["first_name"], b["first_name"]
    sfx_a, sfx_b = a["suffix"], b["suffix"]

    same_last = bool(last_a) and last_a == last_b
    same_mid = bool(mid_a) and mid_a == mid_b and mid_a != last_a and mid_a != last_b
    same_first = bool(first_a) and first_a == first_b
    diff_first = bool(first_a) and bool(first_b) and first_a != first_b

    # Duplicate check
    if same_first and same_last and same_mid and not (sfx_a or sfx_b):
        return 0.0, "Duplicate_Record", False

    score = TIER_GEO_BONUS[tier]
    labels = [f"Tier{tier}"]

    if same_last:
        score += 0.30
        labels.append("Same_Last_Name")
    if same_mid:
        score += 0.25
        labels.append("Same_Middle")

    if same_last and same_mid:
        score += 0.25
        labels.append("Family_Boost")

    # Suffix chain (Parent-Child)
    suffix_chain = False
    if same_last and first_a and first_a == first_b:
        if (sfx_a or sfx_b) and sfx_a != sfx_b:
            suffix_chain = True
            score += 0.35
            labels.append("Suffix_Chain")

    # Interlock (Spouse)
    cross_a = bool(mid_a) and mid_a == last_b and last_a != last_b
    cross_b = bool(mid_b) and mid_b == last_a and last_a != last_b
    if cross_a and cross_b:
        score += 0.30
        labels.append("Bidirectional_Interlock")
    elif cross_a or cross_b:
        score += 0.15
        labels.append("Cross_Interlock")

    # Penalties
    if (tier >= 3 and same_last and not same_mid
            and (last_a in COMMON_SURNAMES or mid_a in COMMON_SURNAMES)):
        score -= 0.10
        labels.append("Common_Surname_Penalty")
    if same_first and not suffix_chain:
        score -= 0.10
        labels.append("Same_First_Penalty")

    score = max(0.0, min(0.99, score))
    
    # Ground truth (High confidence exact matches)
    is_gt = (
        (tier == 1 and same_last and same_mid and diff_first)
        or suffix_chain
        or (cross_a and cross_b)
    )

    return score, "+".join(labels), is_gt

def classify_relation(tech_label, is_gt):
    """Maps technical patterns to PH Civil Code Degrees."""
    if "Bidirectional_Interlock" in tech_label:
        return "Spouse", 1, "Affinity"
    if "Suffix_Chain" in tech_label:
        return "Parent_Child", 1, "Consanguinity"
    if "Family_Boost" in tech_label:
        return "Sibling", 2, "Consanguinity"
    if "Cross_Interlock" in tech_label:
        return "In_Law", 2, "Affinity"
    if "Same_Middle" in tech_label and "Same_Last" not in tech_label:
        return "Shared_Maternal_Line", 4, "Consanguinity" # Cousins
    if "Same_Last" in tech_label and "Same_Middle" not in tech_label:
        if is_gt:
            return "Distant_Kin", 3, "Consanguinity"
        return "Distant_Kin", 4, "Consanguinity"
    
    return "Unknown_Kin", 0, "Unknown"

# ==================== MAIN ====================
def main():
    nodes = load_politicians(INPUT_JSON)
    print(f"Loaded {len(nodes)} unique politicians.", flush=True)

    edges = []
    seen_pairs = set()

    def add_pair(a, b):
        key = tuple(sorted([a["person_id"], b["person_id"]]))
        if key in seen_pairs:
            return
        seen_pairs.add(key)

        tier = get_tier(a, b)
        prob, tech_label, is_gt = score_pair(a, b, tier)

        # Skip duplicates or extremely low confidence
        if "Same_First_Penalty" in tech_label and "Suffix_Chain" not in tech_label:
            return
        if not is_gt and prob < 0.50:
            return

        relation, degree, kin_type = classify_relation(tech_label, is_gt)

        edges.append({
            "edge_id": f"EDGE-{len(edges)+1:06d}",
            "person_a_id": a["person_id"],
            "person_b_id": b["person_id"],
            "relation_label": relation,
            "civil_degree": degree,
            "kinship_type": kin_type,
            "source_document": "Deterministic_Rule" if is_gt else "GNN_Inferred",
            "is_ground_truth": is_gt,
            "probability": round(1.0 if is_gt else prob, 3),
            "technical_label": tech_label
        })

    # 1. Tier 1 (Same LGU)
    print("  [T1] Within LGU...", flush=True)
    for _, group in itertools.groupby(sorted([n for n in nodes if n["lgu_key"]], key=lambda x: (x["lgu_key"], x["last_name"])), key=lambda x: (x["lgu_key"], x["last_name"])):
        rows = list(group)
        for a, b in itertools.combinations(rows, 2):
            add_pair(a, b)

    # 2. Tier 2 (Same Province, different LGU)
    print("  [T2] Within Province...", flush=True)
    for _, group in itertools.groupby(sorted([n for n in nodes if n["prov_key"]], key=lambda x: (x["prov_key"], x["last_name"])), key=lambda x: (x["prov_key"], x["last_name"])):
        rows = list(group)
        for a, b in itertools.combinations(rows, 2):
            if a["lgu_key"] != b["lgu_key"]:
                add_pair(a, b)

    # 3. Tier 3 (Same Region, different Province)
    print("  [T3] Within Region...", flush=True)
    for _, group in itertools.groupby(sorted([n for n in nodes if n["reg_key"]], key=lambda x: (x["reg_key"], x["last_name"])), key=lambda x: (x["reg_key"], x["last_name"])):
        rows = list(group)
        for a, b in itertools.combinations(rows, 2):
            if a["prov_key"] != b["prov_key"]:
                add_pair(a, b)

    # 4. Tier 4 (National - Same Last + Same Middle)
    print("  [T4] National (Strict)...", flush=True)
    for _, group in itertools.groupby(sorted(nodes, key=lambda x: (x["last_name"], x["middle_name"])), key=lambda x: (x["last_name"], x["middle_name"])):
        rows = list(group)
        if not rows[0]["middle_name"]:
            continue
        for a, b in itertools.combinations(rows, 2):
            if a["reg_key"] != b["reg_key"]:
                add_pair(a, b)

    # Save to CSV
    df = pd.DataFrame(edges)
    if not df.empty:
        os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
        df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
        print(f"\n✅ Generated {len(df)} edges.")
        print(f"Saved to: {OUT_CSV}")
        print("\n=== Degree Breakdown ===")
        print(df["civil_degree"].value_counts().sort_index().to_string())
        print("\n=== Relation Breakdown ===")
        print(df["relation_label"].value_counts().to_string())
    else:
        print("No edges generated.")

if __name__ == "__main__":
    main()