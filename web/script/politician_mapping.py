import csv
import json
import re
import os
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional
import pandas as pd

# ==================== CONFIG ====================
BASE_DIR = r"C:\Users\HP\Desktop\JJ\anti-political-dynasty\data"
PN1_DIR = r"C:\Users\HP\Desktop\JJ\anti-political-dynasty\PN1_national_level\data\incumbent_list"

CSV_PATH = os.path.join(BASE_DIR, "NLE_Winners_2004-2025.csv")
HOR_PATH = os.path.join(PN1_DIR, "HOR_members.txt")
SENATE_PATH = os.path.join(PN1_DIR, "Senate_members.txt")
EXEC_PATH = os.path.join(PN1_DIR, "National_executive.txt")
MUNICIPAL_XLSX = os.path.join(BASE_DIR, "Municipal_incumbents.xlsx")
PROVINCIAL_XLSX = os.path.join(BASE_DIR, "Provincial_incumbents.xlsx")
OUT_JSON = os.path.join(BASE_DIR, "politicians.json")

INCUMBENT_YEAR = 2025
SUFFIX_TOKENS = {"JR", "JR.", "SR", "SR.", "II", "III", "IV", "V", "VI"}

# ==================== DATACLASSES ====================
@dataclass
class ElectionRecord:
    year: int
    title: str
    position: str
    party: str
    province: str
    city: str
    region: str
    full_name: str

@dataclass
class Politician:
    politician_id: str = ""
    last_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    suffix: str = ""
    middle_name_source: str = ""
    sex: str = ""
    sex_source: str = ""
    is_incumbent: bool = False
    current_position: str = ""
    current_location: str = ""
    elections: List[ElectionRecord] = field(default_factory=list)
    
    # Internal tracking for ID generation
    first_year: int = field(default=9999, repr=False)

# ==================== HELPERS ====================
def _norm(s) -> str:
    """Uppercase and strip all non-alpha characters except spaces. Safely handles NaNs."""
    if s is None:
        return ""
    if isinstance(s, float) and pd.isna(s):
        return ""
    s = str(s).upper().strip()
    s = re.sub(r"[^A-Z\s]", "", s)
    return " ".join(s.split())

def _extract_suffix(name_str: str) -> tuple[str, str]:
    """Separates the suffix from the main name string."""
    if not name_str:
        return "", ""
    tokens = name_str.upper().replace(".", "").split()
    suffix = ""
    clean_tokens = []
    for t in tokens:
        if t in SUFFIX_TOKENS:
            suffix = t
        else:
            clean_tokens.append(t)
    return " ".join(clean_tokens), suffix

def _parse_full_name(name_str: str) -> Dict[str, str]:
    """Dynamically parses a full name string into components."""
    # Remove nicknames in quotes (e.g., "Bongbong")
    name_str = re.sub(r'"[^"]*"', "", name_str)
    name_str = _norm(name_str)
    
    clean_name, suffix = _extract_suffix(name_str)
    parts = clean_name.split()
    
    if len(parts) == 1:
        return {"first": "", "middle": "", "last": parts[0], "suffix": suffix}
    elif len(parts) == 2:
        return {"first": parts[0], "middle": "", "last": parts[1], "suffix": suffix}
    elif len(parts) == 3:
        return {"first": parts[0], "middle": parts[1], "last": parts[2], "suffix": suffix}
    else:
        # Assume first token is first name, last token is last name, rest is middle
        return {"first": parts[0], "middle": " ".join(parts[1:-1]), "last": parts[-1], "suffix": suffix}

def _parse_comma_name(name_str: str) -> Dict[str, str]:
    """Parses 'Last, First Middle' format (used in HOR)."""
    name_str = re.sub(r'"[^"]*"', "", name_str)
    parts = name_str.split(",", 1)
    last = _norm(parts[0])
    
    if len(parts) == 1:
        return {"first": "", "middle": "", "last": last, "suffix": ""}
    
    first_mid, suffix = _extract_suffix(_norm(parts[1]))
    fm_parts = first_mid.split()
    
    first = fm_parts[0] if fm_parts else ""
    middle = " ".join(fm_parts[1:]) if len(fm_parts) > 1 else ""
    
    return {"first": first, "middle": middle, "last": last, "suffix": suffix}

