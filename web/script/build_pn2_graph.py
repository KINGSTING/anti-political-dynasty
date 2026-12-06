"""
Build PN2 political-dynasty graph data for national and local incumbents.

Inputs expected under data/:
  Provincial_incumbents.xlsx
  Municipal_incumbents.xlsx
  NLE_Winners_2004-2025.csv
  incumbent_data/HOR_members.txt
  incumbent_data/National_executive.txt
  incumbent_data/Senate_members.txt

Run from any directory:
  python build_pn2_graph.py

The script writes PN2_nodes.csv, PN2_edges.csv and PN2_positions.json into data/.
"""
from pathlib import Path
import json
import re
from difflib import SequenceMatcher
from collections import defaultdict
import pandas as pd

# ==================== CONFIG ====================
# This script is in the project root; data/ is beside it. If your script is
# stored elsewhere, set BASE_DIR to your project's data directory.

from pathlib import Path

# build_pn2_graph.py is inside web/script/
SCRIPT_DIR = Path(__file__).resolve().parent

# Go up: script -> web -> project root
PROJECT_DIR = SCRIPT_DIR.parent.parent

# Data folder is in the project root
BASE_DIR = PROJECT_DIR / "data"

WEB_DIR = PROJECT_DIR / "web"

PROVINCIAL_XLSX = BASE_DIR / "Provincial_incumbents.xlsx"
MUNICIPAL_XLSX = BASE_DIR / "Municipal_incumbents.xlsx"
NLE_CSV = BASE_DIR / "NLE_Winners_2004-2025.csv"

INCUMBENT_DIR = BASE_DIR / "incumbent_data"
HOR_TXT = INCUMBENT_DIR / "HOR_members.txt"
EXEC_TXT = INCUMBENT_DIR / "National_executive.txt"
SENATE_TXT = INCUMBENT_DIR / "Senate_members.txt"

OUT_NODES = WEB_DIR / "data/PN2_nodes.csv"
OUT_EDGES = WEB_DIR / "data/PN2_edges.csv"
OUT_POSITIONS = WEB_DIR / "data/PN2_positions.json"

CURRENT_YEAR = 2025


def clean(value):
    """Normalize text for matching while retaining readable words."""
    if value is None or pd.isna(value):
        return ""
    return " ".join(str(value).strip().split())


def norm(value):
    """Uppercase and remove punctuation for stable matching."""
    value = clean(value).upper()
    value = re.sub(r"[^A-Z0-9\s]", " ", value)
    return " ".join(value.split())


def _has_word(text, term):
    """
    Return True only if `term` appears as a whole token in `text`.

    Using substring matching here was causing two classes of bugs:
      * "REGION I" matched "REGION II" / "REGION III" / "REGION IV" / "REGION IX"
        because "REGION I" is a prefix of those labels.
      * "REGION 1" matched "REGION 10" / "REGION 11" / ... / "REGION 19" because
        "REGION 1" is a prefix of "REGION 10".."REGION 19".

    Word-boundary matching (\b) makes "REGION I" only match when followed by a
    non-word character (space, end-of-string), and "REGION 1" only match when
    the "1" is not followed by another digit.
    """
    if not term:
        return False
    return re.search(r"\b" + re.escape(term) + r"\b", text) is not None


def first_present(row, names, default=""):
    """Return the first non-empty field among possible column-name variants."""
    normalized = {norm(k): k for k in row.index}
    for name in names:
        key = normalized.get(norm(name))
        if key is not None and clean(row.get(key, "")):
            return clean(row.get(key, ""))
    return default


