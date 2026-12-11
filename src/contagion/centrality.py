"""Centrality of each sample bank on the risk graph (edge debtor -> creditor).

Edges point the way losses travel: if bank j fails, the loss reaches its creditor i.
"""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd


# Build the weighted risk graph for the first n nodes only, which drops the external node.
# "distance" = 1 / weight, so a large exposure counts as a short path for contagion.
def risk_graph(E, n: int, min_weight: float = 1e-9) -> nx.DiGraph:
    E = np.asarray(E, dtype=float)
    G = nx.DiGraph()
    G.add_nodes_from(range(n))   # keep isolated banks so every bank gets a score
    for i, j in zip(*np.nonzero(E[:n, :n] > min_weight)):
        if i != j:
            G.add_edge(int(j), int(i), weight=float(E[i, j]), distance=1.0 / float(E[i, j]))
    return G


# Four ways to rank banks, to compare later against simulated systemic importance:
# number of creditors, amount owed to them, how often a bank lies on strong contagion paths,
# and PageRank on the reversed graph (high if you owe much to banks that are themselves big debtors).
def centralities(E, n: int) -> pd.DataFrame:
    G = risk_graph(E, n)
    nodes = range(n)
    betweenness = nx.betweenness_centrality(G, weight="distance")
    pagerank = nx.pagerank(G.reverse(copy=True), weight="weight")
    return pd.DataFrame({
        "out_degree": [G.out_degree(i) for i in nodes],
        "out_strength": [G.out_degree(i, weight="weight") for i in nodes],
        "betweenness": [betweenness[i] for i in nodes],
        "pagerank_reversed": [pagerank[i] for i in nodes],
    })