class PoliticianDatabase:
    def __init__(self):
        self.politicians: Dict[str, Politician] = {}
        # Maps (Last, First) or (Last, First, Middle) to politician_id
        self.lookup: Dict[str, str] = {}
        self.id_counters: Dict[int, int] = {}

    def _generate_id(self, year: int) -> str:
        if year not in self.id_counters:
            self.id_counters[year] = 0
        self.id_counters[year] += 1
        return f"PH-{year}-{self.id_counters[year]:07d}"

    def get_or_create(self, last: str, first: str, middle: str, suffix: str = "") -> Politician:
        # Try exact match first (L, F, M)
        key_exact = f"{last}|{first}|{middle}"
        if key_exact in self.lookup:
            return self.politicians[self.lookup[key_exact]]
        
        # Try match without middle name (L, F)
        key_no_mid = f"{last}|{first}"
        if key_no_mid in self.lookup:
            p_id = self.lookup[key_no_mid]
            p = self.politicians[p_id]
            # If we found them, and this new record has a middle name, update it
            if middle and not p.middle_name:
                p.middle_name = middle
                self.lookup[key_exact] = p_id # Add new exact key
            return p

        # Create new politician
        # Default year is INCUMBENT_YEAR if not set by election history yet
        p_id = self._generate_id(INCUMBENT_YEAR)
        p = Politician(
            politician_id=p_id,
            last_name=last,
            first_name=first,
            middle_name=middle,
            suffix=suffix
        )
        self.politicians[p_id] = p
        self.lookup[key_exact] = p_id
        self.lookup[key_no_mid] = p_id
        return p

    def finalize_ids(self):
        """Re-assigns IDs based on their earliest election year."""
        print("  -> Sorting politicians...", flush=True)
        # Sort politicians by their first year, then by name for consistency
        sorted_pols = sorted(
            self.politicians.values(), 
            key=lambda p: (p.first_year, p.last_name, p.first_name)
        )
        print(f"  -> Generating {len(sorted_pols)} IDs...", flush=True)
        
        self.id_counters = {}
        new_politicians = {}
        old_to_new = {}
        
        for p in sorted_pols:
            year = p.first_year if p.first_year != 9999 else INCUMBENT_YEAR
            new_id = self._generate_id(year)
            
            old_id = p.politician_id
            old_to_new[old_id] = new_id
            
            p.politician_id = new_id
            new_politicians[new_id] = p
            
        print("  -> Rebuilding lookup table...", flush=True)
        # O(N) rebuild instead of O(N^2)
        new_lookup = {k: old_to_new[v] for k, v in self.lookup.items()}
                    
        self.politicians = new_politicians
        self.lookup = new_lookup
        print("  -> Done.", flush=True)

# ==================== PARSERS ====================
def load_nle_csv(db: PoliticianDatabase, filepath: str):
    if not os.path.exists(filepath):
        print(f"Warning: {filepath} not found.")
        return

    print("Loading NLE CSV...", flush=True)
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            last = _norm(row["Last Name"])
            first = _norm(row["First Name"])
            middle = _norm(row["Middle Name"])
            
            p = db.get_or_create(last, first, middle)
            
            if not p.sex and row.get("Sex"):
                p.sex = row["Sex"]
                p.sex_source = row.get("Sex Source", "")
            if not p.middle_name_source and row.get("Middle Name Source"):
                p.middle_name_source = row["Middle Name Source"]

            year = int(row["Year"]) if row.get("Year") else INCUMBENT_YEAR
            
            # Track first year for ID generation
            if year < p.first_year:
                p.first_year = year

            rec = ElectionRecord(
                year=year,
                title=row.get("Title", ""),
                position=row.get("Position", ""),
                party=row.get("Party", ""),
                province=row.get("Province", ""),
                city=row.get("City", ""),
                region=row.get("Region", ""),
                full_name=row.get("Full Name", "")
            )
            # Prevent duplicate election records if script is run multiple times
            if not any(e.year == rec.year and e.position == rec.position for e in p.elections):
                p.elections.append(rec)

            if rec.year == INCUMBENT_YEAR:
                p.is_incumbent = True
                p.current_position = rec.position
                p.current_location = f"{rec.city}, {rec.province}"

def load_hor(db: PoliticianDatabase, filepath: str):
    if not os.path.exists(filepath):
        print(f"Warning: {filepath} not found.")
        return

    print("Loading HOR Members...", flush=True)
    with open(filepath, "r", encoding="utf-8") as f:
        next(f) # Skip header
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < 3: continue
            
            name_str = parts[0]
            district = parts[1]
            province = parts[2]

            name_parts = _parse_comma_name(name_str)
            p = db.get_or_create(name_parts["last"], name_parts["first"], name_parts["middle"], name_parts["suffix"])
            
            p.is_incumbent = True
            p.current_position = "Representative"
            p.current_location = f"{district}, {province}"

def load_senate(db: PoliticianDatabase, filepath: str):
    if not os.path.exists(filepath):
        print(f"Warning: {filepath} not found.")
        return

    print("Loading Senate Members...", flush=True)
    with open(filepath, "r", encoding="utf-8") as f:
        next(f) # Skip header
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < 3: continue
            
            name_str = parts[0]
            loc = parts[2]

            name_parts = _parse_full_name(name_str)
            p = db.get_or_create(name_parts["last"], name_parts["first"], name_parts["middle"], name_parts["suffix"])
            
            p.is_incumbent = True
            p.current_position = "Senator"
            p.current_location = loc