def normalize_position(value):
    """Map source labels to the position keys used by config.js."""
    p = norm(value)
    # Check vice positions before their base position.
    if "VICE PRESIDENT" in p or p in {"VP", "V P"}:
        return "Vice_President"
    if "PRESIDENT" in p:
        return "President"
    if "SENATOR" in p:
        return "Senator"
    if "PARTYLIST" in p or "PARTY LIST" in p:
        return "PARTYLIST"
    if "VICE GOVERNOR" in p:
        return "VICE GOVERNOR"
    if "GOVERNOR" in p:
        return "GOVERNOR"
    if "VICE MAYOR" in p:
        return "VICE MAYOR"
    if "MAYOR" in p:
        return "MAYOR"
    if any(term in p for term in (
        "CONGRESSMAN", "REPRESENTATIVE", "HOR MEMBER", "HOUSE MEMBER",
        "HOUSE OF REPRESENTATIVES", "MEMBER HOUSE"
    )):
        return "HOR_Member"
    return "OTHER"


def split_name(full_name):
    """
    Basic name splitter for the incumbent TXT files.
    Full name is retained separately; components support comparisons to NLE data.
    """
    text = clean(full_name)
    tokens = text.split()
    if not tokens:
        return "", "", "", ""

    suffixes = {"JR", "JR.", "SR", "SR.", "II", "III", "IV", "V"}
    suffix = ""
    if tokens and norm(tokens[-1]) in suffixes:
        suffix = tokens.pop()

    if len(tokens) == 1:
        return tokens[0], "", "", suffix
    if len(tokens) == 2:
        return tokens[0], "", tokens[1], suffix
    return tokens[0], " ".join(tokens[1:-1]), tokens[-1], suffix


def get_region_code(region_str="", province_str="", city_str=""):
    """
    Return PSGC region prefix when it can be inferred from supplied location.

    Uses whole-token matching to avoid prefix collisions such as
    "REGION I" vs "REGION II" and "REGION 1" vs "REGION 10".
    """
    s = norm(region_str)
    checks = [
        (("REGION I", "ILOCOS", "REGION 1"), "01"),
        (("REGION II", "CAGAYAN", "REGION 2"), "02"),
        (("REGION III", "CENTRAL LUZON", "REGION 3"), "03"),
        (("REGION IV A", "CALABARZON", "REGION 4A"), "04"),
        (("REGION IV B", "MIMAROPA", "REGION 4B"), "17"),
        (("REGION V", "BICOL", "REGION 5"), "05"),
        (("REGION VI", "WESTERN VISAYAS", "REGION 6"), "06"),
        (("REGION VII", "CENTRAL VISAYAS", "REGION 7"), "07"),
        (("REGION VIII", "EASTERN VISAYAS", "REGION 8"), "08"),
        (("REGION IX", "ZAMBOANGA", "REGION 9"), "09"),
        (("REGION X", "NORTHERN MINDANAO", "REGION 10"), "10"),
        (("REGION XI", "DAVAO", "REGION 11"), "11"),
        (("REGION XII", "SOCCSKSARGEN", "REGION 12"), "12"),
        (("REGION XIII", "CARAGA", "REGION 13"), "16"),
        (("NCR", "NATIONAL CAPITAL"), "13"),
        (("CORDILLERA", "CAR"), "14"),
        (("BARMM", "MUSLIM", "ARMM"), "15"),
    ]
    for terms, code in checks:
        if any(_has_word(s, term) for term in terms):
            return code

    p = norm(province_str)
    province_regions = {
        "01": ["ILOCOS NORTE", "ILOCOS SUR", "LA UNION", "PANGASINAN"],
        "02": ["BATANES", "CAGAYAN", "ISABELA", "NUEVA VIZCAYA", "QUIRINO"],
        "03": ["BATAAN", "BULACAN", "NUEVA ECIJA", "PAMPANGA", "TARLAC", "ZAMBALES", "AURORA"],
        "04": ["BATANGAS", "CAVITE", "LAGUNA", "QUEZON", "RIZAL"],
        "17": ["MARINDUQUE", "OCCIDENTAL MINDORO", "ORIENTAL MINDORO", "PALAWAN", "ROMBLON"],
        "05": ["ALBAY", "CAMARINES NORTE", "CAMARINES SUR", "CATANDUANES", "MASBATE", "SORSOGON"],
        "06": ["AKLAN", "ANTIQUE", "CAPIZ", "ILOILO", "NEGROS OCCIDENTAL", "GUIMARAS"],
        "07": ["BOHOL", "CEBU", "NEGROS ORIENTAL", "SIQUIJOR"],
        "08": ["BILIRAN", "EASTERN SAMAR", "LEYTE", "NORTHERN SAMAR", "SAMAR", "SOUTHERN LEYTE"],
        "09": ["ZAMBOANGA DEL NORTE", "ZAMBOANGA DEL SUR", "ZAMBOANGA SIBUGAY"],
        "10": ["BUKIDNON", "CAMIGUIN", "LANAO DEL NORTE", "MISAMIS OCCIDENTAL", "MISAMIS ORIENTAL"],
        "11": ["DAVAO DEL NORTE", "DAVAO DEL SUR", "DAVAO ORIENTAL", "DAVAO DE ORO", "DAVAO OCCIDENTAL"],
        "12": ["COTABATO", "SARANGANI", "SOUTH COTABATO", "SULTAN KUDARAT"],
        "16": ["AGUSAN DEL NORTE", "AGUSAN DEL SUR", "DINAGAT ISLANDS", "SURIGAO DEL NORTE", "SURIGAO DEL SUR"],
    }
    for code, provinces in province_regions.items():
        if p in provinces:
            return code

    # Several national TXT records only provide a city/province, not a region.
    c = norm(city_str)
    if c in {"MANILA", "QUEZON CITY", "CALOOCAN", "PASAY", "TAGUIG", "MAKATI",
             "MANDALUYONG", "MARIKINA", "PASIG", "PARANAQUE", "LAS PINAS",
             "MUNTINLUPA", "VALENZUELA", "MALABON", "NAVOTAS", "SAN JUAN"}:
        return "13"
    return "00"


