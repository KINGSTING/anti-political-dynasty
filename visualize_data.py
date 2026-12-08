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
    "S1": {"label": "HB 8389", "group": "Actual", "k": 2, "temporal": "simultaneous", "jurisdiction": "same_lgu", "party_list": False, "resolution": "post_election"},
    "S2": {"label": "SB 1901", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "first_to_file"},
    "S3": {"label": "SB 1548/18", "group": "Actual", "k": 4, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "first_to_file"},
    "S4": {"label": "SB 1854", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "nationwide_blanket", "party_list": True, "resolution": "first_to_file"},
    "S5": {"label": "SB 285", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "tiered_grid", "party_list": True, "resolution": "joint_manifestation"},
    "S6": {"label": "SB 1558", "group": "Actual", "k": 3, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": False, "resolution": "lottery"},
    "S7": {"label": "SB 1616", "group": "Actual", "k": 2, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": False, "resolution": "summary_proceedings"},
    "H1": {"label": "H1 (HB+Succ)", "group": "Hypothetical", "k": 2, "temporal": "both", "jurisdiction": "same_lgu", "party_list": False, "resolution": "remove_later"},
    "H2": {"label": "H2 (Vert Sim)", "group": "Hypothetical", "k": 2, "temporal": "simultaneous", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "remove_later"},
    "H3": {"label": "H3 (3rd Deg)", "group": "Hypothetical", "k": 3, "temporal": "both", "jurisdiction": "vertical_interlock", "party_list": True, "resolution": "remove_later"}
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
            'is_incumbent': bool(info.get('is_incumbent', True)),
            'home_psgc': ''
        }
    for _, row in nodes.iterrows():
        pid = str(row['person_id'])
        if pid in pos_dict:
            pos_dict[pid]['home_psgc'] = row['home_psgc']
            pos_dict[pid]['last_name'] = str(row.get('last_name', ''))
            pos_dict[pid]['full_name_clean'] = str(row.get('full_name_clean', ''))
            
    return nodes, edges, pos_dict

def run_sim(df_nodes, edges, positions_dict, axes):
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
            
            is_partyA, is_partyB = bool(re.search(r'party', posA, re.I)), bool(re.search(r'party', posB, re.I))
            if not axes['party_list'] and (is_partyA or is_partyB): continue
            
            is_natA, is_natB = bool(is_nat.search(posA)), bool(is_nat.search(posB))
            jur = axes['jurisdiction']
            if jur != 'nationwide_blanket':
                psgcA, psgcB = infoA.get('home_psgc', ''), infoB.get('home_psgc', '')
                if jur == 'same_lgu':
                    if not (is_natA and is_natB):
                        if len(psgcA) >= 4 and len(psgcB) >= 4 and psgcA[:4] != psgcB[:4]: continue
                elif jur in ['vertical_interlock', 'tiered_grid']:
                    if not (is_natA or is_natB):
                        if len(psgcA) >= 4 and len(psgcB) >= 4 and psgcA[:4] != psgcB[:4]: continue

            if axes['resolution'] in ['remove_all', 'joint_manifestation']:
                disq.add(a); disq.add(b)
            else:
                disq.add(b)
    return len(disq)

# ==========================================
# 3. VISUALIZATION FUNCTIONS
# ==========================================
def plot_scenario_barchart(dataset_key):
    """Chart: Bar chart comparing all scenarios for a specific dataset."""
    nodes, edges, pos = load_data(dataset_key)
    results = []
    
    for key, sc in SCENARIOS.items():
        dq = run_sim(nodes, edges, pos, sc)
        results.append({'Scenario': key, 'DQ': dq, 'Group': sc['group']})
        
    df = pd.DataFrame(results)
    
    fig, ax = plt.subplots(figsize=(12, 6))
    
    # Adjusted colors for white background
    bar_colors = df['Group'].map({'Actual': '#3498db', 'Hypothetical': '#9b59b6'}).tolist()
    bars = ax.bar(df['Scenario'], df['DQ'], color=bar_colors, edgecolor='none', linewidth=0.5)
    
    # Highlight S5 (SB 285)
    if len(bars) >= 5:
        bars[4].set_edgecolor('#e74c3c')
        bars[4].set_linewidth(2)
        ax.annotate('SB 285 Peak', xy=(4, df['DQ'].iloc[4]), xytext=(4, df['DQ'].iloc[4] + (max(df['DQ'])*0.1)),
                    arrowprops=dict(facecolor='#e74c3c', shrink=0.05, width=2, headwidth=8),
                    fontsize=10, color='#c0392b', ha='center', fontweight='bold')
        
    ax.set_ylabel('Officials Disqualified', fontsize=12, fontweight='bold')
    ax.set_title(f'{dataset_key} Ex-Ante Simulation: Scenario Comparison', fontsize=16, fontweight='bold', pad=20)
    
    legend_elements = [Line2D([0], [0], color='#3498db', lw=4, label='Actual Bills'), 
                       Line2D([0], [0], color='#9b59b6', lw=4, label='Hypothetical')]
    ax.legend(handles=legend_elements, loc='upper right')
    
    plt.xticks(rotation=45, ha='right')
    plt.tight_layout()
    
    # Change transparent=True if you want no background
    plt.savefig(f'fig1_scenario_comparison_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig1_scenario_comparison_{dataset_key}.png")

def plot_density_chart(dataset_key):
    """Chart: Horizontal bar chart showing dynasty density by position."""
    nodes, edges, pos_dict = load_data(dataset_key)
    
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
    colors = ['#e74c3c' if 'PARTYLIST' in x else '#3498db' for x in breakdown.index]
    bars = ax.barh(breakdown.index, breakdown['Dynastic'], color=colors, edgecolor='none', linewidth=0.5)
    
    for bar, (idx, row) in zip(bars, breakdown.iterrows()):
        pct = (row['Dynastic'] / row['Total']) * 100
        ax.text(bar.get_width() + (max(breakdown['Dynastic'])*0.02), bar.get_y() + bar.get_height()/2, 
                f"{int(row['Dynastic'])} / {int(row['Total'])} ({pct:.1f}%)", 
                va='center', fontsize=9, fontweight='bold', color='#333333')

    ax.set_xlabel('Number of Dynastic Officials', fontsize=12, fontweight='bold')
    ax.set_title(f'{dataset_key} Dynasty Density by Position', fontsize=16, fontweight='bold', pad=15)
    plt.tight_layout()
    
    # Change transparent=True if you want no background
    plt.savefig(f'fig2_density_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig2_density_{dataset_key}.png")

def plot_network_clan(dataset_key):
    """Chart: Network Graph of the largest mega-clan."""
    nodes, edges, pos_dict = load_data(dataset_key)
    
    G = nx.Graph()
    for _, row in edges.iterrows():
        G.add_edge(str(row['person_a_id']), str(row['person_b_id']))
        
    if len(G.nodes()) == 0: return

    largest_cc = max(nx.connected_components(G), key=len)
    sub_G = G.subgraph(largest_cc)
    
    # Limit to top 80 nodes to prevent visual clutter in massive clans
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
    # Adjusted edge color for white background
    nx.draw_networkx_edges(sub_G, pos, ax=ax, alpha=0.3, edge_color='#999999', width=1)
    
    labels = {n: pos_dict.get(n, {}).get('full_name_clean', n)[:12] for n in sub_G.nodes()}
    # Adjusted label color to dark grey
    nx.draw_networkx_labels(sub_G, pos, labels, ax=ax, font_size=7, font_color='#333333', font_weight='bold')
    
    legend_elements = [
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#9b59b6', markersize=12, label='National (Sen/HOR/Pres)'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#f1c40f', markersize=12, label='Party-List'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#e74c3c', markersize=10, label='Local (Mayor/Vice)'),
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#3498db', markersize=8, label='Other Local')
    ]
    
    # Adjusted legend background and text color
    leg = ax.legend(handles=legend_elements, loc='upper right', fontsize=9, title="Position Type", facecolor='white', edgecolor='#cccccc')
    plt.setp(leg.get_texts(), color='#333333')
    plt.setp(leg.get_title(), color='#333333')
    
    ax.set_title(f'{dataset_key} Kinship Network: The {clan_name} Clan\n(Showing Top {len(sub_G.nodes())} Members)', fontsize=16, fontweight='bold', pad=20)
    ax.axis('off')
    
    plt.tight_layout()
    
    # Change transparent=True if you want no background
    plt.savefig(f'fig3_network_clan_{dataset_key}.png', dpi=300, bbox_inches='tight', facecolor=fig.get_facecolor(), transparent=False)
    plt.close()
    print(f"Saved: fig3_network_clan_{dataset_key}.png")

if __name__ == "__main__":
    datasets = ["PN1", "PN2", "PN3"]
    for ds in datasets:
        print(f"\nGenerating visualizations for {ds}...")
        plot_scenario_barchart(ds)
        plot_density_chart(ds)
        plot_network_clan(ds)
    print("\nAll visualizations successfully saved to your current folder!")