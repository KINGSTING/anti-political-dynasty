import json
import pandas as pd
import networkx as nx

# 1. Load nodes and edges
with open("web\data\PN2_positions.json", "r") as f:
    positions = json.load(f)

edges_df = pd.read_csv("web\data\PN2_edges.csv")

# 2. Build graph
G = nx.Graph()
for node_id, info in positions.items():
    G.add_node(node_id, **info)

for _, row in edges_df.iterrows():
    G.add_edge(row["person_a_id"], row["person_b_id"], relation=row["relation_label"])

# 3. Identify incumbents and non-incumbents
incumbents = {node for node, attr in G.nodes(data=True) if attr.get("is_incumbent") is True}
non_incumbents = set(G.nodes()) - incumbents

# 4. Keep non-incumbents only if they share a kinship edge with at least one incumbent
connected_predecessors = {
    ni for ni in non_incumbents 
    if any(neighbor in incumbents for neighbor in G.neighbors(ni))
}

# 5. Final kept nodes
nodes_to_keep = incumbents | connected_predecessors

# Subgraph with only incumbents and their related predecessors
G_filtered = G.subgraph(nodes_to_keep).copy()

print(f"Original nodes: {G.number_of_nodes()}")
print(f"Filtered nodes: {G_filtered.number_of_nodes()}")