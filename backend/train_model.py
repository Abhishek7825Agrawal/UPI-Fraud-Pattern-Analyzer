"""
train_model.py — Train the A.E.G.I.S fraud detection model from the bank statement Excel file.

Usage:
    python train_model.py

This script:
1. Reads the Bank Statement Excel file
2. Parses it using the excel_parser
3. Generates synthetic normal transactions to balance the dataset
4. Combines real + synthetic data
5. Runs feature engineering
6. Trains & saves the ML model to disk (data/models/)
7. Runs full analysis pipeline and outputs training summary
"""

import os
import sys
import io

# Fix Windows console encoding for Unicode output
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import logging
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# Add parent directories to path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from services.excel_parser import parse_bank_statement_excel
from services.feature_engineering import compute_features
from services.ml_engine import train_model as ml_train_model
from services.risk_scoring import analyze_all_transactions

logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger("train")

# ─── Paths ────────────────────────────────────────────────────────────────────
PROJECT_DIR  = os.path.normpath(os.path.join(BASE_DIR, ".."))
EXCEL_PATH   = os.path.join(PROJECT_DIR, "Bank Statement", "1 (29).xlsx")
DATA_DIR     = os.path.join(PROJECT_DIR, "data")
CSV_PATH     = os.path.join(DATA_DIR, "synthetic_transactions.csv")
MODEL_DIR    = os.path.join(DATA_DIR, "models")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)


