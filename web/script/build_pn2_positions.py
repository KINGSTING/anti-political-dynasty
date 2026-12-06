import os
import re
import json
import pandas as pd

# ==================== PATH CONFIGURATION ====================
BASE_DIR = r"C:\Users\HP\Desktop\JJ\anti-political-dynasty"

NODES_PATH = os.path.join(BASE_DIR, "PN2_national-subnational_level", "data", "national+subnational_nodes.csv")
WINNERS_PATH = os.path.join(BASE_DIR, "data", "2025_election_winners.txt")
PSGC_JSON_PATH = os.path.join(BASE_DIR, "web", "data", "psgc_names.json")
PSGC_EXCEL_PATH = os.path.join(BASE_DIR, "data", "PSGC-3Q-2026-Publication-Datafile.xlsx")

# Output files
OUT_CSV = os.path.join(BASE_DIR, "web", "data", "PN2_incumbents_enriched.csv")
OUT_JSON = os.path.join(BASE_DIR, "web", "data", "PN2_positions.json")

EXPECTED_WINNER_COLS = [
    "Last Name", "First Name", "Middle Name", "Middle Name Source", "Title",
    "Full Name", "Position", "Party", "Year", "Province", "City", "Region", "Sex", "Sex Source"
]


# ==================== HELPER FUNCTIONS ====================
def normalize_text(text):
    """Normalize string for robust name matching (uppercase, letters only)."""
    if not isinstance(text, str) or pd.isna(text):
        return ""
    text = text.upper().strip()
    text = re.sub(r'[^A-Z\s]', ' ', text)
    return " ".join(text.split())


def clean_psgc(code):
    """Standardize PSGC codes to 10-digit zero-padded string format."""
    if pd.isna(code):
        return ""
    code_str = str(code).split('.')[0].strip()
    if len(code_str) == 9:
        code_str = "0" + code_str
    return code_str


def clean_column_names(df):
    """Clean column names by removing BOM, quotes, and leading/trailing whitespace."""
    cleaned_cols = []
    for col in df.columns:
        c = str(col).replace('\ufeff', '').replace('"', '').replace("'", "").strip()
        cleaned_cols.append(c)
    df.columns = cleaned_cols
    return df


def get_column(df, target_names, default=""):
    """Find column in dataframe matching any of the target names (case/space insensitive)."""
    norm_map = {re.sub(r'[^a-z0-9]', '', str(c).lower()): c for c in df.columns}
    for target in target_names:
        key = re.sub(r'[^a-z0-9]', '', target.lower())
        if key in norm_map:
            return norm_map[key]
    return default


def load_winners_file(filepath):
    """Load winners dataset automatically handling presence or absence of header rows."""
    with open(filepath, "r", encoding="utf-8-sig", errors="ignore") as f:
        first_line = f.readline()
        delimiter = "\t" if "\t" in first_line else ("," if "," in first_line else r"\s+")

    df = pd.read_csv(filepath, sep=delimiter, header=None, dtype=str, encoding="utf-8-sig", engine="python")
    
    # Check if the first row is actually a header row
    first_row_str = " ".join([str(x).lower() for x in df.iloc[0]])
    if "last name" in first_row_str or "first name" in first_row_str or "position" in first_row_str:
        df.columns = [str(x).strip().replace('\ufeff', '').replace('"', '') for x in df.iloc[0]]
        df = df[1:].reset_index(drop=True)
    else:
        # Assign expected schema if file lacks headers
        df.columns = EXPECTED_WINNER_COLS[:len(df.columns)]

    return clean_column_names(df)