def get_seat_key(person):
    """Create stable seat keys shared by incumbent and historical records."""
    pos = person["pos"]
    province = norm(person.get("province", ""))
    city = norm(person.get("city", ""))
    district = norm(person.get("district", ""))
    party = norm(person.get("party", ""))

    if pos in {"President", "Vice_President"}:
        return f"NATIONAL|{pos}"
    if pos == "Senator":
        # Senators are elected at-large, so there is no unique district seat.
        # Use surname to keep incumbents from overwriting one another and to
        # limit predecessor matching to the same family name.
        return f"NATIONAL|Senator|{norm(person.get('last', ''))}"
    if pos == "HOR_Member":
        # District is the best discriminator when present (e.g. 6TH DISTRICT).
        if district and district not in {"PARTY LIST", "PARTYLIST"}:
            return f"DISTRICT|{province}|{district}"
        return f"DISTRICT|{province}|{city}"
    if pos == "PARTYLIST":
        return f"PARTYLIST|{party}"
    if pos in {"GOVERNOR", "VICE GOVERNOR"}:
        return f"LOCAL|{province}|{pos}"
    if pos in {"MAYOR", "VICE MAYOR"}:
        return f"LOCAL|{province}|{city}|{pos}"
    return f"OTHER|{province}|{city}|{pos}"


def parse_txt(path):
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(f"Missing incumbent file: {path}")

    # Preserve quoted names and tolerate inconsistent field counts.
    df = pd.read_csv(
        path,
        sep=",",
        dtype=str,
        skipinitialspace=True,
        quotechar='"',
        engine="python",
        on_bad_lines="warn",
    ).fillna("")

    # Normalize column headings.
    df.columns = [str(col).strip() for col in df.columns]
    return df


def record_from_name(name, pos, province="", city="", district="", party="",
                     region="", year=CURRENT_YEAR, incumbent=True):
    first, middle, last, suffix = split_name(name)
    return {
        "first": norm(first),
        "middle": norm(middle),
        "last": norm(last),
        "suffix": norm(suffix),
        "full_name": clean(name),
        "pos": pos,
        "province": norm(province),
        "city": norm(city),
        "district": norm(district),
        "party": norm(party),
        "region_str": clean(region),
        "is_incumbent": bool(incumbent),
        "is_predecessor": not bool(incumbent),
        "year": int(year),
    }


