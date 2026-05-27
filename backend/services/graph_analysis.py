import networkx as nx

def analyze_transaction_graph(df):
    """
    Builds a directed graph of transactions to detect mule accounts.
    Returns graph centrality metrics and mule flags.
    """
    G = nx.DiGraph()
    
    # Build graph
    for _, row in df.iterrows():
        sender = row['sender_id']
        receiver = row['receiver_id']
        amount = row['amount']
        
        if G.has_edge(sender, receiver):
            G[sender][receiver]['weight'] += amount
            G[sender][receiver]['count'] += 1
        else:
            G.add_edge(sender, receiver, weight=amount, count=1)
            
    # Calculate In-Degree (Number of unique senders to a receiver)
    in_degrees = dict(G.in_degree())
    
    # Calculate PageRank (Helps identify central nodes in money flow)
    # Using weight for pagerank
    pagerank = nx.pagerank(G, weight='weight')
    
    results = []
    
    for _, row in df.iterrows():
        receiver = row['receiver_id']
        
        recv_in_degree = in_degrees.get(receiver, 0)
        recv_pagerank = pagerank.get(receiver, 0.0)
        
        graph_risk_score = 0
        graph_flags = []
        
        # Heuristic for Mule Account:
        # If receiver is receiving money from > 15 unique senders
        if recv_in_degree > 15:
            graph_flags.append(f"Mule Pattern: Receiver has {recv_in_degree} unique senders")
            graph_risk_score += min(100, (recv_in_degree - 15) * 5 + 50)
            
        results.append({
            "transaction_id": row['transaction_id'],
            "receiver_in_degree": recv_in_degree,
            "receiver_pagerank": recv_pagerank,
            "graph_risk_score": graph_risk_score,
            "graph_flags": graph_flags
        })
        
    return results, G