# ==================== MAIN WORKFLOW ====================
def main():
    print("1. Loading PSGC Location Data...")
    psgc_map = {}

    # A. Load JSON PSGC mapping
    if os.path.exists(PSGC_JSON_PATH):
        with open(PSGC_JSON_PATH, "r", encoding="utf-8-sig") as f:
            psgc_json = json.load(f)
            for code, name in psgc_json.items():
                psgc_map[clean_psgc(code)] = str(name).strip()
        print(f"   Loaded {len(psgc_map)} locations from psgc_names.json")

    # B. Load Excel PSGC Publication Datafile
    if os.path.exists(PSGC_EXCEL_PATH):
        try:
            excel_df = pd.read_excel(PSGC_EXCEL_PATH, dtype=str)
            excel_df = clean_column_names(excel_df)
            
            c_code = get_column(excel_df, ["10-digit PSGC", "PSGC", "Code"])
            c_name = get_column(excel_df, ["Name", "Jurisdiction", "Location"])
            c_corres = get_column(excel_df, ["Correspondence Code", "Correspondence"])

            if c_code and c_name:
                for _, row in excel_df.iterrows():
                    p_code = clean_psgc(row.get(c_code, ""))
                    p_name = str(row.get(c_name, "")).strip()
                    if p_code and p_name:
                        psgc_map[p_code] = p_name

                    if c_corres and pd.notna(row.get(c_corres)):
                        corres_code = clean_psgc(row.get(c_corres))
                        if corres_code:
                            psgc_map[corres_code] = p_name
            print(f"   Total PSGC entries after Excel merge: {len(psgc_map)}")
        except Exception as e:
            print(f"   Warning: Could not read PSGC Excel datafile: {e}")

    # 2. Load Politician Nodes
    print(f"\n2. Reading Politician Nodes: {NODES_PATH}")
    nodes_df = pd.read_csv(NODES_PATH, dtype=str, encoding="utf-8-sig")
    nodes_df = clean_column_names(nodes_df)

    # 3. Load 2025 Election Winners File
    print(f"3. Reading Election Winners Data: {WINNERS_PATH}")
    winners_df = load_winners_file(WINNERS_PATH)

    # Resolve column names dynamically
    col_last = get_column(winners_df, ["Last Name", "LastName", "Last_Name"])
    col_first = get_column(winners_df, ["First Name", "FirstName", "First_Name"])
    col_full = get_column(winners_df, ["Full Name", "FullName", "Full_Name"])
    col_pos = get_column(winners_df, ["Position", "Position Type", "Office"])
    col_party = get_column(winners_df, ["Party", "Political Party"])
    col_prov = get_column(winners_df, ["Province"])
    col_city = get_column(winners_df, ["City", "Municipality"])
    col_reg = get_column(winners_df, ["Region"])

    if not col_last or not col_first:
        raise KeyError(f"Could not locate 'Last Name' or 'First Name' in winners dataset. Found columns: {list(winners_df.columns)}")

    # Pre-calculate normalized search keys
    winners_df["norm_last"] = winners_df[col_last].apply(normalize_text)
    winners_df["norm_first"] = winners_df[col_first].apply(normalize_text)
    winners_df["norm_full"] = winners_df[col_full].apply(normalize_text) if col_full else ""

    # 4. Perform Matching & Enrichment
    print("\n4. Matching Politicians to Election Positions...")
    enriched_rows = []
    positions_json = {}

    col_node_pid = get_column(nodes_df, ["person_id", "id"])
    col_node_last = get_column(nodes_df, ["last_name", "last"])
    col_node_first = get_column(nodes_df, ["first_name", "first"])
    col_node_full = get_column(nodes_df, ["full_name_clean", "full_name"])
    col_node_psgc = get_column(nodes_df, ["home_psgc", "psgc"])

    for _, node in nodes_df.iterrows():
        pid = node[col_node_pid]
        n_last = normalize_text(node.get(col_node_last, ""))
        n_first = normalize_text(node.get(col_node_first, ""))
        n_full = normalize_text(node.get(col_node_full, ""))
        home_code = clean_psgc(node.get(col_node_psgc, ""))

        # Strategy 1: Exact Last Name + First Name match
        match = winners_df[
            (winners_df["norm_last"] == n_last) & 
            (winners_df["norm_first"] == n_first)
        ]

        # Strategy 2: Fallback to Substring Full Name matching
        if match.empty and col_full and n_last and n_first:
            match = winners_df[
                winners_df["norm_full"].apply(lambda w: n_last in w and n_first in w)
            ]

        is_incumbent = not match.empty
        matched_row = match.iloc[0] if is_incumbent else {}

        position = str(matched_row.get(col_pos, "Unknown")).strip() if is_incumbent and col_pos else "Unknown"
        party = str(matched_row.get(col_party, "")).strip() if is_incumbent and col_party else ""
        province = str(matched_row.get(col_prov, "")).strip() if is_incumbent and col_prov else ""
        city = str(matched_row.get(col_city, "")).strip() if is_incumbent and col_city else ""
        region = str(matched_row.get(col_reg, "")).strip() if is_incumbent and col_reg else ""

        # PSGC Location Name Lookup
        location_name = psgc_map.get(home_code, "")
        if not location_name:
            loc_parts = [p for p in [city, province, region] if p and str(p).lower() != "nan"]
            location_name = ", ".join(loc_parts) if loc_parts else "Unknown"

        enriched_rows.append({
            "person_id": pid,
            "full_name_clean": node.get(col_node_full, ""),
            "first_name": node.get(col_node_first, ""),
            "last_name": node.get(col_node_last, ""),
            "is_incumbent": is_incumbent,
            "position": position,
            "party": party,
            "province": province,
            "city": city,
            "region": region,
            "home_psgc": home_code,
            "location_name": location_name
        })

        positions_json[pid] = {
            "is_incumbent": is_incumbent,
            "position_type": position,
            "party": party,
            "home_psgc": home_code,
            "location_name": location_name,
            "province": province,
            "city": city,
            "region": region,
            "level": "National" if any(k in position.upper() for k in ["SENATOR", "PRESIDENT", "VICE"]) else "Subnational"
        }

    # 5. Output Results
    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    
    out_df = pd.DataFrame(enriched_rows)
    out_df.to_csv(OUT_CSV, index=False, encoding="utf-8")

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(positions_json, f, indent=2, ensure_ascii=False)

    print("\n================ SUCCESS ================")
    print(f"Total Politicians Processed: {len(out_df)}")
    print(f"Matched Incumbents: {out_df['is_incumbent'].sum()}")
    print(f"Saved CSV to:  {OUT_CSV}")
    print(f"Saved JSON to: {OUT_JSON}")


if __name__ == "__main__":
    main()