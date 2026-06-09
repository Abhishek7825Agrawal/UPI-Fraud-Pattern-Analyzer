"""
behavioral_analytics.py — A.E.G.I.S Behavioral & Statistical Analytics
Category G — ML & Statistical Fraud Detection (4 aspects)

G01: Isolation Forest Anomaly (handled in ml_engine.py)
G02: Z-Score Amount Outlier
G03: Behavioral Drift Detection
G04: Peer Group Anomaly

All functions operate on the full enriched DataFrame and return per-transaction results.
"""

import numpy as np
import pandas as pd
import logging

logger = logging.getLogger(__name__)


def compute_zscore_outliers(df: pd.DataFrame) -> list:
    """
    G02: Z-Score Amount Outlier
    Detects transactions whose amount is >3 standard deviations from the
    population mean — flagging extreme statistical outliers.
    Returns list of dicts: {transaction_id, g02_score, g02_flag}
    """
    results = []
    pop_mean = df['amount'].mean()
    pop_std  = df['amount'].std()

    for _, row in df.iterrows():
        z = row.get('amount_zscore', 0)
        score = 0.0
        flag  = ""

        if pop_std > 0:
            abs_z = abs(z)
            if abs_z >= 5:
                score = 9.0
                flag  = (f"[G02·Z-SCORE] Amount ₹{row['amount']:,.0f} is {abs_z:.1f}σ from population mean "
                         f"(μ=₹{pop_mean:,.0f}) — extreme statistical outlier")
            elif abs_z >= 3:
                score = 6.0
                flag  = (f"[G02·Z-SCORE] Amount ₹{row['amount']:,.0f} is {abs_z:.1f}σ from population mean — statistical outlier")
            elif abs_z >= 2:
                score = 2.0
                flag  = f"[G02·Z-SCORE] Amount ₹{row['amount']:,.0f} is {abs_z:.1f}σ above normal — elevated"

        results.append({
            "transaction_id": row['transaction_id'],
            "g02_score": score,
            "g02_flag":  flag,
        })

    return results


def compute_behavioral_drift(df: pd.DataFrame) -> list:
    """
    G03: Behavioral Drift Detection
    Detects when a user's recent behavior (last 7 days) significantly differs
    from their historical baseline (30–90 day window).
    Flags: large increase in average amount, sudden increase in frequency.
    Returns list of dicts: {transaction_id, g03_score, g03_flag}
    """
    results = []
    df = df.copy().sort_values(['sender_id', 'timestamp'])

    # Compute per-sender rolling stats
    df_ts = df.set_index('timestamp')

    try:
        mean_7d  = (df_ts.groupby('sender_id')['amount'].rolling('7d').mean()
                    .reset_index(level=0, drop=True).reindex(df_ts.index).values)
        mean_30d = (df_ts.groupby('sender_id')['amount'].rolling('30d').mean()
                    .reset_index(level=0, drop=True).reindex(df_ts.index).values)
        count_7d  = (df_ts.groupby('sender_id')['amount'].rolling('7d').count()
                     .reset_index(level=0, drop=True).reindex(df_ts.index).values)
        count_30d = (df_ts.groupby('sender_id')['amount'].rolling('30d').count()
                     .reset_index(level=0, drop=True).reindex(df_ts.index).values)
    except Exception as e:
        logger.warning(f"Behavioral drift rolling computation failed: {e}")
        for _, row in df.iterrows():
            results.append({"transaction_id": row['transaction_id'], "g03_score": 0.0, "g03_flag": ""})
        return results

    for i, (_, row) in enumerate(df.iterrows()):
        score = 0.0
        flag  = ""

        m7  = mean_7d[i]  if not np.isnan(mean_7d[i])  else 0
        m30 = mean_30d[i] if not np.isnan(mean_30d[i]) else 0
        c7  = count_7d[i]  if not np.isnan(count_7d[i])  else 0
        c30 = count_30d[i] if not np.isnan(count_30d[i]) else 0

        # Amount drift: recent avg is much higher than historical
        if m30 > 100 and m7 > 0:
            drift_ratio = m7 / m30
            if drift_ratio > 5:
                score = 8.0
                flag  = (f"[G03·DRIFT] Sender's 7-day avg ₹{m7:,.0f} is {drift_ratio:.1f}× their 30-day avg ₹{m30:,.0f} — "
                         f"sudden behavioral shift (account compromise?)")
            elif drift_ratio > 3:
                score = 5.0
                flag  = (f"[G03·DRIFT] 7-day avg ₹{m7:,.0f} vs 30-day avg ₹{m30:,.0f} ({drift_ratio:.1f}×) — "
                         f"significant spending pattern change")

        # Frequency drift: suddenly much more active
        if c30 > 3 and c7 > 0:
            freq_rate_7  = c7 / 7.0
            freq_rate_30 = c30 / 30.0
            if freq_rate_30 > 0 and (freq_rate_7 / freq_rate_30) > 4:
                freq_score = min(7.0, (freq_rate_7 / freq_rate_30) * 1.5)
                if freq_score > score:
                    score = freq_score
                    freq_ratio = freq_rate_7 / freq_rate_30
                    flag  = (f"[G03·DRIFT-FREQ] Transaction frequency {freq_ratio:.1f}× higher than normal — "
                             f"unusual activity burst detected")

        results.append({
            "transaction_id": row['transaction_id'],
            "g03_score": score,
            "g03_flag":  flag,
        })

    return results


