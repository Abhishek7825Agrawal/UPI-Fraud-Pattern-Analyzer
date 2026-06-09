"""
risk_scoring.py — A.E.G.I.S End-to-End Fraud Analysis Pipeline
55-Aspect Fraud Detection — v4.0

Pipeline stages:
  1. Feature Engineering     — 28+ computed features
  2. Rule Engine (A–H)       — 44 rule-based checks (0–100 score)
  3. ML Engine (G01)         — Isolation Forest anomaly detection
  4. Behavioral Analytics    — Z-score, drift, peer-group (G02–G04)
  5. Graph Analysis (F01–F08)— 8 graph-based detectors
  6. Score Fusion            — Weighted combination → Final 0–100 score
  7. Risk Classification     — CRITICAL / HIGH / MEDIUM / LOW

Score Weights:
  Rules (A–H):         40%
  Graph (F):           25%
  ML (G01):            20%
  Behavioral (G02–G04): 15%
"""

import pandas as pd
import numpy as np
import logging

from .feature_engineering    import compute_features
from .rule_engine            import apply_rules
from .ml_engine              import train_and_predict_anomaly
from .behavioral_analytics   import run_behavioral_analytics
from .graph_analysis         import analyze_transaction_graph

logger = logging.getLogger(__name__)


def get_risk_level(score: float) -> str:
    """Classify a 0–100 risk score into four tiers."""
    if score >= 75:  return 'CRITICAL'
    if score >= 55:  return 'HIGH'
    if score >= 35:  return 'MEDIUM'
    return 'LOW'


