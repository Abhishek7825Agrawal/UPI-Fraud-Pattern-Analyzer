"""
ml_engine.py — A.E.G.I.S ML Anomaly Detection Engine

Supports two modes:
  1. PREDICT mode (default): loads a pre-trained model from disk and scores new transactions.
  2. TRAIN mode: trains a fresh Isolation Forest on the provided data, saves model + scaler.

The model is trained on the Bank Statement real-world fraud data + synthetic normal data,
then used to score any future bank statement uploaded.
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

# ─── Feature columns used by the ML model ────────────────────────────────────
ML_FEATURES = [
    'amount', 'time_gap_seconds', 'tx_count_2m', 'amount_ratio',
    'is_new_receiver', 'is_new_device', 'is_new_location',
    'hour_of_day', 'is_night_transaction', 'is_round_amount',
    'tx_count_30m', 'amount_std_30m',
]


def _get_feature_matrix(df: pd.DataFrame) -> np.ndarray:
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
    try:
        import joblib
    except ImportError:
        import pickle as joblib

    os.makedirs(MODEL_DIR, exist_ok=True)

    bundle = {
        'model': model,
        'scaler': scaler,
        'features': feature_names,
        'version': '3.0',
    }
    try:
        import joblib as jl
        jl.dump(bundle, MODEL_PATH)
    except Exception:
        import pickle
        with open(MODEL_PATH, 'wb') as f:
            pickle.dump(bundle, f)

    logger.info(f"Model saved → {MODEL_PATH}")


def load_model():
    """Load a pre-trained model bundle from disk. Returns None if not found."""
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
        logger.info(f"Pre-trained model loaded from {MODEL_PATH}")
        return bundle
    except Exception as e:
        logger.warning(f"Could not load saved model: {e}")
        return None


def train_model(df: pd.DataFrame, contamination: float = 0.15):
    """
    Train an Isolation Forest on the given DataFrame and save to disk.
    Higher contamination (0.15) because bank statement data is heavily fraud-laden.
    """
    df = df.reset_index(drop=True)
    X_raw, feature_names = _get_feature_matrix(df)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    model = IsolationForest(
        n_estimators=200,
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
    Trains an Isolation Forest model to detect anomalous transactions.
    Uses positional enumeration (not DataFrame index) to avoid IndexError
    when data comes from PDF parse / concat with non-sequential index.

    If a pre-trained model exists on disk, it uses that for scoring.
    Otherwise, trains inline (original behavior).
    """
    df = df.reset_index(drop=True)  # BUG FIX: ensure 0-based integer index

    # ── Try to load pre-trained model ────────────────────────────────────────
    bundle = load_model()

    if bundle is not None:
        model = bundle['model']
        scaler = bundle['scaler']
        saved_features = bundle.get('features', ML_FEATURES)

        # Align current data features with saved model's features
        available = [f for f in saved_features if f in df.columns]
        if len(available) < 3:
            logger.warning("Too few matching features for saved model — retraining inline.")
            bundle = None  # Force inline training

    if bundle is None:
        # ── Inline training (fallback / first run) ───────────────────────────
        logger.info("No pre-trained model — training inline on current data.")

        features = ['amount', 'time_gap_seconds', 'tx_count_2m', 'amount_ratio',
                     'is_new_receiver', 'is_new_device', 'is_new_location']

        X = df[features].copy()
        for col in X.columns:
            if X[col].dtype == 'bool':
                X[col] = X[col].astype(int)
        X = X.fillna(0).replace([np.inf, -np.inf], 0)

        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)

        model = IsolationForest(contamination=0.05, random_state=42)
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

    # Predict (-1 is anomaly, 1 is normal)
    predictions = model.predict(X_scaled)

    # Get anomaly scores (lower = more anomalous)
    scores = model.decision_function(X_scaled)

    # Normalize to 0-100  (100 = highly anomalous)
    normalized_scores = [max(0, min(100, 50 - s * 100)) for s in scores]

    results = []
    # BUG FIX: use positional enumerate — not df.index — to index the numpy arrays
    for pos, (_, row) in enumerate(df.iterrows()):
        results.append({
            "transaction_id":  row['transaction_id'],
            "ml_anomaly_score": normalized_scores[pos],
            "ml_is_anomaly":    bool(predictions[pos] == -1),
        })

    return results