def compute_peer_group_anomaly(df: pd.DataFrame) -> list:
    """
    G04: Peer Group Anomaly
    Compares each transaction amount against the median for the same hour-of-day
    bucket across all users. Detects transactions that are outsized even for
    that specific time window.
    Returns list of dicts: {transaction_id, g04_score, g04_flag}
    """
    results = []

    # Compute hourly peer medians and 95th percentiles
    df['_hour'] = df['timestamp'].dt.hour
    peer_stats = df.groupby('_hour')['amount'].agg(
        peer_median='median',
        peer_p95=lambda x: x.quantile(0.95),
        peer_p99=lambda x: x.quantile(0.99),
    ).to_dict(orient='index')

    for _, row in df.iterrows():
        hour = int(row.get('hour_of_day', row['timestamp'].hour))
        amt  = row['amount']
        stats = peer_stats.get(hour, {})
        p99 = stats.get('peer_p99', amt)
        p95 = stats.get('peer_p95', amt)
        median = stats.get('peer_median', amt)

        score = 0.0
        flag  = ""

        if p99 > 0 and amt > p99 * 3:
            score = 8.0
            flag  = (f"[G04·PEER-ANOMALY] ₹{amt:,.0f} at {hour:02d}:00 is 3× above the 99th percentile "
                     f"(₹{p99:,.0f}) for that hour — extreme peer-group outlier")
        elif p95 > 0 and amt > p95 * 2:
            score = 5.0
            flag  = (f"[G04·PEER-ANOMALY] ₹{amt:,.0f} at {hour:02d}:00 is 2× above the 95th percentile "
                     f"(₹{p95:,.0f}) for that hour — peer-group outlier")
        elif median > 0 and amt > median * 10:
            score = 3.0
            flag  = (f"[G04·PEER-ANOMALY] ₹{amt:,.0f} at {hour:02d}:00 is 10× the median peer amount "
                     f"(₹{median:,.0f}) for that hour")

        results.append({
            "transaction_id": row['transaction_id'],
            "g04_score": score,
            "g04_flag":  flag,
        })

    df.drop(columns=['_hour'], inplace=True, errors='ignore')
    return results


def run_behavioral_analytics(df: pd.DataFrame) -> list:
    """
    Master function — runs all behavioral/statistical checks and merges results.
    Returns list of dicts per transaction with combined score and flags.
    """
    logger.info("Running behavioral analytics (G02, G03, G04)...")

    z_results    = compute_zscore_outliers(df)
    drift_results = compute_behavioral_drift(df)
    peer_results  = compute_peer_group_anomaly(df)

    # Index by transaction_id for fast lookup
    z_map     = {r['transaction_id']: r for r in z_results}
    drift_map = {r['transaction_id']: r for r in drift_results}
    peer_map  = {r['transaction_id']: r for r in peer_results}

    combined = []
    for txn_id in df['transaction_id']:
        z     = z_map.get(txn_id, {})
        drift = drift_map.get(txn_id, {})
        peer  = peer_map.get(txn_id, {})

        flags = []
        total_score = 0.0

        for src in [z, drift, peer]:
            s = src.get('g02_score', src.get('g03_score', src.get('g04_score', 0.0)))
            f = src.get('g02_flag', src.get('g03_flag', src.get('g04_flag', '')))
            if s > 0 and f:
                flags.append(f)
                total_score += s

        # Normalize to 0–100 scale (each check is 0–10)
        normalized = min(100.0, total_score * 5.0)

        combined.append({
            "transaction_id":   txn_id,
            "behavioral_score": normalized,
            "behavioral_flags": flags,
        })

    return combined
