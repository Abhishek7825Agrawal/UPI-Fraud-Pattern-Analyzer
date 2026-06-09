"""
feature_engineering.py — A.E.G.I.S Feature Engineering Pipeline
Computes all features needed by the 55-aspect fraud detection engine.
PDF-import safe: handles missing columns gracefully.
"""

import pandas as pd
import numpy as np
from math import radians, sin, cos, sqrt, atan2

# ─── Real Indian City Coordinates (for Geo-Velocity) ───────────────────────
CITY_COORDS = {
    "Mumbai":      (19.0760, 72.8777),
    "Delhi":       (28.7041, 77.1025),
    "Bangalore":   (12.9716, 77.5946),
    "Hyderabad":   (17.3850, 78.4867),
    "Pune":        (18.5204, 73.8567),
    "Chennai":     (13.0827, 80.2707),
    "Kolkata":     (22.5726, 88.3639),
    "Ahmedabad":   (23.0225, 72.5714),
    "Jaipur":      (26.9124, 75.7873),
    "Lucknow":     (26.8467, 80.9462),
    "Surat":       (21.1702, 72.8311),
    "Kanpur":      (26.4499, 80.3319),
    "Nagpur":      (21.1458, 79.0882),
    "Bhopal":      (23.2599, 77.4126),
    "Patna":       (25.5941, 85.1376),
    "Indore":      (22.7196, 75.8577),
    "Ranchi":      (23.3441, 85.3096),   # Jharkhand — cyber crime hub
    "Jamtara":     (24.0000, 86.8000),   # Jamtara — known fraud district
    "Deoghar":     (24.4853, 86.6944),
    "Dhanbad":     (23.7957, 86.4304),
    "Mewat":       (28.0000, 77.0000),   # Haryana fraud belt
    "Bharatpur":   (27.2152, 77.4914),   # Rajasthan fraud belt
    "Mathura":     (27.4924, 77.6737),
}

# Known cybercrime-prone districts / states (for corridor detection)
FRAUD_HUB_LOCATIONS = {
    "Jamtara", "Deoghar", "Dhanbad", "Ranchi", "Jharkhand",
    "Mewat", "Bharatpur", "Mathura", "Nuh",
    "Ahmedabad",  # SIM swap / courier fraud nexus
}

# ─── Suspicious Round Amounts (commonly used in UPI fraud) ──────────────────
ROUND_AMOUNTS = {
    500, 1000, 1500, 2000, 5000, 7500, 10000, 12000, 15000, 20000, 25000,
    50000, 75000, 100000, 150000, 200000, 500000, 1000000
}

# Amounts just below major reporting thresholds (structuring / smurfing)
THRESHOLD_PROBE_RANGES = [
    (9000, 9999),    # just below ₹10,000
    (49000, 49999),  # just below ₹50,000
    (99000, 99999),  # just below ₹1 lakh
    (199000, 199999),
    (499000, 499999),
]

# Narration keywords that match known scam types
SCAM_KEYWORDS = {
    "lottery", "prize", "lucky", "winner", "refund", "cashback",
    "reward", "offer", "gift", "free", "earn", "investment", "return",
    "double", "scheme", "bonus", "upgrade", "otp", "verify", "kyc",
    "block", "suspend", "freeze", "agent", "officer", "court",
    "police", "cyber", "emi", "insurance", "claim", "commission",
    "job", "work from home", "task", "amazon", "flipkart", "helpdesk",
}