def load_local_incumbents():
    incumbents = []
    for path in (PROVINCIAL_XLSX, MUNICIPAL_XLSX):
        if not path.exists():
            raise FileNotFoundError(f"Missing local incumbent workbook: {path}")
        df = pd.read_excel(path, dtype=str).fillna("")
        for _, row in df.iterrows():
            pos = normalize_position(first_present(row, ["Position", "Office", "Position Title"]))
            if pos not in {"GOVERNOR", "VICE GOVERNOR", "MAYOR", "VICE MAYOR"}:
                continue
            first = first_present(row, ["First Name", "First"])
            middle = first_present(row, ["Middle Name", "Middle"])
            last = first_present(row, ["Last Name", "Last", "Surname"])
            suffix = first_present(row, ["Suffix"])
            name = " ".join(x for x in [first, middle, last, suffix] if x)
            incumbents.append(record_from_name(
                name, pos,
                province=first_present(row, ["Province"]),
                city=first_present(row, ["City/Municipality", "City", "Municipality"]),
                region=first_present(row, ["Region", "Region Name"]),
            ))
    return incumbents


def load_national_incumbents():
    incumbents = []

    # President and Vice President: Name, Position, Location
    for _, row in parse_txt(EXEC_TXT).iterrows():
        pos = normalize_position(first_present(row, ["Position"]))
        if pos not in {"President", "Vice_President"}:
            continue
        location = first_present(row, ["Location"])
        incumbents.append(record_from_name(
            first_present(row, ["Name"]), pos,
            province=location, city=location
        ))

    # Senators: Name, Position, Location
    for _, row in parse_txt(SENATE_TXT).iterrows():
        pos = normalize_position(first_present(row, ["Position"]))
        if pos != "Senator":
            continue
        location = first_present(row, ["Location"])
        incumbents.append(record_from_name(
            first_present(row, ["Name"]), pos,
            province=location, city=location
        ))

    # House: Name, District, Province. Party-list rows use District=Party-list
    # and Province=party name (e.g. 4Ps, TINGOG).
    for _, row in parse_txt(HOR_TXT).iterrows():
        district_raw = first_present(row, ["District", "Seat", "Position"])
        province_raw = first_present(row, ["Province", "Party", "Party-list"])
        if norm(district_raw) in {"PARTY LIST", "PARTYLIST"}:
            incumbents.append(record_from_name(
                first_present(row, ["Name"]), "PARTYLIST",
                party=province_raw
            ))
        else:
            incumbents.append(record_from_name(
                first_present(row, ["Name"]), "HOR_Member",
                province=province_raw, district=district_raw
            ))
    return incumbents


def load_historical_nle():
    if not NLE_CSV.exists():
        raise FileNotFoundError(f"Missing historical election file: {NLE_CSV}")
    nle = pd.read_csv(NLE_CSV, low_memory=False, dtype=str).fillna("")
    # Flexible column lookup, because exported election datasets vary in naming.
    columns = {norm(c): c for c in nle.columns}

    def val(row, *names):
        for name in names:
            key = columns.get(norm(name))
            if key is not None and clean(row.get(key, "")):
                return clean(row.get(key, ""))
        return ""

    records = []
    for _, row in nle.iterrows():
        year_text = val(row, "Year", "Election Year")
        try:
            year = int(float(year_text))
        except (TypeError, ValueError):
            continue
        if year >= CURRENT_YEAR:
            continue

        pos = normalize_position(val(row, "Position", "Office", "Position Title"))
        if pos == "OTHER":
            continue

        name_parts = {
            "first": norm(val(row, "First Name", "First")),
            "middle": norm(val(row, "Middle Name", "Middle")),
            "last": norm(val(row, "Last Name", "Last", "Surname")),
            "suffix": norm(val(row, "Suffix")),
        }
        full_name = " ".join(x for x in [
            name_parts["first"], name_parts["middle"], name_parts["last"], name_parts["suffix"]
        ] if x)

        records.append({
            **name_parts,
            "full_name": full_name,
            "pos": pos,
            "province": norm(val(row, "Province")),
            "city": norm(val(row, "City", "Municipality", "City/Municipality")),
            "district": norm(val(row, "District", "Congressional District", "Seat")),
            "party": norm(val(row, "Party_List", "Party List", "Party-list", "Party")),
            "region_str": clean(val(row, "Region", "Region Name")),
            "is_incumbent": False,
            "is_predecessor": True,
            "year": year,
        })
    return records