def load_exec(db: PoliticianDatabase, filepath: str):
    if not os.path.exists(filepath):
        print(f"Warning: {filepath} not found.")
        return

    print("Loading National Executives...", flush=True)
    with open(filepath, "r", encoding="utf-8") as f:
        next(f) # Skip header
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < 3: continue
            
            name_str = parts[0]
            pos = parts[1]
            loc = parts[2]

            name_parts = _parse_full_name(name_str)
            p = db.get_or_create(name_parts["last"], name_parts["first"], name_parts["middle"], name_parts["suffix"])
            
            p.is_incumbent = True
            p.current_position = pos
            p.current_location = loc

def load_excel_incumbents(db: PoliticianDatabase, filepath: str):
    if not os.path.exists(filepath):
        print(f"Warning: {filepath} not found.")
        return
        
    print(f"Loading Excel: {os.path.basename(filepath)}...", flush=True)
    try:
        df = pd.read_excel(filepath)
        print(f"  -> Read {len(df)} rows. Cleaning...", flush=True)
        df = df.fillna("")
        
        records = df.to_dict("records")
        print(f"  -> Ingesting {len(records)} records...", flush=True)
        
        for i, row in enumerate(records):
            if i % 50000 == 0 and i > 0:
                print(f"     ...{i} processed", flush=True)
                
            last = _norm(row.get("Last Name", ""))
            first = _norm(row.get("First Name", ""))
            middle = _norm(row.get("Middle Name", ""))
            suffix = _norm(row.get("Suffix", ""))
            
            # Skip rows missing a last name
            if not last:
                continue
                
            p = db.get_or_create(last, first, middle, suffix)
            
            p.is_incumbent = True
            p.current_position = str(row.get("Position", "") or "")
            p.current_location = f"{row.get('City/Municipality', '')}, {row.get('Province', '')}"
            
        print(f"  -> Done loading {os.path.basename(filepath)}", flush=True)
    except Exception as e:
        print(f"Error reading {filepath}: {e}")

# ==================== MAIN ====================
def build_politicians():
    db = PoliticianDatabase()
    
    # 1. Load historical elections (NLE)
    load_nle_csv(db, CSV_PATH)
    
    # 2. Load current incumbents from text files
    load_hor(db, HOR_PATH)
    load_senate(db, SENATE_PATH)
    load_exec(db, EXEC_PATH)
    
    # 3. Load current local incumbents from Excel
    load_excel_incumbents(db, MUNICIPAL_XLSX)
    load_excel_incumbents(db, PROVINCIAL_XLSX)

    # 4. Finalize IDs based on earliest election year
    db.finalize_ids()
    
    # 5. Sort elections for each politician
    for p in db.politicians.values():
        p.elections.sort(key=lambda e: e.year)

    return db.politicians

def save_json(politicians: dict, out_path: str) -> None:
    data = {}
    for pid, p in politicians.items():
        p_dict = asdict(p)
        # Explicitly remove internal tracking fields
        p_dict.pop("first_year", None) 
        data[pid] = p_dict
            
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    print("Step 1: Loading NLE CSV...", flush=True)
    db = PoliticianDatabase()
    load_nle_csv(db, CSV_PATH)
    
    print("Step 2: Loading HOR / Senate / Exec...", flush=True)
    load_hor(db, HOR_PATH)
    load_senate(db, SENATE_PATH)
    load_exec(db, EXEC_PATH)
    
    print("Step 3: Loading Local Excel incumbents...", flush=True)
    load_excel_incumbents(db, MUNICIPAL_XLSX)
    load_excel_incumbents(db, PROVINCIAL_XLSX)

    print("Step 4: Finalizing IDs...", flush=True)
    db.finalize_ids()
    
    print("Step 5: Sorting elections & saving...", flush=True)
    for p in db.politicians.values():
        p.elections.sort(key=lambda e: e.year)
        
    pols = db.politicians
    n_total = len(pols)
    n_inc = sum(1 for p in pols.values() if p.is_incumbent)
    n_multi = sum(1 for p in pols.values() if len(p.elections) > 1)

    print(f"\nTotal unique politicians : {n_total}")
    print(f"Currently incumbent (2025): {n_inc}")
    print(f"Won in >1 election       : {n_multi}")

    # Show sample incumbent
    sample = next((p for p in pols.values() if p.is_incumbent and p.current_position == "Senator"), None)
    if not sample:
         sample = next((p for p in pols.values() if p.is_incumbent), None)
         
    if sample:
        print("\nSample incumbent Profile:")
        sample_dict = asdict(sample)
        sample_dict.pop("first_year", None) # Clean up for print
        print(json.dumps(sample_dict, indent=2, ensure_ascii=False))

    save_json(pols, OUT_JSON)
    print(f"\nSaved -> {OUT_JSON}", flush=True)