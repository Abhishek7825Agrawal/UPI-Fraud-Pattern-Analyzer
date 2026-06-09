import pandas as pd
import numpy as np
import uuid
import random
from datetime import datetime, timedelta
import os

np.random.seed(42)
random.seed(42)

LOCATIONS = [
    "Mumbai", "Delhi", "Bangalore", "Hyderabad", "Pune",
    "Chennai", "Kolkata", "Ahmedabad", "Jaipur", "Lucknow"
]
UPI_PROVIDERS = ["@okaxis", "@ybl", "@paytm", "@oksbi", "@okicici", "@upi"]
ROUND_AMOUNTS  = [1000, 2000, 5000, 10000, 20000, 50000, 100000]


def _rand_ip():
    return f"{random.randint(1,255)}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(0,255)}"

def _rand_dev():
    return f"DEV-{uuid.uuid4().hex[:8].upper()}"

def _rand_upi(prefix="user"):
    return f"{prefix}{random.randint(1,9999)}{random.choice(UPI_PROVIDERS)}"


def generate_synthetic_data(num_records: int = 5000, output_path: str = "../data/synthetic_transactions.csv"):
    print(f"[Simulator] Generating {num_records} synthetic transactions …")

    # ── User Profiles ─────────────────────────────────────────────────────────
    users     = [f"user{i}@okaxis" for i in range(1, 501)]
    merchants = [f"merchant{i}@paytm" for i in range(1, 51)]

    profiles = {}
    for u in users:
        profiles[u] = {
            "device_id":    _rand_dev(),
            "base_ip":      _rand_ip(),
            "base_location": random.choice(LOCATIONS),
            "avg_amount":   random.uniform(200, 3000),
        }

    transactions = []
    start = datetime.now() - timedelta(days=30)

    def _tx(sender, receiver, ts, amount, device_id=None, ip=None, location=None, fraud=0):
        p = profiles.get(sender, {})
        return {
            "transaction_id": f"TXN{uuid.uuid4().hex.upper()}",
            "sender_id":   sender,
            "receiver_id": receiver,
            "timestamp":   ts.strftime("%Y-%m-%d %H:%M:%S"),
            "amount":      round(amount, 2),
            "device_id":   device_id  or p.get("device_id", _rand_dev()),
            "ip_address":  ip         or p.get("base_ip", _rand_ip()),
            "location":    location   or p.get("base_location", random.choice(LOCATIONS)),
            "is_fraud_label": fraud,
        }

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 0 — Normal Transactions (85% of data)
    # ────────────────────────────────────────────────────────────────────────
    normal_n = int(num_records * 0.85)
    for _ in range(normal_n):
        sender   = random.choice(users)
        receiver = random.choice(users + merchants)
        while sender == receiver:
            receiver = random.choice(users + merchants)
        p = profiles[sender]
        amount = max(10, np.random.normal(p["avg_amount"], p["avg_amount"] * 0.2))
        ts     = start + timedelta(days=random.uniform(0, 30))
        # Normal hours (6 AM – 11 PM)
        ts = ts.replace(hour=random.randint(6, 23), minute=random.randint(0, 59))
        transactions.append(_tx(sender, receiver, ts, amount))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 1 — Velocity Fraud (rapid-fire draining)
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 5):
        receiver = random.choice(users)
        base_ts  = start + timedelta(days=random.uniform(0, 30))
        for _ in range(random.randint(5, 8)):
            ts     = base_ts + timedelta(seconds=random.randint(10, 100))
            amount = random.uniform(800, 3000)
            transactions.append(_tx(sender, receiver, ts, amount, fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 2 — High-Value Anomaly (new device + far location)
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 10):
        p        = profiles[sender]
        receiver = _rand_upi("unknown")
        amount   = p["avg_amount"] * random.uniform(15, 30)
        ts       = start + timedelta(days=random.uniform(0, 30))
        new_loc  = random.choice([l for l in LOCATIONS if l != p["base_location"]])
        transactions.append(_tx(sender, receiver, ts, amount,
                                device_id=_rand_dev(), ip=_rand_ip(),
                                location=new_loc, fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 3 — Mule Account Rings
    # ────────────────────────────────────────────────────────────────────────
    scammers = ["mule_ring1@oksbi", "fake_ngo_trust@ybl", "scammer_boss@okicici"]
    for scammer in scammers:
        victims = random.sample(users, random.randint(20, 40))
        for sender in victims:
            amount = random.uniform(2000, 20000)
            ts     = start + timedelta(days=random.uniform(25, 30))
            transactions.append(_tx(sender, scammer, ts, amount, fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 4 — Smurfing / Structuring
    # Break ₹1L into many ₹9,500–₹9,999 chunks (just below ₹10k threshold)
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 8):
        receiver = _rand_upi("smurf_recv")
        base_ts  = start + timedelta(days=random.uniform(0, 29))
        for _ in range(random.randint(5, 10)):
            amount = random.uniform(9400, 9999)
            ts     = base_ts + timedelta(minutes=random.randint(2, 8))
            base_ts = ts
            transactions.append(_tx(sender, receiver, ts, amount, fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 5 — Night-Owl Fraud (1 AM – 5 AM)
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 12):
        receiver = _rand_upi("night_recv")
        ts_base  = start + timedelta(days=random.uniform(0, 30))
        ts       = ts_base.replace(hour=random.randint(1, 4), minute=random.randint(0, 59))
        amount   = profiles[sender]["avg_amount"] * random.uniform(5, 15)
        transactions.append(_tx(sender, receiver, ts, amount,
                                device_id=_rand_dev(), fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 6 — Round Amount OTP Fraud (social engineering)
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 10):
        receiver = _rand_upi("otp_scam")
        ts       = start + timedelta(days=random.uniform(0, 30))
        amount   = random.choice(ROUND_AMOUNTS)
        transactions.append(_tx(sender, receiver, ts, float(amount),
                                device_id=_rand_dev(), ip=_rand_ip(),
                                location=random.choice(LOCATIONS), fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 7 — Geo-Velocity / Impossible Travel
    # Same user transacts in Mumbai, then Delhi 3 minutes later
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 8):
        p       = profiles[sender]
        base_ts = start + timedelta(days=random.uniform(0, 29))
        # First tx in home city
        transactions.append(_tx(sender, random.choice(merchants), base_ts,
                                p["avg_amount"] * 1.2, location=p["base_location"]))
        # Second tx 3 min later, in a completely different city
        diff_city = random.choice([l for l in LOCATIONS if l != p["base_location"]])
        ts2 = base_ts + timedelta(minutes=3)
        transactions.append(_tx(sender, _rand_upi("geo_recv"), ts2,
                                p["avg_amount"] * 8,
                                device_id=_rand_dev(), ip=_rand_ip(),
                                location=diff_city, fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Scenario 8 — SIM Swap / Multi-Device
    # Same user, 4 different devices in 20 minutes
    # ────────────────────────────────────────────────────────────────────────
    for sender in random.sample(users, 6):
        base_ts  = start + timedelta(days=random.uniform(0, 30))
        receiver = _rand_upi("sim_swap")
        for i in range(4):
            ts     = base_ts + timedelta(minutes=i * 4)
            amount = random.uniform(3000, 15000)
            transactions.append(_tx(sender, receiver, ts, amount,
                                    device_id=_rand_dev(), ip=_rand_ip(),
                                    location=profiles[sender]["base_location"],
                                    fraud=1))

    # ────────────────────────────────────────────────────────────────────────
    # Finalize
    # ────────────────────────────────────────────────────────────────────────
    df = pd.DataFrame(transactions)
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.sort_values('timestamp').reset_index(drop=True)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    df.to_csv(output_path, index=False, encoding='utf-8')

    fraud_n = df['is_fraud_label'].sum()
    print(f"[Simulator] Done — {len(df)} total, {fraud_n} fraud ({fraud_n/len(df)*100:.1f}%)")
    print(f"[Simulator] Saved → {output_path}")
    return df


if __name__ == "__main__":
    generate_synthetic_data()
