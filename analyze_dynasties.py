import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import networkx as nx
import re
import os
import json
from matplotlib.patches import Patch

# ==========================================
# 1. CONFIGURATION & SCENARIOS
# ==========================================
SCENARIOS = {
    "S1": {"label": "HB 8389", "group": "Actual", "k": 2, "temporal": "simultaneous", "jurisdiction": "same_lgu", "party_list": False, "resolution": "post_election"},
    "S2": {"label": "SB 1901", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "first_to_file"},
    "S3": {"label": "SB 1548/18", "group": "Actual", "k": 4, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "first_to_file"},
    "S4": {"label": "SB 1854", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "nationwide_blanket", "party_list": True, "resolution": "first_to_file"},
    "S5": {"label": "SB 285", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "tiered_grid", "party_list": True, "resolution": "joint_manifestation"},
    "S6": {"label": "SB 1558", "group": "Actual", "k": 3, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": False, "resolution": "lottery"},
    "S7": {"label": "SB 1616", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": False, "resolution": "summary_proceedings"},
    "H1": {"label": "H1", "group": "Hypothetical", "k": 2, "temporal": "both", "jurisdiction": "same_lgu", "party_list": False, "resolution": "remove_later"},
    "H2": {"label": "H2", "group": "Hypothetical", "k": 2, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "remove_later"},
    "H3": {"label": "H3", "group": "Hypothetical", "k": 3, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "remove_later"}
}

# ==========================================
# 2. DATA LOADING & PREPARATION
# ==========================================
def load_data(data_dir="web/data"):
    print(f"Loading datasets from '{data_dir}'...")
    try:
        nodes = pd.read_csv(f"{data_dir}/PN1_nodes.csv")
        edges = pd.read_csv(f"{data_dir}/PN1_edges.csv")
        
        with open(f"{data_dir}/PN1_positions.json", "r") as f:
            positions_raw = json.load(f)
            
        nodes['person_id'] = nodes['person_id'].astype(str)
        nodes['home_psgc'] = nodes['home_psgc'].fillna('').astype(str)
        edges['person_a_id'] = edges['person_a_id'].astype(str)
        edges['person_b_id'] = edges['person_b_id'].astype(str)
        
        positions_dict = {}
        for pid, info in positions_raw.items():
            is_inc = info.get('is_incumbent', True) 
            positions_dict[str(pid)] = {
                'position_type': info.get('position_type', 'Unknown'),
                'is_incumbent': bool(is_inc),
                'home_psgc': ''
            }
            
        for _, row in nodes.iterrows():
            pid = str(row['person_id'])
            if pid in positions_dict:
                positions_dict[pid]['home_psgc'] = row['home_psgc']

        print(f"Successfully loaded {len(nodes)} nodes and {len(edges)} edges.")
        return nodes, edges, positions_dict
    except Exception as e:
        print(f"Error loading data: {e}")
        return None, None, None

# ==========================================
# 3. SIMULATION ENGINE
# ==========================================
def passes_jurisdiction(nodeA, nodeB, posA, posB, jurisdiction):
    if jurisdiction == 'nationwide_blanket': return True
    
    psgcA, psgcB = str(nodeA.get('home_psgc', '')), str(nodeB.get('home_psgc', ''))
    is_nat = re.compile(r'President|Vice|Senator|Party|HOR|Representative|Congressman|MEMBER_HOUSE', re.I)
    is_natA, is_natB = bool(is_nat.search(str(posA))), bool(is_nat.search(str(posB)))
    
    if jurisdiction == 'same_lgu':
        # If both are National, they violate the same-tier rule
        if is_natA and is_natB: return True
        if len(psgcA) >= 6 and len(psgcB) >= 6: return psgcA[:6] == psgcB[:6]
        return psgcA[:4] == psgcB[:4]
        
    if jurisdiction in ['vertical_interlock', 'tiered_grid']:
        if is_natA or is_natB: return True
        if len(psgcA) >= 4 and len(psgcB) >= 4: return psgcA[:4] == psgcB[:4]
        return psgcA[:2] == psgcB[:2]
        
    return True

def run_simulation(df_nodes, edges, positions_dict, axes):
    disqualified = set()
    flags = []
    
    k_limit = axes['k']
    jurisdiction = axes['jurisdiction']
    resolution = axes['resolution']
    
    # Note: The Python script evaluates Simultaneous violations only for this snapshot.
    # The JS Web App also evaluates Succession if temporal == 'both', but historical data is limited here.
    if axes['temporal'] in ['simultaneous', 'both']:
        for _, edge in edges.iterrows():
            a, b = str(edge['person_a_id']), str(edge['person_b_id'])
            
            try:
                degree = int(edge.get('degree', 2))
            except ValueError:
                degree = 2
                
            if degree > k_limit: continue
            
            infoA, infoB = positions_dict.get(a, {}), positions_dict.get(b, {})
            if not infoA or not infoB: continue
            if not infoA.get('is_incumbent') or not infoB.get('is_incumbent'): continue
            
            posA, posB = infoA.get('position_type', ''), infoB.get('position_type', '')
            
            is_partyA = bool(re.search(r'party', str(posA), re.I))
            is_partyB = bool(re.search(r'party', str(posB), re.I))
            if not axes['party_list'] and (is_partyA or is_partyB): continue
            
            nodeA = df_nodes[df_nodes['person_id'] == a].iloc[0].to_dict()
            nodeB = df_nodes[df_nodes['person_id'] == b].iloc[0].to_dict()
            
            if not passes_jurisdiction(nodeA, nodeB, posA, posB, jurisdiction): continue
            
            flags.append({'a': a, 'b': b, 'rule': 'SIMULTANEOUS'})
            
            if resolution in ['remove_all', 'joint_manifestation']:
                disqualified.add(a)
                disqualified.add(b)
            else:
                disqualified.add(b)

    return {
        'flags': len(flags),
        'disqualified_count': len(disqualified),
        'disqualified_set': disqualified,
        'dq_rate': (len(disqualified) / len(df_nodes)) * 100 if len(df_nodes) > 0 else 0
    }

# ==========================================
# 4. EXECUTION & ANALYTICS
# ==========================================
def main():
    df_nodes, edges, positions_dict = load_data()
    if df_nodes is None: return

    results = []
    
    print("\nRunning Simulations...")
    for key, scenario in SCENARIOS.items():
        res = run_simulation(df_nodes, edges, positions_dict, scenario)
        
        results.append({
            'Scenario': key,
            'Label': scenario['label'],
            'Group': scenario['group'],
            'DQ_Count': res['disqualified_count'],
            'DQ_Rate_Pct': round(res['dq_rate'], 2),
            'Flags': res['flags']
        })
        
    df_results = pd.DataFrame(results)
    
    print("\n=== SIMULATION RESULTS (National Level) ===")
    print(df_results.to_string(index=False))
    
    df_results.to_csv('simulation_results.csv', index=False)
    print("\nSaved detailed results to simulation_results.csv")
    
    # ==========================================
    # 5. VISUALIZATIONS
    # ==========================================
    sns.set_theme(style="darkgrid", rc={"axes.facecolor": "#1a1f2e", "figure.facecolor": "#0f1419", "text.color": "white", "axes.labelcolor": "white", "xtick.color": "white", "ytick.color": "white"})
    
    # 5a. Scenario Comparison Bar Chart
    plt.figure(figsize=(12, 6))
    
    bar_colors = df_results['Group'].map({'Actual': '#3498db', 'Hypothetical': '#9b59b6'}).tolist()
    bars = plt.bar(df_results['Scenario'], df_results['DQ_Count'], color=bar_colors, edgecolor='white', linewidth=0.5)
    
    # Highlight the baseline (S1)
    if len(bars) > 0:
        bars[0].set_edgecolor('#e74c3c')
        bars[0].set_linewidth(3)
    
    plt.title('National Level: Scenario Comparison (Officials Disqualified)', fontsize=14, pad=15, fontweight='bold')
    plt.xlabel('Legislative Scenario', fontsize=12)
    plt.ylabel('Disqualified Officials', fontsize=12)
    
    legend_elements = [Patch(facecolor='#3498db', label='Actual Bills'), Patch(facecolor='#9b59b6', label='Hypothetical')]
    plt.legend(handles=legend_elements, loc='upper right')
    
    plt.tight_layout()
    plt.savefig('scenario_comparison_bar.png', dpi=300, bbox_inches='tight')
    plt.show()

    # 5b. Kinship Network Graph
    print("\nGenerating Network Graph of Top Kinship Clusters...")
    G = nx.Graph()
    
    for _, edge in edges.head(150).iterrows():
        a, b = str(edge['person_a_id']), str(edge['person_b_id'])
        G.add_edge(a, b)
        
    if len(G.nodes) > 0:
        plt.figure(figsize=(14, 10))
        pos = nx.spring_layout(G, k=0.5, iterations=50)
        
        s5_res = run_simulation(df_nodes, edges, positions_dict, SCENARIOS['S5'])
        dq_set = s5_res['disqualified_set']
        
        node_colors = ['#e74c3c' if str(node) in dq_set else '#3498db' for node in G.nodes()]
        
        nx.draw_networkx_nodes(G, pos, node_size=400, node_color=node_colors, alpha=0.9, edgecolors='white')
        nx.draw_networkx_edges(G, pos, alpha=0.3, edge_color='#7f8c8d', width=1.5)
        
        degrees = dict(G.degree())
        top_nodes = sorted(degrees, key=degrees.get, reverse=True)[:20]
        
        labels = {}
        for n in top_nodes:
            name_row = df_nodes[df_nodes['person_id'] == n]
            if not name_row.empty and 'full_name_clean' in name_row.columns:
                labels[n] = name_row.iloc[0]['full_name_clean']
            else:
                labels[n] = n
                
        nx.draw_networkx_labels(G, pos, labels, font_size=9, font_color='white', font_weight='bold')
        
        plt.title('Kinship Network (Top 150 Edges) - Red = Disqualified under S5 (SB 285)', fontsize=14, pad=15, fontweight='bold')
        plt.axis('off')
        plt.tight_layout()
        plt.savefig('kinship_network_graph.png', dpi=300, bbox_inches='tight')
        plt.show()
    else:
        print("Not enough edges to generate a network graph.")

if __name__ == "__main__":
    main()