def analyze_all_transactions(csv_path: str):
    """
    End-to-end 55-aspect fraud analysis pipeline.
    PDF-import safe: handles missing columns, duplicate txn IDs, non-sequential index.

    Returns:
        all_df     : pd.DataFrame — all transactions with scores
        flagged_df : pd.DataFrame — MEDIUM/HIGH/CRITICAL transactions only
        G          : nx.DiGraph  — transaction graph
    """
    logger.info(f"Starting 55-aspect analysis on: {csv_path}")

    # ── Load & Pre-process ───────────────────────────────────────────────────
    df = pd.read_csv(csv_path, encoding='utf-8')
    df['timestamp'] = pd.to_datetime(df['timestamp'])

    # Ensure required columns exist (PDF-parsed CSVs may be missing these)
    for col in ['location', 'device_id', 'upi_app']:
        if col not in df.columns:
            df[col] = 'unknown'

    # ── Stage 1: Feature Engineering ─────────────────────────────────────────
    logger.info("Stage 1: Feature Engineering...")
    df_features = compute_features(df)

    # Deduplicate before merge — PDF fallback parser can produce identical IDs
    df_features = df_features.drop_duplicates(subset=['transaction_id'])
    df_features = df_features.reset_index(drop=True)

    # ── Stage 2: Rule Engine (Categories A–H) ────────────────────────────────
    logger.info("Stage 2: Rule Engine (44 checks across 8 categories)...")
    rule_results = apply_rules(df_features)
    rule_df = pd.DataFrame(rule_results).drop_duplicates(subset=['transaction_id'])

    # ── Stage 3: ML Engine (G01 — Isolation Forest) ───────────────────────────
    logger.info("Stage 3: ML Anomaly Detection (Isolation Forest)...")
    if len(df_features) >= 10:
        ml_results = train_and_predict_anomaly(df_features)
        ml_df = pd.DataFrame(ml_results).drop_duplicates(subset=['transaction_id'])
    else:
        # Very small datasets — amount-based baseline
        ml_df = pd.DataFrame({
            'transaction_id': df_features['transaction_id'],
            'ml_anomaly_score': df_features['amount'].apply(
                lambda x: min(100, max(0, (x / 100000) * 60))
            ),
            'ml_is_anomaly': df_features['amount'] > 50000,
            'ml_flag': '',
        }).drop_duplicates(subset=['transaction_id'])

    # ── Stage 4: Behavioral Analytics (G02–G04) ───────────────────────────────
    logger.info("Stage 4: Behavioral Analytics (Z-score, Drift, Peer-group)...")
    try:
        behavioral_results = run_behavioral_analytics(df_features)
        beh_df = pd.DataFrame(behavioral_results).drop_duplicates(subset=['transaction_id'])
    except Exception as e:
        logger.warning(f"Behavioral analytics failed (non-critical): {e}")
        beh_df = pd.DataFrame({
            'transaction_id':   df_features['transaction_id'],
            'behavioral_score': 0.0,
            'behavioral_flags': [[] for _ in range(len(df_features))],
        })

    # ── Stage 5: Graph Analysis (F01–F08) ────────────────────────────────────
    logger.info("Stage 5: Graph Analysis (8 network detectors)...")
    graph_results, G = analyze_transaction_graph(df_features)
    graph_df = pd.DataFrame(graph_results).drop_duplicates(subset=['transaction_id'])

    # ── Stage 6: Merge All Results ────────────────────────────────────────────
    logger.info("Stage 6: Merging all analysis results...")
    final_df = df_features.merge(rule_df,  on='transaction_id', how='left')
    final_df = final_df.merge(ml_df,       on='transaction_id', how='left')
    final_df = final_df.merge(beh_df,      on='transaction_id', how='left')
    final_df = final_df.merge(graph_df,    on='transaction_id', how='left')

    # Fill merge-introduced NaNs with safe defaults
    final_df['rule_risk_score']   = final_df['rule_risk_score'].fillna(0)
    final_df['ml_anomaly_score']  = final_df['ml_anomaly_score'].fillna(0)
    final_df['ml_is_anomaly']     = final_df['ml_is_anomaly'].fillna(False)
    final_df['ml_flag']           = final_df['ml_flag'].fillna('')
    final_df['behavioral_score']  = final_df['behavioral_score'].fillna(0)
    final_df['graph_risk_score']  = final_df['graph_risk_score'].fillna(0)

    def _safe_list(v):
        if isinstance(v, list): return v
        return []

    final_df['rule_flags']       = final_df['rule_flags'].apply(_safe_list)
    final_df['graph_flags']      = final_df['graph_flags'].apply(_safe_list)
    final_df['behavioral_flags'] = final_df['behavioral_flags'].apply(_safe_list)

    # ── Stage 7: Score Fusion ─────────────────────────────────────────────────
    # Weights: Rules 40%, Graph 25%, ML 20%, Behavioral 15%
    final_df['final_risk_score'] = (
        (final_df['rule_risk_score']  * 0.40) +
        (final_df['graph_risk_score'] * 0.25) +
        (final_df['ml_anomaly_score'] * 0.20) +
        (final_df['behavioral_score'] * 0.15)
    ).clip(upper=100)

    # ── Stage 8: Risk Classification ──────────────────────────────────────────
    final_df['risk_level'] = final_df['final_risk_score'].apply(get_risk_level)

    # ── Stage 9: Explanation Compilation ──────────────────────────────────────
    def compile_explanation(row):
        expl = (
            _safe_list(row['rule_flags'])
            + _safe_list(row['graph_flags'])
            + _safe_list(row['behavioral_flags'])
        )
        # Add ML flag if anomaly detected
        ml_flag = row.get('ml_flag', '')
        if ml_flag and row.get('ml_is_anomaly', False):
            expl.append(ml_flag)
        return expl

    final_df['explanation'] = final_df.apply(compile_explanation, axis=1)

    # ── Stage 10: Aspect Breakdown (for detailed reporting) ────────────────────
    final_df['score_breakdown'] = final_df.apply(
        lambda row: {
            "rules":      round(float(row['rule_risk_score']), 1),
            "graph":      round(float(row['graph_risk_score']), 1),
            "ml":         round(float(row['ml_anomaly_score']), 1),
            "behavioral": round(float(row['behavioral_score']), 1),
            "final":      round(float(row['final_risk_score']), 1),
        }, axis=1
    )

    # ── Flag MEDIUM and above ─────────────────────────────────────────────────
    flagged_df = final_df[
        final_df['risk_level'].isin(['MEDIUM', 'HIGH', 'CRITICAL'])
    ].copy()
    flagged_df = flagged_df.sort_values(by='final_risk_score', ascending=False)

    total    = len(final_df)
    flagged  = len(flagged_df)
    critical = int((flagged_df['risk_level'] == 'CRITICAL').sum())
    high     = int((flagged_df['risk_level'] == 'HIGH').sum())
    medium   = int((flagged_df['risk_level'] == 'MEDIUM').sum())

    logger.info(
        f"Analysis complete: {total} txns | {flagged} flagged "
        f"({critical} CRITICAL, {high} HIGH, {medium} MEDIUM)"
    )

    return final_df, flagged_df, G
