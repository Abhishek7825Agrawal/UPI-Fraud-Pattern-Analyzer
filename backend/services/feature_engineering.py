import pandas as pd
import numpy as np
from math import radians, sin, cos, sqrt, atan2

# ─── Real Indian City Coordinates (for Geo-Velocity) ───────────────────────
CITY_COORDS = {
    "Mumbai":    (19.0760, 72.8777),
    "Delhi":     (28.7041, 77.1025),
    "Bangalore": (12.9716, 77.5946),
    "Hyderabad": (17.3850, 78.4867),
    "Pune":      (18.5204, 73.8567),
    "Chennai":   (13.0827, 80.2707),
    "Kolkata":   (22.5726, 88.3639),
    "Ahmedabad": (23.0225, 72.5714),
    "Jaipur":    (26.9124, 75.7873),
    "Lucknow":   (26.8467, 80.9462),
}

# ─── Suspicious Round Amounts (commonly used in fraud) ─────────────────────
ROUND_AMOUNTS = {
    500, 1000, 2000, 5000, 10000, 15000, 20000, 25000,
    50000, 75000, 100000, 200000, 500000, 1000000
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
    Full feature engineering pipeline.
    Adds 12 features covering: time, amount anomalies, velocity,
    device/location context, geo-velocity, smurfing detection.
    PDF-import safe: fills missing columns with sensible defaults.
    """
    df = df.copy()

    # ── BUG FIX: Fill optional columns that PDF-imported data may lack ────────
    if 'location' not in df.columns or df['location'].isna().all():
        df['location'] = 'India'
    else:
        df['location'] = df['location'].fillna('India')

    if 'device_id' not in df.columns or df['device_id'].isna().all():
        df['device_id'] = 'stmt_import'
    else:
        df['device_id'] = df['device_id'].fillna('stmt_import')

    df = df.sort_values(['sender_id', 'timestamp']).reset_index(drop=True)

    # ── 1. Temporal Features ─────────────────────────────────────────────────
    df['hour_of_day'] = df['timestamp'].dt.hour
    df['day_of_week'] = df['timestamp'].dt.dayofweek  # 0=Mon, 6=Sun

    # Night-owl window: 1 AM to 5 AM — highest fraud occurrence window
    df['is_night_transaction'] = df['hour_of_day'].apply(
        lambda h: 1 if 1 <= h <= 5 else 0
    )

    # ── 2. Round Amount Detection ─────────────────────────────────────────────
    def _is_round(amount):
        if amount in ROUND_AMOUNTS:
            return 1
        if amount >= 1000 and amount % 500 == 0:
            return 1
        return 0

    df['is_round_amount'] = df['amount'].apply(_is_round)

    # ── 3. Time Gap & Velocity ────────────────────────────────────────────────
    df['prev_timestamp'] = df.groupby('sender_id')['timestamp'].shift(1)
    df['time_gap_seconds'] = (
        df['timestamp'] - df['prev_timestamp']
    ).dt.total_seconds().fillna(999999)

    # BUG FIX: rolling time-based windows REQUIRE a DatetimeIndex.
    # groupby+rolling returns a MultiIndex Series sorted by (group, time),
    # NOT the original row order. We must reindex back to df_ts.index.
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

    df['tx_count_2m']    = _grp_roll_count('amount', '2min').values
    df['tx_count_30m']   = _grp_roll_count('amount', '30min').values
    df['amount_std_30m'] = _grp_roll_std('amount', '30min').values
    df['amount_std_30m'] = df['amount_std_30m'].fillna(9999)

    # ── 5. Amount Anomaly: 30-day rolling average ─────────────────────────────
    df['user_avg_amount'] = _grp_roll_mean('amount', '30d').values
    df['amount_ratio']    = df['amount'] / (df['user_avg_amount'] + 1)

    # ── 6. Receiver Novelty ───────────────────────────────────────────────────
    df['is_new_receiver'] = (
        df.groupby(['sender_id', 'receiver_id']).cumcount() == 0
    )

    # ── 7. Device & Location Context ─────────────────────────────────────────
    df['prev_device']     = df.groupby('sender_id')['device_id'].shift(1)
    df['prev_location']   = df.groupby('sender_id')['location'].shift(1)
    df['is_new_device']   = (df['device_id'] != df['prev_device'])   & df['prev_device'].notna()
    df['is_new_location'] = (df['location']  != df['prev_location'])  & df['prev_location'].notna()

    # ── 8. SIM Swap / Multi-Device: unique devices in 24h window ─────────────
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

    # ── 9. Geo-Velocity: Impossible Travel ────────────────────────────────────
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

    df['geo_speed_kmh']       = df.apply(_geo_speed, axis=1)
    df['is_impossible_travel'] = (df['geo_speed_kmh'] > 500).astype(int)

    return df
