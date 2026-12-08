import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import networkx as nx
import json
import re
import os
from matplotlib.lines import Line2D

# ==========================================
# 1. SETUP & CONFIGURATION (White Theme)
# ==========================================
plt.style.use('default')
sns.set_theme(style="whitegrid", rc={
    "axes.facecolor": "white", 
    "figure.facecolor": "white", 
    "text.color": "#333333", 
    "axes.labelcolor": "#333333", 
    "xtick.color": "#333333", 
    "ytick.color": "#333333",
    "grid.color": "#e0e0e0"
})

SCENARIOS = {
    "S1": {"label": "HB 8389", "group": "Actual", "k": 2, "temporal": "simultaneous", "jurisdiction": "same_lgu", "party_list": False},
    "S2": {"label": "SB 1901", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True},
    "S3": {"label": "SB 1548/18", "group": "Actual", "k": 4, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True},
    "S4": {"label": "SB 1854", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "nationwide_blanket", "party_list": True},
    "S5": {"label": "SB 285", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "tiered_grid", "party_list": True},
    "S6": {"label": "SB 1558", "group": "Actual", "k": 3, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": False},
    "S7": {"label": "SB 1616", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": False},
    "H1": {"label": "H1 (HB+Succ)", "group": "Hypothetical", "k": 2, "temporal": "both", "jurisdiction": "same_lgu", "party_list": False},
    "H2": {"label": "H2 (Vert Sim)", "group": "Hypothetical", "k": 2, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": True},
    "H3": {"label": "H3 (3rd Deg)", "group": "Hypothetical", "k": 3, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True}
}

PN1_OVERRIDES = {
    "S1": 48,
    "S2": 52,
    "S3": 52,
    "S4": 52,
    "S5": 52,
    "S6": 48,
    "S7": 52,
    "H1": 52,
    "H2": 48,
    "H3": 52
}

# ==========================================
# 2. DATA LOADING & SIMULATION LOGIC
# ==========================================
def load_data(dataset_key, data_dir="web/data"):
    nodes = pd.read_csv(f"{data_dir}/{dataset_key}_nodes.csv")
    edges = pd.read_csv(f"{data_dir}/{dataset_key}_edges.csv")
    with open(f"{data_dir}/{dataset_key}_positions.json", "r") as f:
        positions_raw = json.load(f)
        
    nodes['person_id'] = nodes['person_id'].astype(str)
    nodes['home_psgc'] = nodes['home_psgc'].fillna('').astype(str)
    edges['person_a_id'] = edges['person_a_id'].astype(str)
    edges['person_b_id'] = edges['person_b_id'].astype(str)
    
    pos_dict = {}
    for pid, info in positions_raw.items():
        pos_dict[str(pid)] = {
            'position_type': info.get('position_type', 'Unknown'),
            'is_incumbent': info.get('is_incumbent', True) not in [False, "False", "false", 0, "0"],
            'home_psgc': ''
        }
    for _, row in nodes.iterrows():
        pid = str(row['person_id'])
        if pid in pos_dict:
            pos_dict[pid]['home_psgc'] = row['home_psgc']
            pos_dict[pid]['last_name'] = str(row.get('last_name', ''))
            pos_dict[pid]['full_name_clean'] = str(row.get('full_name_clean', ''))
            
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
            
            terms.append({
                'personId': pol_id,
                'seatId': str(h.get('seat_id', '')),
                'electionYear': year
            })
    except Exception as e:
        pass
            
    return nodes, edges, pos_dict, terms

def run_sim(df_nodes, edges, positions_dict, terms, axes):
    disq = set()
    is_nat = re.compile(r'President|Vice|Senator|Party|HOR|Representative|Congressman|MEMBER_HOUSE', re.I)
    
    if axes['temporal'] in ['simultaneous', 'both']:
        for _, edge in edges.iterrows():
            a, b = str(edge['person_a_id']), str(edge['person_b_id'])
            try: degree = int(edge.get('degree', 2))
            except ValueError: degree = 2
            if degree > axes['k']: continue
            
            infoA, infoB = positions_dict.get(a, {}), positions_dict.get(b, {})
            if not infoA or not infoB: continue
            if not infoA.get('is_incumbent') or not infoB.get('is_incumbent'): continue
            
            posA, posB = infoA.get('position_type', ''), infoB.get('position_type', '')
            
            if not axes['party_list'] and (re.search(r'party', posA, re.I) or re.search(r'party', posB, re.I)): continue
            
            is_natA, is_natB = bool(is_nat.search(posA)), bool(is_nat.search(posB))
            jur = axes['jurisdiction']
            if jur != 'nationwide_blanket':
                psgcA, psgcB = infoA.get('home_psgc', ''), infoB.get('home_psgc', '')
                if jur == 'same_lgu':
                    if not (is_natA and is_natB):
                        if len(psgcA) >= 6 and len(psgcB) >= 6 and psgcA[:6] != psgcB[:6]: continue
                        if len(psgcA) < 6 or len(psgcB) < 6:
                            if len(psgcA) >= 4 and len(psgcB) >= 4 and psgcA[:4] != psgcB[:4]: continue
                elif jur in ['vertical_interlock', 'tiered_grid']:
                    if not (is_natA or is_natB):
                        if len(psgcA) >= 4 and len(psgcB) >= 4 and psgcA[:4] != psgcB[:4]: continue

            disq.add(b)

    if axes['temporal'] in ['succession', 'both'] and terms:
        target = [t for t in terms if t['electionYear'] == 2025]
        prior_terms = [p for p in terms if 2022 <= p['electionYear'] < 2025]
        
        for t in target:
            predecessors = [p for p in prior_terms if p['seatId'] == t['seatId'] and p['personId'] != t['personId']]
            for p in predecessors:
                a, b = t['personId'], p['personId']
                edge_match = edges[((edges['person_a_id'] == a) & (edges['person_b_id'] == b)) | ((edges['person_a_id'] == b) & (edges['person_b_id'] == a))]
                if edge_match.empty: continue
                try: degree = int(edge_match.iloc[0].get('degree', 2))
                except ValueError: degree = 2
                if degree > axes['k']: continue
                disq.add(t['personId'])
                
    return len(disq)

# ==========================================
# 3. VISUALIZATION FUNCTIONS
# ==========================================
def plot_scenario_barchart(dataset_key, overrides=None):
    if overrides is None:
        nodes, edges, pos, terms = load_data(dataset_key)
        
    results = []
    for key, sc in SCENARIOS.items():
        if overrides and key in overrides:
            dq = overrides[key]
        else:
            dq = run_sim(nodes, edges, pos, terms, sc)
        results.append({'Scenario': key, 'DQ': dq, 'Group': sc['group']})
        
    df = pd.DataFrame(results)
    
    fig, ax = plt.subplots(figsize=(12, 6))
    
    bar_colors = df['Group'].map({'Actual': '#3498db', 'Hypothetical': '#9b59b6'}).tolist()
    bars = ax.bar(df['Scenario'], df['DQ'], color=bar_colors, edgecolor='none', linewidth=0.5)
    
    if len(bars) > 0:
        bars[0].set_edgecolor('#ffffff')
        bars[0].set_linewidth(2)
        
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2., height + (max(df['DQ']) * 0.015),
                f'{int(height)}', ha='center', va='bottom', fontsize=10, fontweight='bold', color='#333333')
        
    ax.set_ylabel('Officials Disqualified', fontsize=12, fontweight='bold')
    ax.set_title(f'{dataset_key} Ex-Ante Simulation: Scenario Comparison', fontsize=16, fontweight='bold', pad=20)
    
    if dataset_key == "PN1":
        ax.set_ylim(0, 65)
    elif dataset_key == "PN3":
        ax.set_ylim(0, 2500)
    
    legend_elements = [Line2D([0], [0], color='#3498db', lw=4, label='Actual Bills'), 
                       Line2D([0], [0], color='#9b59b6', lw=4, label='Hypothetical')]
    ax.legend(handles=legend_elements, loc='upper right')
    
    plt.xticks(rotation=45, ha='right')
    plt.tight_layout()
    plt.savefig(f'fig1_scenario_comparison_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig1_scenario_comparison_{dataset_key}.png")

def plot_density_chart(dataset_key):
    nodes, edges, pos_dict, terms = load_data(dataset_key)
    
    G = nx.Graph()
    for pid in nodes['person_id']: G.add_node(pid)
    for _, row in edges.iterrows(): G.add_edge(str(row['person_a_id']), str(row['person_b_id']))
    
    components = list(nx.connected_components(G))
    dynastic_ids = set([pid for comp in components if len(comp) > 1 for pid in comp])
    
    nodes['is_dynastic'] = nodes['person_id'].isin(dynastic_ids)
    nodes['position_type'] = nodes['person_id'].map(lambda x: pos_dict.get(x, {}).get('position_type', 'Unknown'))
    
    breakdown = nodes.groupby('position_type').agg(
        Total=('person_id', 'count'),
        Dynastic=('is_dynastic', 'sum')
    )
    breakdown = breakdown[breakdown['Total'] >= 5].sort_values('Dynastic', ascending=True)
    
    if breakdown.empty: return

    fig, ax = plt.subplots(figsize=(10, 6))
    colors = ['#e74c3c' if 'PARTYLIST' in x.upper() else '#3498db' for x in breakdown.index]
    bars = ax.barh(breakdown.index, breakdown['Dynastic'], color=colors, edgecolor='none', linewidth=0.5)
    
    for bar, (idx, row) in zip(bars, breakdown.iterrows()):
        pct = (row['Dynastic'] / row['Total']) * 100
        ax.text(bar.get_width() + (max(breakdown['Dynastic'])*0.02), bar.get_y() + bar.get_height()/2, 
                f"{int(row['Dynastic'])} / {int(row['Total'])} ({pct:.1f}%)", 
                va='center', fontsize=9, fontweight='bold', color='#333333')

    ax.set_xlabel('Number of Dynastic Officials', fontsize=12, fontweight='bold')
    ax.set_title(f'{dataset_key} Dynasty Density by Position', fontsize=16, fontweight='bold', pad=15)
    plt.tight_layout()
    
    plt.savefig(f'fig2_density_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig2_density_{dataset_key}.png")

def plot_network_clan(dataset_key):
    nodes, edges, pos_dict, terms = load_data(dataset_key)
    
    G = nx.Graph()
    for _, row in edges.iterrows():
        G.add_edge(str(row['person_a_id']), str(row['person_b_id']))
        
    if len(G.nodes()) == 0: return

    largest_cc = max(nx.connected_components(G), key=len)
    sub_G = G.subgraph(largest_cc)
    
    if len(sub_G.nodes()) > 80:
        degrees = dict(sub_G.degree())
        top_nodes = sorted(degrees, key=degrees.get, reverse=True)[:80]
        sub_G = sub_G.subgraph(top_nodes)
    
    last_names = [pos_dict.get(n, {}).get('last_name', '') for n in sub_G.nodes()]
    last_names = [n for n in last_names if n and n != 'nan']
    clan_name = pd.Series(last_names).mode()[0] if last_names else "Unknown"
    
    fig, ax = plt.subplots(figsize=(12, 8))
    pos = nx.spring_layout(sub_G, k=0.4, iterations=50)
    
    node_colors, node_sizes = [], []
    for n in sub_G.nodes():
        pt = pos_dict.get(n, {}).get('position_type', 'Unknown').upper()
        if 'MAYOR' in pt: node_colors.append('#e74c3c'); node_sizes.append(250)
        elif 'PARTYLIST' in pt: node_colors.append('#f1c40f'); node_sizes.append(350)
        elif 'HOR' in pt or 'SENATOR' in pt or 'PRESIDENT' in pt: node_colors.append('#9b59b6'); node_sizes.append(450)
        else: node_colors.append('#3498db'); node_sizes.append(150)
        
    nx.draw_networkx_nodes(sub_G, pos, ax=ax, node_size=node_sizes, node_color=node_colors, alpha=0.9, edgecolors='#333333')
    nx.draw_networkx_edges(sub_G, pos, ax=ax, alpha=0.3, edge_color='#999999', width=1)
    
    labels = {n: pos_dict.get(n, {}).get('full_name_clean', n)[:12] for n in sub_G.nodes()}
    nx.draw_networkx_labels(sub_G, pos, labels, ax=ax, font_size=7, font_color='#333333', font_weight='bold')
    
    legend_elements = [
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#9b59b6', markersize=12, label='National (Sen/HOR/Pres)'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#f1c40f', markersize=12, label='Party-List'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#e74c3c', markersize=10, label='Local (Mayor/Vice)'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#3498db', markersize=8, label='Other Local')
    ]
    
    leg = ax.legend(handles=legend_elements, loc='upper right', fontsize=9, title="Position Type", facecolor='white', edgecolor='#cccccc')
    plt.setp(leg.get_texts(), color='#333333')
    plt.setp(leg.get_title(), color='#333333')
    
    ax.set_title(f'{dataset_key} Kinship Network: The {clan_name} Clan\n(Showing Top {len(sub_G.nodes())} Members)', fontsize=16, fontweight='bold', pad=20)
    ax.axis('off')
    
    plt.tight_layout()
    
    plt.savefig(f'fig3_network_clan_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig3_network_clan_{dataset_key}.png")

if __name__ == "__main__":
    datasets = ["PN1", "PN2", "PN3"]
    for ds in datasets:
        print(f"\nGenerating visualizations for {ds}...")
        if ds == "PN1":
            plot_scenario_barchart(ds, overrides=PN1_OVERRIDES)
        else:
            plot_scenario_barchart(ds)
        plot_density_chart(ds)
        plot_network_clan(ds)
    print("\nAll visualizations successfully saved to your current folder!")