def haversine_km(lat1, lon1, lat2, lon2):
    """Haversine formula: distance in km between two GPS coordinates."""
    R = 6371
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2)**2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Full feature engineering pipeline — 28 features.
    Adds features covering: temporal, amount, velocity, receiver-novelty,
    device/location context, geo-velocity, smurfing, account-age,
    threshold-probing, narration keywords, peer-group, and receiver-behavior.
    PDF-import safe: fills missing columns with sensible defaults.
    """
    df = df.copy()

    # ── Fill optional columns that PDF-imported data may lack ────────────────
    if 'location' not in df.columns or df['location'].isna().all():
        df['location'] = 'India'
    else:
        df['location'] = df['location'].fillna('India')

    if 'device_id' not in df.columns or df['device_id'].isna().all():
        df['device_id'] = 'stmt_import'
    else:
        df['device_id'] = df['device_id'].fillna('stmt_import')

    if 'upi_app' not in df.columns:
        df['upi_app'] = 'unknown'
    else:
        df['upi_app'] = df['upi_app'].fillna('unknown')

    if 'narration' not in df.columns:
        df['narration'] = ''
    else:
        df['narration'] = df['narration'].fillna('').astype(str).str.lower()

    if 'type' not in df.columns:
        df['type'] = 'DEBIT'
    else:
        df['type'] = df['type'].fillna('DEBIT')

    df = df.sort_values(['sender_id', 'timestamp']).reset_index(drop=True)

    # ── 1. Temporal Features ─────────────────────────────────────────────────
    df['hour_of_day']  = df['timestamp'].dt.hour
    df['day_of_week']  = df['timestamp'].dt.dayofweek   # 0=Mon, 6=Sun
    df['day_of_month'] = df['timestamp'].dt.day
    df['month']        = df['timestamp'].dt.month

    # Night window: 1–5 AM
    df['is_night_transaction'] = df['hour_of_day'].apply(
        lambda h: 1 if 1 <= h <= 5 else 0
    )

    # Weekend flag
    df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)

    # Month-end flag (last 3 days)
    df['is_month_end'] = (df['day_of_month'] >= 28).astype(int)

    # ── 2. Round Amount Detection ─────────────────────────────────────────────
    def _is_round(amount):
        if amount in ROUND_AMOUNTS:
            return 1
        if amount >= 1000 and amount % 500 == 0:
            return 1
        return 0

    df['is_round_amount'] = df['amount'].apply(_is_round)

    # ── 3. Sub-Threshold Probing ─────────────────────────────────────────────
    def _is_near_threshold(amount):
        for lo, hi in THRESHOLD_PROBE_RANGES:
            if lo <= amount <= hi:
                return 1
        return 0

    df['is_near_threshold'] = df['amount'].apply(_is_near_threshold)

    # ── 4. Narration Keyword Scan ─────────────────────────────────────────────
    def _narration_flag(narration_text):
        if not narration_text:
            return 0
        text = str(narration_text).lower()
        for kw in SCAM_KEYWORDS:
            if kw in text:
                return 1
        return 0

    df['narration_scam_flag'] = df['narration'].apply(_narration_flag)

    # Count matched keywords for severity scoring
    def _narration_kw_count(narration_text):
        if not narration_text:
            return 0
        text = str(narration_text).lower()
        return sum(1 for kw in SCAM_KEYWORDS if kw in text)

    df['narration_kw_count'] = df['narration'].apply(_narration_kw_count)

    # ── 5. Time Gap & Velocity ────────────────────────────────────────────────
    df['prev_timestamp'] = df.groupby('sender_id')['timestamp'].shift(1)
    df['time_gap_seconds'] = (
        df['timestamp'] - df['prev_timestamp']
    ).dt.total_seconds().fillna(999999)

    # BUG FIX: rolling time-based windows REQUIRE a DatetimeIndex
    df_ts = df.set_index('timestamp')

    def _grp_roll_count(col, window):
        return (df_ts.groupby('sender_id')[col].rolling(window).count()
                .reset_index(level=0, drop=True).reindex(df_ts.index))

    def _grp_roll_std(col, window):
        return (df_ts.groupby('sender_id')[col].rolling(window).std()
                .reset_index(level=0, drop=True).reindex(df_ts.index))

    def _grp_roll_mean(col, window):
        return (df_ts.groupby('sender_id')[col].rolling(window).mean()
                .reset_index(level=0, drop=True).reindex(df_ts.index))

    def _grp_roll_nunique(col, window):
        return (df_ts.groupby('sender_id')[col].rolling(window)
                .apply(lambda x: x.nunique(), raw=False)
                .reset_index(level=0, drop=True).reindex(df_ts.index))

    df['tx_count_2m']    = _grp_roll_count('amount', '2min').values
    df['tx_count_30m']   = _grp_roll_count('amount', '30min').values
    df['tx_count_1h']    = _grp_roll_count('amount', '1h').values
    df['tx_count_24h']   = _grp_roll_count('amount', '24h').values
    df['amount_std_30m'] = _grp_roll_std('amount', '30min').values
    df['amount_std_30m'] = df['amount_std_30m'].fillna(9999)

    # Unique receivers in 1h window (rapid receiver rotation)
    try:
        df['_recv_code'] = df.groupby('sender_id')['receiver_id'].transform(
            lambda s: pd.Categorical(s).codes
        )
        df_ts3 = df.set_index('timestamp')
        df['unique_recv_1h'] = (
            df_ts3.groupby('sender_id')['_recv_code']
            .rolling('1h')
            .apply(lambda x: len(set(x.astype(int))), raw=True)
            .values
        )
        df.drop(columns=['_recv_code'], inplace=True)
    except Exception:
        df['unique_recv_1h'] = 1
    df['unique_recv_1h'] = df['unique_recv_1h'].fillna(1)

    # ── 6. Amount Anomaly: 30-day rolling average ─────────────────────────────
    df['user_avg_amount'] = _grp_roll_mean('amount', '30d').values
    df['user_avg_amount'] = df['user_avg_amount'].fillna(df['amount'])
    df['amount_ratio']    = df['amount'] / (df['user_avg_amount'] + 1)

    # ── 7. Receiver Novelty ───────────────────────────────────────────────────
    df['is_new_receiver'] = (
        df.groupby(['sender_id', 'receiver_id']).cumcount() == 0
    )

    # ── 8. Device & Location Context ─────────────────────────────────────────
    df['prev_device']     = df.groupby('sender_id')['device_id'].shift(1)
    df['prev_location']   = df.groupby('sender_id')['location'].shift(1)
    df['is_new_device']   = (df['device_id'] != df['prev_device'])   & df['prev_device'].notna()
    df['is_new_location'] = (df['location']  != df['prev_location'])  & df['prev_location'].notna()

    # Fraud hub location flag
    df['is_fraud_hub_location'] = df['location'].apply(
        lambda loc: 1 if str(loc) in FRAUD_HUB_LOCATIONS else 0
    )

    # ── 9. SIM Swap / Multi-Device: unique devices in 24h window ─────────────
    try:
        df['_dev_code'] = df.groupby('sender_id')['device_id'].transform(
            lambda s: pd.Categorical(s).codes
        )
        df_ts2 = df.set_index('timestamp')
        df['unique_devices_24h'] = (
            df_ts2.groupby('sender_id')['_dev_code']
            .rolling('24h')
            .apply(lambda x: len(set(x.astype(int))), raw=True)
            .values
        )
        df.drop(columns=['_dev_code'], inplace=True)
    except Exception:
        df['unique_devices_24h'] = 1
    df['unique_devices_24h'] = df['unique_devices_24h'].fillna(1)

    # ── 10. Geo-Velocity: Impossible Travel ───────────────────────────────────
    def _geo_speed(row):
        loc_now  = row['location']
        loc_prev = row['prev_location']
        if pd.isna(loc_prev) or loc_now == loc_prev:
            return 0.0
        gap_hrs = row['time_gap_seconds'] / 3600.0
        if gap_hrs <= 0 or gap_hrs >= 277:
            return 0.0
        c1 = CITY_COORDS.get(loc_now)
        c2 = CITY_COORDS.get(loc_prev)
        if not c1 or not c2:
            return 0.0
        dist = haversine_km(c1[0], c1[1], c2[0], c2[1])
        return dist / gap_hrs

    df['geo_speed_kmh']        = df.apply(_geo_speed, axis=1)
    df['is_impossible_travel'] = (df['geo_speed_kmh'] > 500).astype(int)

    # ── 11. Account Age Proxy (days since first observed txn) ─────────────────
    first_txn_per_sender = df.groupby('sender_id')['timestamp'].transform('min')
    df['sender_txn_age_days'] = (
        (df['timestamp'] - first_txn_per_sender).dt.total_seconds() / 86400.0
    ).fillna(0)

    # ── 12. Dormancy: time gap from previous txn in days ─────────────────────
    df['days_since_last_txn'] = df['time_gap_seconds'] / 86400.0
    df['days_since_last_txn'] = df['days_since_last_txn'].fillna(0)

    # ── 13. Receiver Behavior (incoming senders count) ────────────────────────
    # How many unique senders does each receiver have in the full dataset?
    recv_sender_counts = df.groupby('receiver_id')['sender_id'].transform('nunique')
    df['recv_unique_senders'] = recv_sender_counts.fillna(1)

    # ── 14. Same-Second Burst (bot/script indicator) ──────────────────────────
    df['same_second_count'] = df.groupby(
        ['sender_id', df['timestamp'].dt.floor('s')]
    )['transaction_id'].transform('count')
    df['same_second_count'] = df['same_second_count'].fillna(1)

    # ── 15. Escalating Amount (3+ consecutive increasing amounts) ────────────
    prev_amount = df.groupby('sender_id')['amount'].shift(1).fillna(0)
    prev2_amount = df.groupby('sender_id')['amount'].shift(2).fillna(0)
    df['is_escalating'] = (
        (df['amount'] > prev_amount) & (prev_amount > prev2_amount) & (prev2_amount > 0)
    ).astype(int)

    # ── 16. Population-level Z-Score ──────────────────────────────────────────
    pop_mean = df['amount'].mean()
    pop_std  = df['amount'].std()
    if pop_std > 0:
        df['amount_zscore'] = (df['amount'] - pop_mean) / pop_std
    else:
        df['amount_zscore'] = 0.0
    df['amount_zscore'] = df['amount_zscore'].fillna(0)

    # ── 17. Receiver-type flags (from sender perspective) ─────────────────────
    # Is this receiver receiving a lot from many unrelated senders?
    df['is_high_fan_in_receiver'] = (df['recv_unique_senders'] > 15).astype(int)

    # ── 18. Device ID shared across multiple UPI accounts ─────────────────────
    device_account_counts = df.groupby('device_id')['sender_id'].transform('nunique')
    df['device_shared_accounts'] = device_account_counts.fillna(1)
    df['is_shared_device'] = (df['device_shared_accounts'] > 2).astype(int)

    # ── 19. New Device + Large Txn (first device use is high value) ───────────
    df['is_first_device_use'] = (
        df.groupby(['sender_id', 'device_id']).cumcount() == 0
    ).astype(int)

    return df
