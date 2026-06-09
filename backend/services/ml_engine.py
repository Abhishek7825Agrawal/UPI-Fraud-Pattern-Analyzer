"""
ml_engine.py — A.E.G.I.S ML Anomaly Detection Engine

Supports two modes:
  1. PREDICT mode (default): loads a pre-trained model from disk and scores new transactions.
  2. TRAIN mode: trains a fresh Isolation Forest on the provided data, saves model + scaler.

G01: Isolation Forest Anomaly — multidimensional statistical outlier detection.
     Uses expanded feature set covering all 55 detection aspects.
"""

import os
import logging
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)

# ─── Paths ────────────────────────────────────────────────────────────────────
MODEL_DIR   = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "models"))
MODEL_PATH  = os.path.join(MODEL_DIR, "fraud_model.pkl")
SCALER_PATH = os.path.join(MODEL_DIR, "fraud_scaler.pkl")

# ─── Expanded feature columns for the ML model (G01) ─────────────────────────
# Covers all engineered features from feature_engineering.py
ML_FEATURES = [
    # Original core features
    'amount', 'time_gap_seconds', 'tx_count_2m', 'amount_ratio',
    'is_new_receiver', 'is_new_device', 'is_new_location',
    'hour_of_day', 'is_night_transaction', 'is_round_amount',
    'tx_count_30m', 'amount_std_30m',
    # New features from expanded feature engineering
    'tx_count_1h', 'tx_count_24h',
    'unique_recv_1h',
    'is_near_threshold',
    'narration_scam_flag', 'narration_kw_count',
    'is_weekend', 'is_month_end',
    'sender_txn_age_days', 'days_since_last_txn',
    'recv_unique_senders',
    'same_second_count',
    'is_escalating',
    'amount_zscore',
    'is_fraud_hub_location',
    'device_shared_accounts',
    'is_shared_device',
    'is_first_device_use',
    'unique_devices_24h',
    'geo_speed_kmh',
    'is_impossible_travel',
    'is_high_fan_in_receiver',
]


def _get_feature_matrix(df: pd.DataFrame) -> tuple:
    """Extract and clean the feature matrix from a DataFrame."""
    available = [f for f in ML_FEATURES if f in df.columns]
    if not available:
        # Absolute fallback — use the original minimal set
        available = ['amount', 'time_gap_seconds', 'tx_count_2m', 'amount_ratio',
                     'is_new_receiver', 'is_new_device', 'is_new_location']
        available = [f for f in available if f in df.columns]

    X = df[available].copy()

    # Convert booleans to int
    for col in X.columns:
        if X[col].dtype == 'bool':
            X[col] = X[col].astype(int)

    X = X.fillna(0).replace([np.inf, -np.inf], 0)
    return X.values, available


def save_model(model, scaler, feature_names: list):
    """Persist the trained model + scaler + feature list to disk."""
    os.makedirs(MODEL_DIR, exist_ok=True)

    bundle = {
        'model':    model,
        'scaler':   scaler,
        'features': feature_names,
        'version':  '4.0',  # bumped for 55-aspect build
    }
    try:
        import joblib as jl
        jl.dump(bundle, MODEL_PATH)
    except Exception:
        import pickle
        with open(MODEL_PATH, 'wb') as f:
            pickle.dump(bundle, f)

    logger.info(f"Model saved → {MODEL_PATH} ({len(feature_names)} features, v4.0)")


def load_model():
    """Load a pre-trained model bundle from disk. Returns None if not found or outdated."""
    if not os.path.exists(MODEL_PATH):
        return None
    try:
        try:
            import joblib
            bundle = joblib.load(MODEL_PATH)
        except Exception:
            import pickle
            with open(MODEL_PATH, 'rb') as f:
                bundle = pickle.load(f)

        # Invalidate models trained before v4.0 (feature set changed)
        if bundle.get('version', '1.0') < '4.0':
            logger.info("Saved model is pre-v4.0 — retraining with expanded features.")
            return None

        logger.info(f"Pre-trained model v{bundle.get('version','?')} loaded from {MODEL_PATH}")
        return bundle
    except Exception as e:
        logger.warning(f"Could not load saved model: {e}")
        return None


