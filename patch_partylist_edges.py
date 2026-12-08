import pandas as pd
import json
import shutil
import re

def patch_partylist_edges():
    data_dir = "web/data"
    nodes_path = f"{data_dir}/PN2_nodes.csv"
    edges_path = f"{data_dir}/PN2_edges.csv"
    pos_path = f"{data_dir}/PN2_positions.json"

    print("Loading data...")
    nodes = pd.read_csv(nodes_path)
    edges = pd.read_csv(edges_path)
    with open(pos_path, "r") as f:
        positions = json.load(f)

    # Clean IDs
    nodes['person_id'] = nodes['person_id'].astype(str)
    edges['person_a_id'] = edges['person_a_id'].astype(str)
    edges['person_b_id'] = edges['person_b_id'].astype(str)

    # Ensure we have a clean full name string
    nodes['full_name_clean'] = nodes['full_name_clean'].fillna('').astype(str).str.upper().str.strip()

    # Find Party-List nodes
    pl_ids = [pid for pid, info in positions.items() if "PARTYLIST" in str(info.get('position_type', '')).upper()]
    pl_nodes = nodes[nodes['person_id'].isin(pl_ids)].copy()

    # Create a lookup of existing edges
    existing_edges = set()
    for _, row in edges.iterrows():
        a, b = str(row['person_a_id']), str(row['person_b_id'])
        existing_edges.add((a, b))
        existing_edges.add((b, a))

    new_edges = []
    print(f"Analyzing {len(pl_nodes)} Party-List reps for clan matches...\n")
    
    for _, pl_row in pl_nodes.iterrows():
        pl_id = str(pl_row['person_id'])
        pl_name = pl_row['full_name_clean']
        
        if not pl_name: continue
            
        # Extract the first word as the presumed last name (e.g., "DUTERTE HAROLD JAMES T" -> "DUTERTE")
        pl_last_name = pl_name.split()[0]
        
        # Skip short or generic tokens to prevent matching "DE", "LA", etc.
        if len(pl_last_name) < 4 or pl_last_name in ["DELA", "DELOS", "SANTO", "SANTA"]: 
            continue 

        # Create a regex with word boundaries so "ANG" doesn't match "ANGARA"
        pattern = rf'\b{re.escape(pl_last_name)}\b'

        # Find anyone else whose full name contains this exact token
        relatives = nodes[
            (nodes['full_name_clean'].str.contains(pattern, regex=True, na=False)) & 
            (nodes['person_id'] != pl_id)
        ]
        
        if not relatives.empty:
            print(f"Match found for {pl_name} ({pl_last_name} Clan):")
            
        for _, rel_row in relatives.iterrows():
            rel_id = str(rel_row['person_id'])
            rel_name = rel_row['full_name_clean']
            rel_pos = positions.get(rel_id, {}).get('position_type', 'Unknown')
            
            print(f"  -> Connected to {rel_name} ({rel_pos})")
            
            if (pl_id, rel_id) not in existing_edges:
                new_edges.append({
                    'person_a_id': pl_id,
                    'person_b_id': rel_id,
                    'relation': 'family',
                    'degree': 2,
                    'probability': 0.85
                })
                existing_edges.add((pl_id, rel_id))
                existing_edges.add((rel_id, pl_id))

    print(f"\n==============================")
    if new_edges:
        print(f"Generated {len(new_edges)} new edges using SMART matching.")
        shutil.copy(edges_path, f"{edges_path}.bak")
        new_edges_df = pd.DataFrame(new_edges)
        updated_edges = pd.concat([edges, new_edges_df], ignore_index=True)
        updated_edges.to_csv(edges_path, index=False)
        print(f"Successfully saved updated edges to {edges_path}")
    else:
        print("Still no matches found. The data might be fundamentally disconnected.")

if __name__ == "__main__":
    patch_partylist_edges()