def generate_id(year, counters):
    counters[year] = counters.get(year, 0) + 1
    return f"PH-{year}-{counters[year]:07d}"


def names_match(a, b):
    """
    Compare normalized names, allowing for nicknames embedded in full names.
    """
    if a.get("last") and b.get("last") and a["last"] != b["last"]:
        return False
        
    first_a = a.get("first", "").strip()
    first_b = b.get("first", "").strip()
    
    # Split full names into token sets for robust nickname matching
    tokens_a = set(a.get("full_name", "").split())
    tokens_b = set(b.get("full_name", "").split())
    
    if first_a and first_b and first_a != first_b:
        # Allow matching if one name is a nickname or substring of the other's full name
        # (e.g., "BONGBONG" in "FERDINAND BONGBONG ROMUALDEZ MARCOS JR")
        if first_a not in tokens_b and first_b not in tokens_a:
            return False
            
    return bool(a.get("last") and b.get("last"))


def build_graph():
    print("1. Loading local incumbents...")
    local_incumbents = load_local_incumbents()
    print(f"   -> {len(local_incumbents)} local incumbents")

    print("2. Loading national and House incumbents...")
    national_incumbents = load_national_incumbents()
    incumbents = local_incumbents + national_incumbents
    print(f"   -> {len(national_incumbents)} national/House incumbents")
    print(f"   -> {len(incumbents)} total incumbents")

    print("3. Loading historical election records...")
    historical = load_historical_nle()
    print(f"   -> {len(historical)} historical election records")

    # Keep the incumbent for each seat. If duplicates occur, the last record wins.
    incumbents_by_seat = {}
    for inc in incumbents:
        incumbents_by_seat[get_seat_key(inc)] = inc

    print("4. Matching predecessors to incumbent seats...")
    predecessors = []
    seen_seats = set()
    for hist in sorted(historical, key=lambda x: x["year"], reverse=True):
        key = get_seat_key(hist)
        if key not in incumbents_by_seat or key in seen_seats:
            continue
        inc = incumbents_by_seat[key]
        if names_match(hist, inc):
            continue
        # Avoid treating a different person as predecessor if the historical
        # record has no usable name components.
        if not hist.get("first") or not hist.get("last"):
            continue
        predecessors.append(hist)
        seen_seats.add(key)
    print(f"   -> {len(predecessors)} predecessor records")

    print("5. Writing node and position files...")
    all_people = [(p, True) for p in incumbents] + [(p, False) for p in predecessors]
    counters = {}
    node_records = []
    positions_json = {}
    for person, _ in all_people:
        person_id = generate_id(person["year"], counters)
        person["id"] = person_id

        full_name = person.get("full_name") or " ".join(
            x for x in [person["first"], person["middle"], person["last"], person["suffix"]] if x
        )
        region_code = get_region_code(
            person.get("region_str", ""), person.get("province", ""), person.get("city", "")
        )
        home_psgc = region_code + "00000000"

        pos = person["pos"]
        if pos == "PARTYLIST":
            seat_name = f"PARTYLIST - {person['party']}" if person.get("party") else "PARTYLIST"
        elif pos == "HOR_Member":
            district = person.get("district", "")
            location = person.get("province", "")
            seat_name = f"CONGRESSMAN - {district} - {location}".strip(" -")
        elif pos in {"President", "Vice_President", "Senator"}:
            seat_name = pos.upper()
        else:
            location = person.get("city") or person.get("province") or ""
            seat_name = f"{location} {pos}".strip(" ")

        node_records.append({
            "person_id": person_id,
            "full_name_clean": " ".join(norm(full_name).split()),
            "first_name": person["first"],
            "middle_name": person["middle"],
            "last_name": person["last"],
            "home_psgc": home_psgc,
            "is_incumbent": person["is_incumbent"],
            "is_predecessor": person["is_predecessor"],
            "seat": seat_name,
        })
        positions_json[person_id] = {
            "position_type": pos,
            "is_incumbent": person["is_incumbent"],
        }

    pd.DataFrame(node_records).to_csv(OUT_NODES, index=False)
    with OUT_POSITIONS.open("w", encoding="utf-8") as f:
        json.dump(positions_json, f, indent=2, ensure_ascii=False)
    print(f"   -> Saved {len(node_records)} nodes to {OUT_NODES}")
    print(f"   -> Saved {len(positions_json)} position records to {OUT_POSITIONS}")

    print("6. Generating predecessor/successor edges...")
    # Assign IDs to incumbents and predecessors using the same ordering as node creation.
    incumbent_ids = {id(p): p["id"] for p in incumbents}
    predecessor_ids = {id(p): p["id"] for p in predecessors}
    edges = []
    edge_pairs = set()

    # Pipeline A: connect a historical predecessor to the current incumbent
    # occupying the same seat. These are succession/name-match edges, not
    # automatically verified family relationships.
    for pred in predecessors:
        inc = incumbents_by_seat.get(get_seat_key(pred))
        if not inc:
            continue
        same_last = bool(pred.get("last")) and pred["last"] == inc.get("last")
        same_middle = bool(pred.get("middle")) and pred["middle"] == inc.get("middle")
        if not same_last:
            continue

        same_person = bool(pred.get("first")) and pred["first"] == inc.get("first")
        relation = "Term_Limit_Successor" if same_person else "Predecessor_Kin"
        probability = 1.0 if same_person else (0.95 if same_middle else 0.85)
        a_id, b_id = predecessor_ids[id(pred)], incumbent_ids[id(inc)]
        pair = tuple(sorted((a_id, b_id)))
        if pair in edge_pairs:
            continue
        edge_pairs.add(pair)
        edges.append({
            "edge_id": f"EDGE-{len(edges) + 1:06d}",
            "person_a_id": a_id,
            "person_b_id": b_id,
            "relation_label": relation,
            "probability": probability,
            "civil_degree": 1 if same_person else 2,
            "kinship_type": "Same_Person" if same_person else "Consanguinity",
            "source_document": "Rule_Based_GT" if same_person else "GNN_Inferred",
        })

    print("7. Generating incumbent-to-incumbent kinship candidate edges...")
    # Pipeline B: broad candidate discovery among current incumbents. These are
    # NOT confirmed family relationships. We combine fuzzy name evidence with
    # jurisdiction and historical-election evidence, then assign a confidence
    # tier and record the signals that contributed to the score.

    def sim(a, b):
        a, b = norm(a), norm(b)
        if not a or not b:
            return 0.0
        if a == b:
            return 1.0
        return SequenceMatcher(None, a, b).ratio()

    def region_for(person):
        return get_region_code(
            person.get("region_str", ""),
            person.get("province", ""),
            person.get("city", ""),
        )

    def location_evidence(a, b):
        """Return location score and readable evidence; don't equate location with kinship."""
        evidence = []
        score = 0.0
        city_a, city_b = norm(a.get("city", "")), norm(b.get("city", ""))
        prov_a, prov_b = norm(a.get("province", "")), norm(b.get("province", ""))
        dist_a, dist_b = norm(a.get("district", "")), norm(b.get("district", ""))
        reg_a, reg_b = region_for(a), region_for(b)

        if city_a and city_b and city_a == city_b:
            score += 0.28
            evidence.append("same_city_municipality")
        if prov_a and prov_b and prov_a == prov_b:
            score += 0.22
            evidence.append("same_province")
        if dist_a and dist_b and dist_a == dist_b:
            score += 0.22
            evidence.append("same_congressional_district")
        if reg_a != "00" and reg_a == reg_b:
            score += 0.10
            evidence.append("same_region")
        return min(score, 0.55), evidence

    def role_connection(a, b):
        """Small contextual boost when offices are locally related."""
        local_positions = {"GOVERNOR", "VICE GOVERNOR", "MAYOR", "VICE MAYOR", "HOR_Member"}
        if a.get("pos") == b.get("pos"):
            return 0.0, []
        a_local = a.get("pos") in local_positions
        b_local = b.get("pos") in local_positions
        if a_local and b_local:
            return 0.08, ["different_related_local_offices"]
        return 0.0, []

    # Build historical profiles for incumbents by finding election records with
    # compatible surname/name and overlapping location. This is supporting
    # context only; an election-history overlap is not proof of a family tie.
    history_by_surname = defaultdict(list)
    for hist in historical:
        if hist.get("last"):
            history_by_surname[norm(hist["last"])].append(hist)

    # Precompute historical location footprints per incumbent. This avoids
    # repeatedly scanning large historical surname groups for every pair.
    historical_profiles = {}
    def history_locations(person):
        key = id(person)
        if key not in historical_profiles:
            surname = norm(person.get("last", ""))
            records = history_by_surname.get(surname, [])
            locations = set()
            for hist in records:
                if not names_match(hist, person):
                    continue
                city = norm(hist.get("city", ""))
                province = norm(hist.get("province", ""))
                if city:
                    locations.add(("city", city))
                if province:
                    locations.add(("province", province))
            historical_profiles[key] = locations
        return historical_profiles[key]

    def has_shared_history_context(a, b):
        """Whether both incumbents have compatible historical records in one area."""
        locations_a = history_locations(a)
        locations_b = history_locations(b)
        return bool(locations_a.intersection(locations_b))

    # Candidate blocking: exact surname pairs plus close surname spellings.
    # Compare unique surnames for spelling variation, then build only plausible
    # blocks rather than running expensive fuzzy matching for every person pair.
    people_by_surname = defaultdict(list)
    for person in incumbents:
        surname = norm(person.get("last", ""))
        if surname:
            people_by_surname[surname].append(person)
    surnames = sorted(people_by_surname)
    surname_neighbors = {surname: {surname} for surname in surnames}
    for i, surname_a in enumerate(surnames):
        for surname_b in surnames[i + 1:]:
            if abs(len(surname_a) - len(surname_b)) > 2:
                continue
            ratio = sim(surname_a, surname_b)
            if ratio >= 0.88:
                surname_neighbors[surname_a].add(surname_b)
                surname_neighbors[surname_b].add(surname_a)

    candidate_count = 0
    confidence_counts = {"STRONG_CANDIDATE": 0, "MODERATE_CANDIDATE": 0, "WEAK_CANDIDATE": 0}
    seen_incumbent_pairs = set()
    for surname_a, group_a in people_by_surname.items():
        for surname_b in surname_neighbors[surname_a]:
            group_b = people_by_surname[surname_b]
            for person_a in group_a:
                for person_b in group_b:
                    if person_a is person_b:
                        continue
                    a_id = incumbent_ids[id(person_a)]
                    b_id = incumbent_ids[id(person_b)]
                    pair = tuple(sorted((a_id, b_id)))
                    if pair in seen_incumbent_pairs:
                        continue
                    seen_incumbent_pairs.add(pair)

                    first_a, first_b = norm(person_a.get("first", "")), norm(person_b.get("first", ""))
                    middle_a, middle_b = norm(person_a.get("middle", "")), norm(person_b.get("middle", ""))
                    last_a, last_b = norm(person_a.get("last", "")), norm(person_b.get("last", ""))
                    if not first_a or not first_b or not last_a or not last_b:
                        continue
                    # Same normalized full name is more likely a duplicate record
                    # than a family link; don't create a kinship candidate.
                    if first_a == first_b and last_a == last_b and (not middle_a or not middle_b or middle_a == middle_b):
                        continue

                    surname_similarity = sim(last_a, last_b)
                    if surname_similarity < 0.88:
                        continue
                    loc_score, loc_evidence = location_evidence(person_a, person_b)
                    role_score, role_evidence = role_connection(person_a, person_b)
                    first_similarity = sim(first_a, first_b)
                    middle_similarity = sim(middle_a, middle_b) if middle_a and middle_b else 0.0

                    evidence = []
                    score = 0.0
                    if surname_similarity == 1.0:
                        score += 0.38
                        evidence.append("exact_surname")
                    else:
                        score += 0.28 * surname_similarity
                        evidence.append("similar_surname_spelling")
                    # Middle-name agreement is useful but not mandatory. Missing
                    # middle names do not disqualify a pair.
                    if middle_a and middle_b and middle_similarity >= 0.80:
                        score += 0.12
                        evidence.append("compatible_middle_name")
                    elif middle_a and middle_b and middle_similarity < 0.50:
                        score -= 0.04
                        evidence.append("middle_name_mismatch")
                    # Distinct first names are expected among relatives; initials
                    # or close spellings add a small signal, not a hard requirement.
                    if first_a[:1] == first_b[:1]:
                        score += 0.03
                        evidence.append("compatible_first_initial")
                    elif first_similarity >= 0.80:
                        score += 0.04
                        evidence.append("similar_first_name")
                    score += loc_score
                    evidence.extend(loc_evidence)
                    score += role_score
                    evidence.extend(role_evidence)

                    # Historical-election context: give a small boost if both
                    # incumbents have matching historical records in a shared area.
                    if has_shared_history_context(person_a, person_b):
                        score += 0.12
                        evidence.append("shared_historical_election_context")

                    # Common surnames weaken the evidentiary value of the name.
                    if len(people_by_surname[last_a]) > 30 or len(people_by_surname[last_b]) > 30:
                        score -= 0.12
                        evidence.append("common_surname_penalty")

                    # Require at least some independent supporting context. Name
                    # similarity by itself is not enough to emit a kinship edge.
                    has_support = loc_score > 0 or "shared_historical_election_context" in evidence
                    if not has_support or score < 0.42:
                        continue

                    score = max(0.0, min(0.95, score))
                    if score >= 0.72:
                        confidence = "STRONG_CANDIDATE"
                    elif score >= 0.56:
                        confidence = "MODERATE_CANDIDATE"
                    else:
                        confidence = "WEAK_CANDIDATE"

                    candidate_count += 1
                    confidence_counts[confidence] += 1
                    edges.append({
                        "edge_id": f"EDGE-{len(edges) + 1:06d}",
                        "person_a_id": a_id,
                        "person_b_id": b_id,
                        "relation_label": "Possible_Incumbent_Kinship",
                        "probability": round(score, 3),
                        "confidence_level": confidence,
                        "evidence_summary": ";".join(dict.fromkeys(evidence)),
                        "civil_degree": "",
                        "kinship_type": "Potential_Consanguinity",
                        "source_document": "Name_Location_History_Candidate",
                    })

    print(f"   -> {candidate_count} incumbent-to-incumbent candidate edges")
    print("   -> Confidence tiers: " + ", ".join(f"{k}={v}" for k, v in confidence_counts.items()))

    pd.DataFrame(edges, columns=[
        "edge_id", "person_a_id", "person_b_id", "relation_label",
        "probability", "confidence_level", "evidence_summary", "civil_degree",
        "kinship_type", "source_document"
    ]).to_csv(OUT_EDGES, index=False)
    print(f"   -> Saved {len(edges)} edges to {OUT_EDGES}")
    print("\nDone. Refresh the app after running this script.")


if __name__ == "__main__":
    build_graph()