def train_model(df: pd.DataFrame, contamination: float = 0.15):
    """
    Train an Isolation Forest on the given DataFrame and save to disk.
    contamination=0.15 because bank statement data is heavily fraud-laden.
    Uses the full expanded 33-feature set.
    """
    df = df.reset_index(drop=True)
    X_raw, feature_names = _get_feature_matrix(df)

    scaler   = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    model = IsolationForest(
        n_estimators=300,
        contamination=contamination,
        max_samples='auto',
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_scaled)

    save_model(model, scaler, feature_names)
    logger.info(f"Model trained on {len(df)} samples with {len(feature_names)} features.")
    return model, scaler, feature_names


def train_and_predict_anomaly(df: pd.DataFrame):
    """
    G01: Isolation Forest — multidimensional anomaly detection.
    Trains or loads an Isolation Forest to score each transaction.

    Returns list of dicts: {transaction_id, ml_anomaly_score, ml_is_anomaly}
    ml_anomaly_score is normalized to 0–100 (100 = highly anomalous).
    """
    df = df.reset_index(drop=True)  # ensure 0-based integer index

    # ── Try to load pre-trained model ────────────────────────────────────────
    bundle = load_model()

    if bundle is not None:
        model  = bundle['model']
        scaler = bundle['scaler']
        saved_features = bundle.get('features', ML_FEATURES)

        available = [f for f in saved_features if f in df.columns]
        if len(available) < 3:
            logger.warning("Too few matching features for saved model — retraining inline.")
            bundle = None

    if bundle is None:
        # ── Inline training (fallback / first run) ───────────────────────────
        logger.info("No pre-trained model — training inline on current data.")

        # Use whichever expanded features are available
        features = [f for f in ML_FEATURES if f in df.columns]
        if len(features) < 3:
            features = ['amount', 'time_gap_seconds', 'tx_count_2m']
            features = [f for f in features if f in df.columns]

        X = df[features].copy()
        for col in X.columns:
            if X[col].dtype == 'bool':
                X[col] = X[col].astype(int)
        X = X.fillna(0).replace([np.inf, -np.inf], 0)

        scaler   = StandardScaler()
        X_scaled = scaler.fit_transform(X)

        # Higher contamination for real-world cyber cell data
        contamination = min(0.15, max(0.01, 0.1))
        model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            random_state=42,
            n_jobs=-1,
        )
        model.fit(X_scaled)
        available = features
    else:
        # Use saved model's features
        X = df[available].copy()
        for col in X.columns:
            if X[col].dtype == 'bool':
                X[col] = X[col].astype(int)
        X = X.fillna(0).replace([np.inf, -np.inf], 0)
        X_scaled = scaler.transform(X)

    # ── Predict (-1 is anomaly, 1 is normal) ─────────────────────────────────
    predictions = model.predict(X_scaled)

    # Anomaly score: lower decision_function → more anomalous → higher score
    scores = model.decision_function(X_scaled)
    normalized_scores = [max(0.0, min(100.0, 50.0 - s * 100)) for s in scores]

    results = []
    for pos, (_, row) in enumerate(df.iterrows()):
        is_anomaly = bool(predictions[pos] == -1)
        ml_score   = normalized_scores[pos]

        flag = ""
        if is_anomaly:
            flag = f"[G01·AI-ANOMALY] Isolation Forest detected multidimensional anomaly (Score: {ml_score:.1f}/100) — statistical outlier across {len(available)} feature dimensions"

        results.append({
            "transaction_id":   row['transaction_id'],
            "ml_anomaly_score": ml_score,
            "ml_is_anomaly":    is_anomaly,
            "ml_flag":          flag,
        })

    flagged_count = sum(1 for r in results if r['ml_is_anomaly'])
    logger.info(f"Isolation Forest: {flagged_count}/{len(results)} transactions flagged as anomalous.")
    return results
