import pandas as pd
from .feature_engineering import compute_features
from .rule_engine import apply_rules
from .ml_engine import train_and_predict_anomaly
from .graph_analysis import analyze_transaction_graph

def analyze_all_transactions(csv_path):
    """
    End-to-end analysis pipeline.
    PDF-import safe: handles missing columns, duplicate txn IDs, non-sequential index.
    """
    df = pd.read_csv(csv_path, encoding='utf-8')
    df['timestamp'] = pd.to_datetime(df['timestamp'])

    # BUG FIX: ensure required columns exist (PDF-parsed CSVs may be missing these)
    for col in ['location', 'device_id', 'upi_app']:
        if col not in df.columns:
            df[col] = 'unknown'

    # 1. Feature Engineering
    df_features = compute_features(df)

    # BUG FIX: deduplicate transaction_id BEFORE merge — PDF fallback parser
    # can produce identical IDs causing a many-to-many merge explosion
    df_features = df_features.drop_duplicates(subset=['transaction_id'])
    df_features = df_features.reset_index(drop=True)   # keep 0-based index for ML

    # 2. Rule Engine
    rule_results = apply_rules(df_features)
    rule_df = pd.DataFrame(rule_results).drop_duplicates(subset=['transaction_id'])

    # 3. ML Engine — needs a reasonable number of rows to work
    if len(df_features) >= 10:
        ml_results = train_and_predict_anomaly(df_features)
        ml_df = pd.DataFrame(ml_results).drop_duplicates(subset=['transaction_id'])
    else:
        # For very small datasets, assign a baseline ML score from amount
        ml_df = pd.DataFrame({
            'transaction_id': df_features['transaction_id'],
            'ml_anomaly_score': df_features['amount'].apply(
                lambda x: min(100, max(0, (x / 100000) * 60))
            ),
            'ml_is_anomaly': df_features['amount'] > 50000,
        }).drop_duplicates(subset=['transaction_id'])

    # 4. Graph Analysis
    graph_results, G = analyze_transaction_graph(df_features)
    graph_df = pd.DataFrame(graph_results).drop_duplicates(subset=['transaction_id'])

    # Merge all results
    final_df = df_features.merge(rule_df,  on='transaction_id', how='left')
    final_df = final_df.merge(ml_df,   on='transaction_id', how='left')
    final_df = final_df.merge(graph_df, on='transaction_id', how='left')

    # Fill any merge-introduced NaNs with safe defaults
    final_df['rule_risk_score']  = final_df['rule_risk_score'].fillna(0)
    final_df['rule_flags']       = final_df['rule_flags'].apply(lambda x: x if isinstance(x, list) else [])
    final_df['ml_anomaly_score'] = final_df['ml_anomaly_score'].fillna(0)
    final_df['ml_is_anomaly']    = final_df['ml_is_anomaly'].fillna(False)
    final_df['graph_risk_score'] = final_df['graph_risk_score'].fillna(0)
    final_df['graph_flags']      = final_df['graph_flags'].apply(lambda x: x if isinstance(x, list) else [])

    # Compute Final Risk Score (0-100)
    # Weights: Rules (40%), ML (30%), Graph (30%)
    final_df['final_risk_score'] = (
        (final_df['rule_risk_score']  * 0.4) +
        (final_df['ml_anomaly_score'] * 0.3) +
        (final_df['graph_risk_score'] * 0.3)
    )

    # Cap at 100
    final_df['final_risk_score'] = final_df['final_risk_score'].clip(upper=100)

    # Assign Risk Level
    def get_risk_level(score):
        if score >= 80: return 'CRITICAL'
        if score >= 60: return 'HIGH'
        if score >= 40: return 'MEDIUM'
        return 'LOW'

    final_df['risk_level'] = final_df['final_risk_score'].apply(get_risk_level)

    # Compile explanations
    def compile_explanation(row):
        # BUG FIX: rule_flags / graph_flags can be NaN (float) after left-merge
        # if no rule / graph result matched that transaction_id.
        def _safe_list(v):
            if isinstance(v, list):
                return v
            return []
        expl = _safe_list(row['rule_flags']) + _safe_list(row['graph_flags'])
        if row.get('ml_is_anomaly'):
            ml_s = row.get('ml_anomaly_score', 0)
            try:
                expl.append(f"AI Anomaly detected (Score: {float(ml_s):.1f})")
            except (TypeError, ValueError):
                expl.append("AI Anomaly detected")
        return expl

    final_df['explanation'] = final_df.apply(compile_explanation, axis=1)

    # Flag MEDIUM and above
    flagged_df = final_df[final_df['risk_level'].isin(['MEDIUM', 'HIGH', 'CRITICAL'])].copy()

    # Sort by risk
    flagged_df = flagged_df.sort_values(by='final_risk_score', ascending=False)

    return final_df, flagged_df, G
