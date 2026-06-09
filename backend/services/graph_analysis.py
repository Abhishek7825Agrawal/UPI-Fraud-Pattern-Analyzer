"""
graph_analysis.py — A.E.G.I.S Graph & Network Analysis Engine
Category F — Graph-Based Fraud Detection (8 aspects)

F01: Mule Account via PageRank (high centrality = money funnel)
F02: Money Layering — hop count through intermediaries
F03: Fan-In Pattern — many senders → one receiver
F04: Fan-Out Pattern — one sender → many receivers
F05: Cycle Detection — A→B→C→A circular money flow
F06: Bridge Account — connects otherwise isolated fraud clusters
F07: Clique / Syndicate — tight group of mutually transacting accounts
F08: Isolated High-Value Edge — single massive transfer between strangers
"""

import networkx as nx
import numpy as np
import logging

logger = logging.getLogger(__name__)


def analyze_transaction_graph(df):
    """
    Builds a directed weighted transaction graph and computes 8 graph-based
    fraud indicators per transaction.

    Returns (results: list[dict], G: nx.DiGraph)
    """
    G = nx.DiGraph()

    # ── Build graph ──────────────────────────────────────────────────────────
    for _, row in df.iterrows():
        sender   = row['sender_id']
        receiver = row['receiver_id']
        amount   = float(row['amount'])

        if G.has_edge(sender, receiver):
            G[sender][receiver]['weight'] += amount
            G[sender][receiver]['count']  += 1
        else:
            G.add_edge(sender, receiver, weight=amount, count=1)

    # ── F01: PageRank (high = central money funnel node) ─────────────────────
    try:
        pagerank = nx.pagerank(G, weight='weight', max_iter=200)
    except Exception:
        pagerank = {n: 0.0 for n in G.nodes()}

    pr_values = list(pagerank.values())
    pr_p90    = float(np.percentile(pr_values, 90)) if pr_values else 0.001
    pr_p99    = float(np.percentile(pr_values, 99)) if pr_values else 0.001

    # ── F02: In-degree and Out-degree (fan-in / fan-out) ─────────────────────
    in_degrees  = dict(G.in_degree())
    out_degrees = dict(G.out_degree())

    # ── F03: Betweenness centrality (bridge accounts) ─────────────────────────
    try:
        if G.number_of_nodes() <= 2000:
            betweenness = nx.betweenness_centrality(G, weight='weight', normalized=True)
        else:
            # Sample for large graphs
            betweenness = nx.betweenness_centrality(G, k=500, weight='weight', normalized=True)
    except Exception:
        betweenness = {n: 0.0 for n in G.nodes()}

    bc_values = list(betweenness.values())
    bc_p90    = float(np.percentile(bc_values, 90)) if bc_values else 0.001

    # ── F05: Cycle Detection (strongly connected components > size 2) ─────────
    # Nodes that are part of cycles
    try:
        sccs = list(nx.strongly_connected_components(G))
        cycle_nodes = set()
        for scc in sccs:
            if len(scc) >= 2:
                cycle_nodes.update(scc)
    except Exception:
        cycle_nodes = set()

    # ── F07: Clique-like detection (dense sub-graphs — syndicates) ────────────
    try:
        # Convert to undirected for clique finding
        G_undirected = G.to_undirected()
        # Find nodes with high local clustering coefficient
        clustering   = nx.clustering(G_undirected)
    except Exception:
        clustering = {n: 0.0 for n in G.nodes()}

    # ── Edge-level stats for F08 (isolated high-value edges) ─────────────────
    all_edge_weights = [G[u][v]['weight'] for u, v in G.edges()]
    edge_p95 = float(np.percentile(all_edge_weights, 95)) if all_edge_weights else 0

    # ── Compute per-transaction results ──────────────────────────────────────
    results = []

    for _, row in df.iterrows():
        sender   = row['sender_id']
        receiver = row['receiver_id']

        graph_risk_score = 0.0
        graph_flags      = []

        recv_in_degree  = in_degrees.get(receiver, 0)
        recv_out_degree = out_degrees.get(receiver, 0)
        send_out_degree = out_degrees.get(sender, 0)
        recv_pr         = pagerank.get(receiver, 0.0)
        send_pr         = pagerank.get(sender, 0.0)
        recv_bc         = betweenness.get(receiver, 0.0)
        send_bc         = betweenness.get(sender, 0.0)
        recv_clust      = clustering.get(receiver, 0.0)
        send_clust      = clustering.get(sender, 0.0)
        edge_weight     = G[sender][receiver]['weight'] if G.has_edge(sender, receiver) else 0

        # ── F01: PageRank Mule ───────────────────────────────────────────────
        if recv_pr >= pr_p99 * 2:
            graph_flags.append(
                f"[F01·PAGERANK] Receiver is top-tier money funnel node (PR={recv_pr:.4f}) — high-value mule account"
            )
            graph_risk_score += 9.0
        elif recv_pr >= pr_p90:
            graph_flags.append(
                f"[F01·PAGERANK] Receiver in top 10% of transaction graph by PageRank (PR={recv_pr:.4f}) — mule indicator"
            )
            graph_risk_score += 5.0

        # ── F02: Money Layering (many outgoing edges from receiver = pass-through) ─
        # Receiver immediately forwards: high in AND out degree
        if recv_in_degree >= 5 and recv_out_degree >= 5:
            graph_flags.append(
                f"[F02·LAYERING] Receiver has {recv_in_degree} in-edges and {recv_out_degree} out-edges — "
                f"classic pass-through / layering node"
            )
            graph_risk_score += 7.0
        elif recv_in_degree >= 3 and recv_out_degree >= 3:
            graph_flags.append(
                f"[F02·LAYERING] Receiver {recv_in_degree}↓ {recv_out_degree}↑ — intermediary layering pattern"
            )
            graph_risk_score += 4.0

        # ── F03: Fan-In (many senders → one receiver) ────────────────────────
        if recv_in_degree > 20:
            graph_flags.append(
                f"[F03·FAN-IN] Receiver has {recv_in_degree} unique senders — extreme fan-in / mule aggregation"
            )
            graph_risk_score += min(9.0, 5.0 + (recv_in_degree - 20) * 0.1)
        elif recv_in_degree > 10:
            graph_flags.append(
                f"[F03·FAN-IN] Receiver has {recv_in_degree} unique senders — high fan-in pattern"
            )
            graph_risk_score += 5.0

        # ── F04: Fan-Out (one sender → many receivers) ────────────────────────
        if send_out_degree > 20:
            graph_flags.append(
                f"[F04·FAN-OUT] Sender disperses to {send_out_degree} unique receivers — mass fund dispersal"
            )
            graph_risk_score += 7.0
        elif send_out_degree > 10:
            graph_flags.append(
                f"[F04·FAN-OUT] Sender contacts {send_out_degree} unique receivers — multi-mule dispersal"
            )
            graph_risk_score += 4.0

        # ── F05: Cycle Detection ─────────────────────────────────────────────
        if sender in cycle_nodes and receiver in cycle_nodes:
            graph_flags.append(
                f"[F05·CYCLE] Both sender and receiver are in circular money flow — "
                f"round-tripping / money laundering cycle"
            )
            graph_risk_score += 8.0
        elif sender in cycle_nodes or receiver in cycle_nodes:
            graph_flags.append(
                f"[F05·CYCLE] Transaction involves a node in a circular money flow cycle"
            )
            graph_risk_score += 4.0

        # ── F06: Bridge Account (high betweenness centrality) ─────────────────
        max_bc = max(recv_bc, send_bc)
        if max_bc >= bc_p90 * 3:
            node_label = "Receiver" if recv_bc >= send_bc else "Sender"
            graph_flags.append(
                f"[F06·BRIDGE] {node_label} is a bridge node (BC={max_bc:.4f}) — "
                f"connects separate fraud clusters"
            )
            graph_risk_score += 7.0
        elif max_bc >= bc_p90:
            graph_flags.append(
                f"[F06·BRIDGE] High betweenness centrality (BC={max_bc:.4f}) — possible network bridge / coordinator"
            )
            graph_risk_score += 3.0

        # ── F07: Clique / Syndicate ───────────────────────────────────────────
        max_clust = max(recv_clust, send_clust)
        if max_clust > 0.7 and (recv_in_degree >= 3 or send_out_degree >= 3):
            graph_flags.append(
                f"[F07·SYNDICATE] High clustering coefficient ({max_clust:.2f}) — "
                f"tight-knit fraud syndicate / organized crime group"
            )
            graph_risk_score += 7.0
        elif max_clust > 0.5 and (recv_in_degree >= 3 or send_out_degree >= 3):
            graph_flags.append(
                f"[F07·SYNDICATE] Elevated clustering ({max_clust:.2f}) — likely part of coordinated fraud group"
            )
            graph_risk_score += 3.0

        # ── F08: Isolated High-Value Edge ─────────────────────────────────────
        if (edge_weight > edge_p95 * 3
                and recv_in_degree == 1
                and send_out_degree == 1):
            graph_flags.append(
                f"[F08·HI-VAL-EDGE] ₹{edge_weight:,.0f} single-edge transfer between two otherwise unconnected accounts — "
                f"isolated large transfer (hawala / direct mule payment)"
            )
            graph_risk_score += 8.0
        elif edge_weight > edge_p95 * 2 and recv_in_degree <= 2:
            graph_flags.append(
                f"[F08·HI-VAL-EDGE] ₹{edge_weight:,.0f} outsized edge weight to low-activity receiver — "
                f"unusual large transfer pattern"
            )
            graph_risk_score += 4.0

        # Cap and store
        graph_risk_score = min(100.0, graph_risk_score * 6.5)  # scale 0–10→0–65 headroom

        results.append({
            "transaction_id":       row['transaction_id'],
            "receiver_in_degree":   recv_in_degree,
            "receiver_pagerank":    recv_pr,
            "graph_risk_score":     graph_risk_score,
            "graph_flags":          graph_flags,
        })

    return results, G