def generate_complementary_normal_data(real_df: pd.DataFrame, n_normal: int = 3000) -> pd.DataFrame:
    """
    Generate synthetic NORMAL transactions that complement the real fraud data.
    This helps the ML model learn what normal vs suspicious looks like.
    """
    logger.info(f"Generating {n_normal} synthetic normal transactions...")

    np.random.seed(42)

    # Extract real senders/receivers from the fraud data
    real_senders = real_df['sender_id'].unique().tolist()
    real_receivers = real_df['receiver_id'].unique().tolist()

    # Create pool of normal users (separate from fraud actors)
    normal_users = [f"normal_user{i}@okaxis" for i in range(1, 201)]
    normal_merchants = [f"merchant{i}@paytm" for i in range(1, 31)]

    locations = ["Mumbai", "Delhi", "Bangalore", "Hyderabad", "Pune",
                 "Chennai", "Kolkata", "Ahmedabad", "Jaipur", "Lucknow"]
    upi_apps = ["gpay", "phonepe", "paytm", "bhim", "amazonpay"]

    # Get the date range from real data
    min_date = real_df['timestamp'].min()
    max_date = real_df['timestamp'].max()
    date_range_days = max((max_date - min_date).days, 7)

    records = []
    for i in range(n_normal):
        sender = np.random.choice(normal_users)
        receiver = np.random.choice(normal_users + normal_merchants)
        while sender == receiver:
            receiver = np.random.choice(normal_users + normal_merchants)

        # Normal amounts: mostly small daily transactions
        amount = max(10, np.random.lognormal(mean=6.5, sigma=1.2))  # ~650 avg, long tail
        amount = min(amount, 50000)  # Cap at 50K for normal
        amount = round(amount, 2)

        # Normal hours: 6 AM to 11 PM
        ts = min_date + timedelta(days=np.random.uniform(0, date_range_days))
        ts = ts.replace(hour=np.random.randint(6, 23), minute=np.random.randint(0, 59),
                        second=np.random.randint(0, 59))

        records.append({
            "transaction_id":   f"NORM{i:06d}",
            "sender_id":        sender,
            "receiver_id":      receiver,
            "timestamp":        ts,
            "amount":           amount,
            "type":             "DEBIT",
            "narration":        "Normal UPI payment",
            "location":         np.random.choice(locations),
            "device_id":        f"DEV-NORM{np.random.randint(1, 100):04d}",
            "upi_app":          np.random.choice(upi_apps),
            "is_fraud_label":   0,
        })

    # Also add some normal transactions involving real fraud accounts (at different times/amounts)
    # This makes the model smarter at distinguishing
    for i in range(min(500, n_normal // 3)):
        sender = np.random.choice(normal_users)
        receiver = np.random.choice(real_receivers[:5]) if len(real_receivers) >= 5 else np.random.choice(normal_merchants)

        amount = round(max(10, np.random.normal(500, 200)), 2)
        ts = min_date - timedelta(days=np.random.randint(5, 30))
        ts = ts.replace(hour=np.random.randint(8, 20), minute=np.random.randint(0, 59))

        records.append({
            "transaction_id":   f"NORMX{i:05d}",
            "sender_id":        sender,
            "receiver_id":      receiver,
            "timestamp":        ts,
            "amount":           amount,
            "type":             "DEBIT",
            "narration":        "Normal transaction to known receiver",
            "location":         np.random.choice(locations),
            "device_id":        f"DEV-NORM{np.random.randint(100, 200):04d}",
            "upi_app":          np.random.choice(upi_apps),
            "is_fraud_label":   0,
        })

    return pd.DataFrame(records)


def train():
    """Main training pipeline."""
    print("=" * 70)
    print("  A.E.G.I.S — Fraud Detection Model Training Pipeline")
    print("=" * 70)

    # ── Step 1: Parse Excel bank statement ─────────────────────────────────
    if not os.path.exists(EXCEL_PATH):
        logger.error(f"Bank statement not found at: {EXCEL_PATH}")
        logger.info("Looking for Excel files in Bank Statement folder...")
        stmt_dir = os.path.join(PROJECT_DIR, "Bank Statement")
        if os.path.exists(stmt_dir):
            files = [f for f in os.listdir(stmt_dir) if f.endswith(('.xlsx', '.xls'))]
            if files:
                logger.info(f"Found: {files}")
            else:
                logger.error("No Excel files found in Bank Statement folder!")
        return

    print(f"\n[1/6] Parsing Excel: {os.path.basename(EXCEL_PATH)}")
    temp_csv = os.path.join(DATA_DIR, "_temp_real_data.csv")
    try:
        summary = parse_bank_statement_excel(EXCEL_PATH, temp_csv)
        print(f"       Format: {summary['format_type']}")
        print(f"       Banks: {summary['bank_detected']}")
        print(f"       Rows parsed: {summary['total_rows']}")
        print(f"       Layers found: {summary.get('layers_found', [])}")
        if summary.get('warnings'):
            for w in summary['warnings']:
                print(f"       Warning: {w}")
    except Exception as e:
        logger.error(f"Failed to parse Excel: {e}")
        import traceback
        traceback.print_exc()
        return

    # ── Step 2: Load parsed real data ──────────────────────────────────────
    print(f"\n[2/6] Loading parsed real fraud data...")
    real_df = pd.read_csv(temp_csv, encoding='utf-8')
    real_df['timestamp'] = pd.to_datetime(real_df['timestamp'])

    # Mark all as fraud (since this is a cyber crime money trail)
    if 'is_fraud_label' not in real_df.columns:
        real_df['is_fraud_label'] = 1
    else:
        # Override — police cyber cell data is ALL suspicious
        real_df['is_fraud_label'] = real_df['is_fraud_label'].fillna(1).astype(int)

    print(f"       Real fraud transactions: {len(real_df)}")
    print(f"       Date range: {real_df['timestamp'].min()} to {real_df['timestamp'].max()}")
    print(f"       Total amount: INR {real_df['amount'].sum():,.2f}")
    print(f"       Unique senders: {real_df['sender_id'].nunique()}")
    print(f"       Unique receivers: {real_df['receiver_id'].nunique()}")

    # ── Step 3: Generate complementary normal data ─────────────────────────
    print(f"\n[3/6] Generating complementary normal transactions...")
    normal_df = generate_complementary_normal_data(real_df, n_normal=3000)
    print(f"       Normal transactions generated: {len(normal_df)}")

    # ── Step 4: Combine & Save ─────────────────────────────────────────────
    print(f"\n[4/6] Combining real + synthetic data...")
    combined = pd.concat([real_df, normal_df], ignore_index=True)

    # Ensure all required columns exist
    for col in ['location', 'device_id', 'upi_app']:
        if col not in combined.columns:
            combined[col] = 'unknown'

    combined['timestamp'] = pd.to_datetime(combined['timestamp'])
    combined = combined.sort_values('timestamp').reset_index(drop=True)

    # Ensure no duplicate transaction IDs
    combined = combined.drop_duplicates(subset=['transaction_id'])

    combined.to_csv(CSV_PATH, index=False, encoding='utf-8')

    fraud_count = int(combined['is_fraud_label'].sum()) if 'is_fraud_label' in combined.columns else 0
    total = len(combined)
    print(f"       Combined dataset: {total} transactions")
    print(f"       Fraud: {fraud_count} ({fraud_count/total*100:.1f}%)")
    print(f"       Normal: {total - fraud_count} ({(total-fraud_count)/total*100:.1f}%)")
    print(f"       Saved to: {CSV_PATH}")

    # ── Step 5: Train & Save ML Model ──────────────────────────────────────
    print(f"\n[5/6] Training ML model (Isolation Forest)...")
    try:
        # Run feature engineering first
        df_features = compute_features(combined)
        df_features = df_features.drop_duplicates(subset=['transaction_id']).reset_index(drop=True)

        # Train and save the model
        model, scaler, feature_names = ml_train_model(df_features, contamination=0.12)
        print(f"       Model trained on {len(df_features)} samples")
        print(f"       Features used: {len(feature_names)}")
        print(f"       Feature list: {feature_names}")
        print(f"       Model saved to: data/models/fraud_model.pkl")
    except Exception as e:
        logger.error(f"ML training failed: {e}")
        import traceback
        traceback.print_exc()
        print("       Warning: ML training failed but continuing with analysis...")

    # ── Step 6: Run Full Analysis Pipeline ─────────────────────────────────
    print(f"\n[6/6] Running full analysis pipeline (Feature Eng -> Rules -> ML -> Graph)...")
    try:
        all_df, flagged_df, G = analyze_all_transactions(CSV_PATH)

        critical = int((flagged_df['risk_level'] == 'CRITICAL').sum())
        high     = int((flagged_df['risk_level'] == 'HIGH').sum())
        medium   = int((flagged_df['risk_level'] == 'MEDIUM').sum())

        print(f"\n{'=' * 70}")
        print(f"  TRAINING COMPLETE — MODEL READY!")
        print(f"{'=' * 70}")
        print(f"  Total transactions analyzed: {len(all_df)}")
        print(f"  Flagged as suspicious:       {len(flagged_df)}")
        print(f"  CRITICAL alerts:              {critical}")
        print(f"  HIGH alerts:                 {high}")
        print(f"  MEDIUM alerts:                {medium}")
        print(f"")

        # Show top suspects
        if len(flagged_df) > 0:
            print(f"  TOP SUSPECTS:")
            top_senders = (flagged_df.groupby('sender_id')
                          .agg(
                              txn_count=('transaction_id', 'count'),
                              total_amount=('amount', 'sum'),
                              max_risk=('final_risk_score', 'max')
                          )
                          .sort_values('max_risk', ascending=False)
                          .head(10))

            for i, (sender, row) in enumerate(top_senders.iterrows(), 1):
                print(f"     {i:2d}. {sender:40s} Risk: {row['max_risk']:.1f}  |  {int(row['txn_count'])} txns  |  INR {row['total_amount']:,.0f}")

        print(f"\n  Backend ready! Start with: python main.py")
        print(f"  Then open: http://127.0.0.1:8000")
        print(f"{'=' * 70}\n")

    except Exception as e:
        logger.error(f"Analysis pipeline failed: {e}")
        import traceback
        traceback.print_exc()
        print(f"\n  Warning: Analysis had errors but model is saved. Backend should still work.")
        print(f"  Start backend: python main.py")

    # Cleanup temp file
    if os.path.exists(temp_csv):
        os.remove(temp_csv)


if __name__ == "__main__":
    train()
