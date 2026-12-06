import json
import re
from pathlib import Path
import pandas as pd


INPUT_PATH = Path(r"C:\Users\HP\Downloads\pcij_flourish_raw.json")
OUT_CLANS_CSV = Path("pcij_dynasties_2025_clean.csv")
OUT_CLANS_PARQUET = Path("pcij_dynasties_2025_clean.parquet")
OUT_CANDIDATES_CSV = Path("pcij_candidates_2025_long.csv")


def clean_text(val) -> str:
    if val is None:
        return ""
    text = str(val).replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_location(loc: str) -> str:
    loc = clean_text(loc)
    replacements = {
        "La Pinas": "Las Piñas",
        "Las Pinas": "Las Piñas",
        "San Jose Del MOnte": "San Jose del Monte",
    }
    for bad, good in replacements.items():
        loc = loc.replace(bad, good)
    return loc


def parse_candidates(raw_candidates: str) -> list[dict]:
    """
    Splits numbered candidate strings like:
    '1. Candidate A; 2. Candidate B' into structured records.
    """
    if not raw_candidates or not str(raw_candidates).strip():
        return []

    # Normalize newlines/semicolons and split before numbered items (e.g., '0.', '1.', '2.')
    text = str(raw_candidates).replace("\r", "\n").strip()
    # Insert a delimiter before numbered prefixes (start of string, after newline, semicolon, or space+digit+dot)
    parts = re.split(r"(?:^|\n|;|\s+)(?=\d+\.\s*)", text)

    parsed = []
    for part in parts:
        item = clean_text(part).rstrip(";.,")
        if not item:
            continue
        m = re.match(r"^(\d+)\.\s*(.+)$", item)
        if m:
            parsed.append({"item_num": int(m.group(1)), "candidate_desc": m.group(2).strip()})
        else:
            parsed.append({"item_num": None, "candidate_desc": item})
    return parsed


def main():
    with INPUT_PATH.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    rows = payload.get("rows", [])
    clan_records = []
    candidate_records = []

    for idx, entry in enumerate(rows, start=1):
        cols = entry.get("columns", [])
        raw_loc = cols[0] if len(cols) > 0 else ""
        raw_dynasty = cols[1] if len(cols) > 1 else ""
        raw_size = cols[2] if len(cols) > 2 else None
        raw_members = cols[3] if len(cols) > 3 else ""

        loc = normalize_location(raw_loc)
        dynasty = clean_text(raw_dynasty)
        reported_size = int(raw_size) if isinstance(raw_size, (int, float)) and pd.notna(raw_size) else pd.NA

        candidates = parse_candidates(raw_members)
        listed_count = len(candidates)

        # Data quality flags
        is_missing_loc = loc == ""
        is_missing_dynasty = dynasty == ""
        is_placeholder_only = pd.isna(reported_size) and listed_count == 0
        has_size_mismatch = (
            pd.notna(reported_size) and listed_count > 0 and int(reported_size) != listed_count
        )

        clan_records.append(
            {
                "row_id": idx,
                "city_province": loc if loc else pd.NA,
                "political_dynasty": dynasty if dynasty else pd.NA,
                "reported_size": reported_size,
                "listed_candidate_count": listed_count,
                "has_size_mismatch": has_size_mismatch,
                "is_placeholder_only": is_placeholder_only,
                "is_missing_loc": is_missing_loc,
                "is_missing_dynasty": is_missing_dynasty,
                "candidates_clean": " | ".join(c["candidate_desc"] for c in candidates) if candidates else pd.NA,
            }
        )

        for cand in candidates:
            candidate_records.append(
                {
                    "row_id": idx,
                    "city_province": loc if loc else pd.NA,
                    "political_dynasty": dynasty if dynasty else pd.NA,
                    "reported_size": reported_size,
                    "item_num": cand["item_num"],
                    "candidate_desc": cand["candidate_desc"],
                }
            )

    df_clans = pd.DataFrame(clan_records)
    df_clans["reported_size"] = df_clans["reported_size"].astype("Int64")

    df_candidates = pd.DataFrame(candidate_records)
    if not df_candidates.empty:
        df_candidates["reported_size"] = df_candidates["reported_size"].astype("Int64")
        df_candidates["item_num"] = df_candidates["item_num"].astype("Int64")

    # Save outputs
    df_clans.to_csv(OUT_CLANS_CSV, index=False, encoding="utf-8-sig")
    df_clans.to_parquet(OUT_CLANS_PARQUET, index=False)
    df_candidates.to_csv(OUT_CANDIDATES_CSV, index=False, encoding="utf-8-sig")

    # Summary diagnostics
    print(f"Total rows parsed:          {len(df_clans)}")
    print(f"Complete rows (with count): {df_clans['reported_size'].notna().sum()}")
    print(f"Incomplete/stub rows:       {df_clans['is_placeholder_only'].sum()}")
    print(f"Size vs. list mismatches:   {df_clans['has_size_mismatch'].sum()}")
    print(f"Total individual candidates:{len(df_candidates)}")
    print("\n--- Rows with Size vs. Listed Count Mismatch ---")
    mismatches = df_clans[df_clans["has_size_mismatch"]][
        ["row_id", "city_province", "political_dynasty", "reported_size", "listed_candidate_count"]
    ]
    print(mismatches.to_string(index=False))


if __name__ == "__main__":
    main()