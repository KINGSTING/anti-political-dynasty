import pandas as pd
import networkx as nx
import json
import re
import os

# ==========================================
# 1. CONFIGURATION
# ==========================================
SCENARIOS = {
    "S1": {"label": "HB 8389", "group": "Actual", "k": 2, "temporal": "simultaneous", "jurisdiction": "same_lgu", "party_list": False},
    "S2": {"label": "SB 1901", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True},
    "S3": {"label": "SB 1548/18", "group": "Actual", "k": 4, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True},
    "S4": {"label": "SB 1854", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "nationwide_blanket", "party_list": True},
    "S5": {"label": "SB 285", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "tiered_grid", "party_list": True},
    "S6": {"label": "SB 1558", "group": "Actual", "k": 3, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": False},
    "S7": {"label": "SB 1616", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": False},
    "H1": {"label": "HB 8389 + Succ.", "group": "Hypothetical", "k": 2, "temporal": "both", "jurisdiction": "same_lgu", "party_list": False},
    "H2": {"label": "Vertical Simultaneous", "group": "Hypothetical", "k": 2, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": True},
    "H3": {"label": "3rd Degree Vertical", "group": "Hypothetical", "k": 3, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True}
}

TERM_LENGTH = {
    'SENATOR': 6, 'PRESIDENT': 6, 'VICE_PRESIDENT': 6,
    'PARTY_LIST': 3, 'MEMBER_HOUSE_OF_REPRESENTATIVES': 3,
    'GOVERNOR': 3, 'VICE_GOVERNOR': 3, 'BOARD_MEMBER': 3,
    'CITY_MAYOR': 3, 'CITY_VICE_MAYOR': 3, 'CITY_COUNCILOR': 3,
    'MAYOR': 3, 'VICE_MAYOR': 3, 'COUNCILOR': 3
}

# ==========================================
# 2. DATA LOADING
# ==========================================
def load_dataset(dataset_key, data_dir="web/data"):
    print(f"Loading {dataset_key} data...")
    try:
        nodes = pd.read_csv(f"{data_dir}/{dataset_key}_nodes.csv")
        edges = pd.read_csv(f"{data_dir}/{dataset_key}_edges.csv")
        
        with open(f"{data_dir}/{dataset_key}_positions.json", "r") as f:
            positions_raw = json.load(f)
            
        nodes['person_id'] = nodes['person_id'].astype(str)
        nodes['home_psgc'] = nodes['home_psgc'].fillna('').astype(str)
        edges['person_a_id'] = edges['person_a_id'].astype(str)
        edges['person_b_id'] = edges['person_b_id'].astype(str)
        
        pos_types = {}
        is_incs = {}
        for pid, info in positions_raw.items():
            pid = str(pid)
            pos_str = str(info.get('position_type', 'Unknown'))
            is_party = bool(re.search(r'party', pos_str, re.I))
            
            # MATCH JS LOGIC: Party list is always incumbent. "False" string is treated as True. Only boolean False is False.
            if is_party:
                is_inc = True
            else:
                is_inc = info.get('is_incumbent', True) is not False

            pos_types[pid] = pos_str
            is_incs[pid] = is_inc
            
        nodes['position_type'] = nodes['person_id'].map(pos_types).fillna('Unknown')
        nodes['is_incumbent'] = nodes['person_id'].map(is_incs).fillna(True)
        
        positions_dict = {}
        for _, row in nodes.iterrows():
            pid = str(row['person_id'])
            positions_dict[pid] = {
                'position_type': row['position_type'],
                'is_incumbent': row['is_incumbent'],
                'home_psgc': row['home_psgc'],
                'last_name': str(row.get('last_name', '')),
                'full_name_clean': str(row.get('full_name_clean', ''))
            }

        return nodes, edges, positions_dict
    except Exception as e:
        print(f"Error loading {dataset_key}: {e}")
        return None, None, None

def load_history(data_dir="web/data"):
    terms = []
    try:
        history = pd.read_csv(f"{data_dir}/electoral_history.csv")
        crosswalk = pd.read_csv(f"{data_dir}/per_to_pol.csv")
        
        perToPol = {}
        for _, r in crosswalk.iterrows():
            per = str(r.get('per_id', r.get('person_id', ''))).strip()
            pol = str(r.get('pol_id', r.get('polId', ''))).strip()
            if per and pol: perToPol[per] = pol
                
        for _, h in history.iterrows():
            if str(h.get('is_winner', '')).lower() != 'true': continue
            year = int(h.get('election_year', 0))
            if not year or year < 2000: continue
            
            per_id = str(h.get('person_id', '')).strip()
            pol_id = perToPol.get(per_id)
            if not pol_id: continue
            
            seat_id = str(h.get('seat_id', ''))
            pos_class = "MEMBER_HOUSE_OF_REPRESENTATIVES"
            if "SEN" in seat_id: pos_class = "SENATOR"
            elif "PRES" in seat_id: pos_class = "PRESIDENT"
            elif "VP" in seat_id: pos_class = "VICE_PRESIDENT"
            elif "PL-" in seat_id: pos_class = "PARTY_LIST"
            elif "GOV" in seat_id: pos_class = "GOVERNOR"
            elif "MAYOR" in seat_id: pos_class = "MAYOR"
            
            term_len = TERM_LENGTH.get(pos_class, 3)
            terms.append({
                'personId': pol_id, 'seatId': seat_id, 'posClass': pos_class,
                'electionYear': year, 'termStart': year, 'termEnd': year + term_len
            })
        return terms
    except Exception as e:
        return []

# ==========================================
# 3. SIMULATION ENGINE
# ==========================================
def passes_jurisdiction(nodeA, nodeB, posA, posB, jurisdiction):
    if jurisdiction == 'nationwide_blanket': return True
    
    psgcA, psgcB = str(nodeA.get('home_psgc', '')), str(nodeB.get('home_psgc', ''))
    is_nat = re.compile(r'President|Vice|Senator|Party|HOR|Representative|Congressman|MEMBER_HOUSE', re.I)
    is_natA, is_natB = bool(is_nat.search(str(posA))), bool(is_nat.search(str(posB)))
    
    if jurisdiction == 'same_lgu':
        if is_natA and is_natB: return True
        if len(psgcA) >= 6 and len(psgcB) >= 6: return psgcA[:6] == psgcB[:6]
        return len(psgcA) >= 4 and len(psgcB) >= 4 and psgcA[:4] == psgcB[:4]
        
    if jurisdiction in ['vertical_interlock', 'tiered_grid']:
        if is_natA or is_natB: return True
        if len(psgcA) >= 4 and len(psgcB) >= 4: return psgcA[:4] == psgcB[:4]
        return len(psgcA) >= 2 and len(psgcB) >= 2 and psgcA[:2] == psgcB[:2]
        
    return True

def run_simulation(df_nodes, edges, positions_dict, terms, axes):
    disqualified = set()
    flags = 0
    
    k_limit = axes['k']
    jurisdiction = axes['jurisdiction']
    
    # 1. SIMULTANEOUS
    if axes['temporal'] in ['simultaneous', 'both']:
        for _, edge in edges.iterrows():
            a, b = str(edge['person_a_id']), str(edge['person_b_id'])
            
            try: degree = int(edge.get('degree', 2))
            except ValueError: degree = 2
                
            if degree > k_limit: continue
            
            infoA, infoB = positions_dict.get(a, {}), positions_dict.get(b, {})
            if not infoA or not infoB: continue
            if not infoA.get('is_incumbent') or not infoB.get('is_incumbent'): continue
            
            posA, posB = infoA.get('position_type', ''), infoB.get('position_type', '')
            
            is_partyA = bool(re.search(r'party', str(posA), re.I))
            is_partyB = bool(re.search(r'party', str(posB), re.I))
            if not axes['party_list'] and (is_partyA or is_partyB): continue
            
            if not passes_jurisdiction(infoA, infoB, posA, posB, jurisdiction): continue
            
            flags += 1
            disqualified.add(b)

    # 2. SUCCESSION
    if axes['temporal'] in ['succession', 'both'] and terms:
        target = [t for t in terms if t['termStart'] <= 2025 and 2025 <= t['termEnd']]
        for t in target:
            prior = [p for p in terms if p['electionYear'] >= 2022 and p['electionYear'] < 2025 and p['seatId'] == t['seatId'] and p['personId'] != t['personId']]
            for p in prior:
                a, b = t['personId'], p['personId']
                edge_match = edges[((edges['person_a_id'] == a) & (edges['person_b_id'] == b)) | ((edges['person_a_id'] == b) & (edges['person_b_id'] == a))]
                if edge_match.empty: continue
                try: degree = int(edge_match.iloc[0].get('degree', 2))
                except ValueError: degree = 2
                if degree > k_limit: continue
                
                flags += 1
                disqualified.add(t['personId'])

    return {
        'flags': flags,
        'disqualified_count': len(disqualified),
        'dq_rate': (len(disqualified) / len(df_nodes)) * 100 if len(df_nodes) > 0 else 0
    }

# ==========================================
# 4. REPORT GENERATION
# ==========================================
def generate_report_for_dataset(dataset_key, terms):
    df_nodes, edges, positions_dict = load_dataset(dataset_key)
    if df_nodes is None: return

    print("\n" + "="*70)
    print(f"📊 REPORT FOR: {dataset_key} {'(National)' if dataset_key == 'PN1' else '(National + Local)' if dataset_key == 'PN2' else '(Local Only)'} 📊")
    print("="*70)

    # A. Network Metrics
    G = nx.Graph()
    for pid in df_nodes['person_id']: G.add_node(pid)
    for _, row in edges.iterrows(): G.add_edge(str(row['person_a_id']), str(row['person_b_id']))

    components = list(nx.connected_components(G))
    dynasties = [comp for comp in components if len(comp) > 1]
    singletons = [comp for comp in components if len(comp) == 1]
    total_dynastic = sum(len(d) for d in dynasties)
    density_pct = (total_dynastic / len(df_nodes)) * 100 if len(df_nodes) > 0 else 0

    print(f"Total Elected Officials: {len(df_nodes):,}")
    print(f"Total Kinship Edges: {len(edges):,}")
    print(f"Number of Dynastic Families: {len(dynasties):,}")
    print(f"Number of Non-Dynastic Officials: {len(singletons):,}")
    print(f"Dynasty Density: {density_pct:.1f}% of officials are in a dynasty")
    if len(dynasties) > 0:
        print(f"Avg Family Size: {total_dynastic / len(dynasties):.1f} officials per dynasty")

    # B. Top 5 Dynasties
    print("\n--- 👑 TOP 5 LARGEST DYNASTIES ---")
    dynasties_sorted = sorted(dynasties, key=len, reverse=True)
    for i, dynasty in enumerate(dynasties_sorted[:5], 1):
        members = df_nodes[df_nodes['person_id'].isin(dynasty)]
        last_names = members['last_name'].dropna().astype(str)
        family_name = last_names.mode()[0] if not last_names.empty else "Unknown"
        
        pos_counts = members['position_type'].value_counts().to_dict()
        pos_str = ", ".join([f"{v} {k}" for k, v in pos_counts.items()])
        
        print(f"{i}. {family_name} Clan ({len(dynasty)} members) - [{pos_str}]")

    # C. Dynasty Rate by Position
    print("\n--- 🏛️ DYNASTY DENSITY BY POSITION ---")
    dynastic_ids = set([pid for d in dynasties for pid in d])
    df_nodes['is_dynastic'] = df_nodes['person_id'].isin(dynastic_ids)
    
    breakdown = df_nodes.groupby('position_type').agg(
        Total=('person_id', 'count'),
        Dynastic=('is_dynastic', 'sum')
    )
    breakdown = breakdown[breakdown['Total'] >= 3].sort_values('Dynastic', ascending=False)
    
    for idx, row in breakdown.iterrows():
        rate = (row['Dynastic'] / row['Total']) * 100
        print(f"{idx:35s}: {int(row['Dynastic']):3d}/{int(row['Total']):3d} ({rate:.1f}%)")

    # D. Simulation Results
    print("\n--- 🧮 EX-ANTE SIMULATION RESULTS ---")
    results = []
    for key, scenario in SCENARIOS.items():
        res = run_simulation(df_nodes, edges, positions_dict, terms, scenario)
        results.append({
            'ID': key,
            'Bill': scenario['label'],
            'Group': scenario['group'],
            'Flags': res['flags'],
            'DQ Count': res['disqualified_count'],
            'DQ Rate': f"{res['dq_rate']:.1f}%"
        })
        
    df_results = pd.DataFrame(results)
    print(df_results.to_string(index=False))

if __name__ == "__main__":
    print("Loading historical data...")
    shared_terms = load_history()
    
    for pn in ["PN1", "PN2", "PN3"]:
        generate_report_for_dataset(pn, shared_terms)
        
    print("\n" + "="*70)
    print("Report generation complete. You can copy these tables directly into your paper.")
    print("="*70)