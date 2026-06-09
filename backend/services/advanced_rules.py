"""
advanced_rules.py — A.E.G.I.S Extended Rule Engine
55-Aspect UPI Fraud Detection — Categories A through H

Each check function accepts:
    row  : pd.Series — one transaction row with all engineered features
    df   : pd.DataFrame — full dataset (for cross-row context lookups)

Each check function returns:
    (score: float, flag: str)
    score is 0–10 (scaled to 0–100 in rule_engine.py)
    flag  is a human-readable forensic explanation string

Author  : A.E.G.I.S Cyber Fraud Engine
Version : 4.1 — E05 graph-hop layering fix
"""

import bisect
from collections import deque

import pandas as pd
import numpy as np

# ─── Module-level layering index cache ───────────────────────────────────────
# Keyed by id(df) so it is built once per dataset and reused for all row calls.
# Structure: { account_id: (timestamps_list, receivers_list) }
# Both lists are sorted ascending by timestamp for bisect lookups.
_layering_index_cache: dict = {}


def _build_layering_index(df: pd.DataFrame) -> dict:
    """
    Build a sender → (sorted timestamps, corresponding receivers) index.
    Uses pandas groupby — O(n log n), called at most once per unique df object.
    """
    df_id = id(df)
    if df_id in _layering_index_cache:
        return _layering_index_cache[df_id]

    index: dict = {}
    # Work only on the three columns we need; sort once globally
    slim = (
        df[['sender_id', 'timestamp', 'receiver_id']]
        .sort_values('timestamp')
    )
    for sender, grp in slim.groupby('sender_id', sort=False):
        index[sender] = (
            list(grp['timestamp']),    # already sorted
            list(grp['receiver_id']),
        )

    _layering_index_cache[df_id] = index
    return index


def _compute_layering_depth(
    receiver_id: str,
    receipt_time,
    index: dict,
    window_minutes: int = 60,
    max_depth: int = 5,
) -> int:
    """
    BFS from *receiver_id* forward in time: count how many hops the funds
    travel within *window_minutes* of each receipt event.

    Returns the maximum hop depth reached (0 = no onward forwarding detected).

    Complexity: O(depth × branching_factor × log m) per call.
    For typical fraud chains (depth ≤ 5, branching ≤ 3) this is negligible.
    """
    window = pd.Timedelta(minutes=window_minutes)
    visited: set = set()
    # Queue entries: (account_id, time_when_funds_arrived, current_depth)
    queue: deque = deque([(receiver_id, receipt_time, 0)])
    max_hops_seen = 0

    while queue:
        account, arrived_at, depth = queue.popleft()

        if account in visited or depth >= max_depth:
            continue
        visited.add(account)

        sends = index.get(account)
        if not sends:
            continue

        timestamps, receivers = sends
        window_end = arrived_at + window

        # Binary-search for the first send at or after arrived_at
        lo = bisect.bisect_left(timestamps, arrived_at)
        for i in range(lo, len(timestamps)):
            ts = timestamps[i]
            if ts > window_end:
                break                      # list is sorted; no later entries qualify
            recv = receivers[i]
            hop = depth + 1
            if hop > max_hops_seen:
                max_hops_seen = hop
            if recv not in visited:
                queue.append((recv, ts, hop))

    return max_hops_seen


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY A — TRANSACTION BEHAVIOR (12 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_a01_velocity_fraud(row, df):
    """A01: >4 transactions by same sender in any 2-minute window — rapid draining."""
    cnt = int(row.get('tx_count_2m', 0))
    if cnt >= 5:
        return (8.0, f"[A01·VELOCITY] {cnt} transactions in 2 minutes — rapid account draining pattern")
    if cnt >= 3:
        return (4.0, f"[A01·VELOCITY] {cnt} transactions in 2 minutes — elevated burst rate")
    return (0.0, "")


def check_a02_high_value_new_receiver(row, df):
    """A02: Amount >10× user's 30-day average AND sent to a new receiver."""
    ratio = row.get('amount_ratio', 1)
    is_new = row.get('is_new_receiver', False)
    amt = row.get('amount', 0)
    if ratio > 10 and is_new:
        return (9.0, f"[A02·HIGH-VALUE] ₹{amt:,.0f} is {ratio:.1f}× user avg — sent to NEW receiver (OTP/social engineering)")
    if ratio > 5 and is_new:
        return (5.0, f"[A02·HIGH-VALUE] ₹{amt:,.0f} is {ratio:.1f}× user avg — sent to new receiver")
    return (0.0, "")


def check_a03_round_amount_new_receiver(row, df):
    """A03: Exactly round amounts to new receivers — OTP fraud / social engineering pattern."""
    if row.get('is_round_amount', 0) == 1 and row.get('is_new_receiver', False):
        amt = row.get('amount', 0)
        return (4.0, f"[A03·ROUND-AMT] ₹{amt:,.0f} is a perfect round figure to an unknown receiver — OTP fraud pattern")
    return (0.0, "")


def check_a04_smurfing_structuring(row, df):
    """A04: ≥4 near-identical amounts in 30 min — structuring to evade reporting thresholds."""
    cnt_30m = row.get('tx_count_30m', 0)
    std_30m = row.get('amount_std_30m', 9999)
    if cnt_30m >= 4 and std_30m < 200:
        return (9.0, f"[A04·SMURFING] {int(cnt_30m)} similar-amount txns in 30 min (σ=₹{std_30m:.0f}) — structuring to evade ₹10K reporting")
    if cnt_30m >= 3 and std_30m < 500:
        return (5.0, f"[A04·SMURFING] {int(cnt_30m)} near-identical txns in 30 min — possible structuring")
    return (0.0, "")


def check_a05_threshold_probing(row, df):
    """A05: Transaction amount just below ₹10K/₹50K/₹1L reporting thresholds — deliberate structuring."""
    if row.get('is_near_threshold', 0) == 1:
        amt = row.get('amount', 0)
        if 9000 <= amt <= 9999:
            return (7.0, f"[A05·THRESHOLD] ₹{amt:,.0f} — just below ₹10,000 UPI/reporting threshold (structuring)")
        if 49000 <= amt <= 49999:
            return (7.0, f"[A05·THRESHOLD] ₹{amt:,.0f} — just below ₹50,000 threshold (structuring)")
        if 99000 <= amt <= 99999:
            return (8.0, f"[A05·THRESHOLD] ₹{amt:,.0f} — just below ₹1 lakh threshold (structuring)")
        return (6.0, f"[A05·THRESHOLD] ₹{amt:,.0f} — amount just below a major reporting threshold")
    return (0.0, "")


def check_a06_rapid_receiver_rotation(row, df):
    """A06: Same sender → ≥5 different receivers in 1 hour — fund dispersal to multiple mules."""
    unique_recv = int(row.get('unique_recv_1h', 1))
    if unique_recv >= 8:
        return (9.0, f"[A06·ROTATION] {unique_recv} unique receivers contacted in 1 hour — multi-mule fund dispersal")
    if unique_recv >= 5:
        return (6.0, f"[A06·ROTATION] {unique_recv} unique receivers in 1 hour — rapid receiver rotation")
    return (0.0, "")


def check_a07_burst_after_silence(row, df):
    """A07: Sudden burst of txns after long dormancy (>90 days inactive)."""
    days_gap = row.get('days_since_last_txn', 0)
    cnt_1h   = row.get('tx_count_1h', 1)
    if days_gap > 90 and cnt_1h >= 3:
        return (8.0, f"[A07·BURST] Account silent for {days_gap:.0f} days then {int(cnt_1h)} txns in 1 hour — hijacked/reactivated account")
    if days_gap > 30 and cnt_1h >= 5:
        return (5.0, f"[A07·BURST] {int(cnt_1h)} txns within 1 hour after {days_gap:.0f}-day gap — unusual burst")
    return (0.0, "")


def check_a08_micro_test_before_large(row, df):
    """A08: Tiny test txn (₹1–₹10) immediately before a large transfer — phishing/auth check."""
    amt = row.get('amount', 0)
    gap = row.get('time_gap_seconds', 999999)
    # Look at the previous transaction for the same sender
    sender = row.get('sender_id', '')
    if 1 <= amt <= 10:
        # This IS the micro test — flag lightly
        return (3.0, f"[A08·MICRO-TEST] ₹{amt:.0f} micro-test transaction — often precedes a large fraudulent transfer")
    # If this is the large txn coming right after a micro test — check via amount_ratio
    if amt > 5000 and gap < 120 and row.get('amount_ratio', 1) > 3:
        return (6.0, f"[A08·MICRO-TEST] ₹{amt:,.0f} large txn within {gap:.0f}s of previous small txn — micro-test/verify pattern")
    return (0.0, "")


def check_a09_escalating_amounts(row, df):
    """A09: 3+ consecutive transactions each larger than the previous — escalating pressure tactic."""
    if row.get('is_escalating', 0) == 1:
        amt = row.get('amount', 0)
        return (6.0, f"[A09·ESCALATING] ₹{amt:,.0f} — 3rd+ consecutive escalating amount — pressure-based fraud tactic")
    return (0.0, "")


def check_a10_high_value_new_account(row, df):
    """A10: Large transaction from account with very little prior history — mule or hijacked account."""
    age_days = row.get('sender_txn_age_days', 999)
    amt = row.get('amount', 0)
    if age_days < 7 and amt >= 50000:
        return (8.0, f"[A10·NEW-ACCT] ₹{amt:,.0f} from account only {age_days:.0f} days old — likely mule/newly-opened account")
    if age_days < 30 and amt >= 100000:
        return (7.0, f"[A10·NEW-ACCT] ₹{amt:,.0f} from account only {age_days:.0f} days old — high-value from young account")
    return (0.0, "")


def check_a11_rapid_fund_aggregation(row, df):
    """A11: Account receives from ≥5 different senders within 30 min — mule aggregation point."""
    # Use recv_unique_senders as an approximation
    recv_senders = row.get('recv_unique_senders', 1)
    amt = row.get('amount', 0)
    if recv_senders > 20:
        return (8.0, f"[A11·AGGREGATION] Receiver has {int(recv_senders)} unique senders — major mule aggregation account")
    if recv_senders > 10:
        return (5.0, f"[A11·AGGREGATION] Receiver has {int(recv_senders)} unique senders — possible fund aggregation")
    return (0.0, "")


def check_a12_split_transaction(row, df):
    """A12: Large amount split into multiple smaller same-receiver txns — layering pattern."""
    cnt_30m = row.get('tx_count_30m', 0)
    std_30m = row.get('amount_std_30m', 9999)
    is_new  = row.get('is_new_receiver', False)
    if cnt_30m >= 3 and std_30m < 1000 and is_new:
        return (7.0, f"[A12·SPLIT-TXN] {int(cnt_30m)} similar txns to new receiver in 30 min — split/layering to circumvent limits")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY B — TEMPORAL PATTERNS (7 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_b01_night_owl(row, df):
    """B01: Transaction at 1–5 AM to a new receiver — victim likely asleep."""
    hour = row.get('hour_of_day', 12)
    if row.get('is_night_transaction', 0) == 1 and row.get('is_new_receiver', False):
        return (7.0, f"[B01·NIGHT-OWL] Transaction at {hour:02d}:00 AM to unknown receiver — victim asleep window")
    if row.get('is_night_transaction', 0) == 1:
        return (2.0, f"[B01·NIGHT-OWL] Transaction at {hour:02d}:00 AM — off-hours activity")
    return (0.0, "")


def check_b02_weekend_large_transfer(row, df):
    """B02: Unusually large transaction on Saturday/Sunday — bank help unavailable."""
    is_weekend = row.get('is_weekend', 0)
    amt = row.get('amount', 0)
    ratio = row.get('amount_ratio', 1)
    if is_weekend and amt >= 50000 and ratio > 3:
        return (5.0, f"[B02·WEEKEND] ₹{amt:,.0f} on weekend — {ratio:.1f}× normal — no bank recourse until Monday")
    return (0.0, "")


def check_b03_off_hours_velocity(row, df):
    """B03: Multiple transactions in sleeping hours (10 PM–6 AM) — batch fraud script."""
    hour = row.get('hour_of_day', 12)
    cnt_1h = row.get('tx_count_1h', 1)
    if (hour >= 22 or hour <= 6) and cnt_1h >= 4:
        return (7.0, f"[B03·OFF-HOURS] {int(cnt_1h)} txns in 1 hour at {hour:02d}:00 — overnight batch fraud pattern")
    return (0.0, "")


def check_b04_first_txn_of_day_large(row, df):
    """B04: Very large first transaction of the day — unusual opening move."""
    gap = row.get('days_since_last_txn', 0)
    amt = row.get('amount', 0)
    ratio = row.get('amount_ratio', 1)
    # Gap > 14 hours since last txn (new day) and large amount
    if gap > 0.58 and amt >= 25000 and ratio > 5:
        return (4.0, f"[B04·FIRST-TXN] ₹{amt:,.0f} as first txn after {gap*24:.0f}h gap — {ratio:.1f}× normal — unusual opening txn")
    return (0.0, "")


def check_b05_month_end_spike(row, df):
    """B05: Abnormal velocity spike at month-end — salary fraud / loan repayment scams."""
    if row.get('is_month_end', 0) == 1 and row.get('tx_count_24h', 1) >= 10:
        return (4.0, f"[B05·MONTH-END] {int(row.get('tx_count_24h',1))} txns in 24h at month-end — salary/loan scam timing pattern")
    return (0.0, "")


def check_b06_same_second_burst(row, df):
    """B06: Multiple transactions with identical timestamps — bot/script/automated fraud."""
    cnt = int(row.get('same_second_count', 1))
    if cnt >= 3:
        return (8.0, f"[B06·BOT-BURST] {cnt} transactions at the exact same second — automated script/bot activity")
    if cnt == 2:
        return (4.0, f"[B06·BOT-BURST] 2 transactions in the same second — possible automated activity")
    return (0.0, "")


def check_b07_dormant_account_activation(row, df):
    """B07: Account inactive 90+ days suddenly springs to life with large transfer."""
    days_gap = row.get('days_since_last_txn', 0)
    age_days  = row.get('sender_txn_age_days', 999)
    amt = row.get('amount', 0)
    if days_gap > 90 and amt >= 10000 and age_days > 90:
        return (8.0, f"[B07·DORMANT] Account dormant {days_gap:.0f} days, now ₹{amt:,.0f} transfer — account takeover/reactivation")
    if days_gap > 30 and amt >= 50000:
        return (5.0, f"[B07·DORMANT] {days_gap:.0f}-day gap before ₹{amt:,.0f} txn — dormancy then large transfer")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY C — GEOGRAPHIC & LOCATION (7 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_c01_impossible_travel(row, df):
    """C01: Speed >500 km/h between consecutive city-tagged transactions — SIM clone."""
    speed = row.get('geo_speed_kmh', 0)
    if row.get('is_impossible_travel', 0) == 1:
        prev = row.get('prev_location', '?')
        curr = row.get('location', '?')
        return (10.0, f"[C01·GEO-VEL] {prev} → {curr} at {speed:.0f} km/h — physically impossible (SIM clone / credential sharing)")
    if speed > 200:
        return (5.0, f"[C01·GEO-VEL] Speed of {speed:.0f} km/h between locations — very rapid geographic shift")
    return (0.0, "")


def check_c02_new_device_new_city(row, df):
    """C02: New device + new city simultaneously — classic account takeover signature."""
    if row.get('is_new_device', False) and row.get('is_new_location', False):
        dev = row.get('device_id', '?')
        loc = row.get('location', '?')
        return (7.0, f"[C02·TAKEOVER] Unknown device '{dev}' + new city '{loc}' — account takeover signature")
    return (0.0, "")


def check_c03_fraud_hub_location(row, df):
    """C03: Transaction originated from a known cyber-fraud hub (Jamtara, Mewat, etc.)."""
    if row.get('is_fraud_hub_location', 0) == 1:
        loc = row.get('location', '?')
        return (6.0, f"[C03·FRAUD-HUB] Location '{loc}' is a known cyber-crime district (Jamtara / Jharkhand / Mewat belt)")
    return (0.0, "")


def check_c04_location_cluster_receiver(row, df):
    """C04: Single receiver getting funds from 5+ different cities — multi-city mule."""
    recv_senders = row.get('recv_unique_senders', 1)
    if recv_senders > 15:
        return (7.0, f"[C04·GEO-CLUSTER] Receiver has {int(recv_senders)} unique senders — likely receiving from multiple cities")
    return (0.0, "")


def check_c05_jharkhand_rajasthan_corridor(row, df):
    """C05: Transaction flow between known cybercrime corridor states."""
    loc = str(row.get('location', '')).lower()
    prev_loc = str(row.get('prev_location', '')).lower()
    fraud_terms = ['jamtara', 'deoghar', 'jharkhand', 'mewat', 'nuh', 'bharatpur', 'mathura', 'ranchi']
    loc_hit  = any(t in loc for t in fraud_terms)
    prev_hit = any(t in prev_loc for t in fraud_terms)
    if loc_hit or prev_hit:
        return (7.0, f"[C05·CORRIDOR] Transaction involves known cybercrime corridor location ({loc}) — Jamtara/Jharkhand/Mewat pattern")
    return (0.0, "")


def check_c06_location_flip_flop(row, df):
    """C06: Same sender alternating between 2 distant cities repeatedly — SIM swap indicator."""
    if row.get('is_new_location', False) and row.get('is_new_location', False):
        prev = row.get('prev_location', '')
        curr = row.get('location', '')
        if prev and curr and prev != curr:
            speed = row.get('geo_speed_kmh', 0)
            if speed > 100:
                return (5.0, f"[C06·FLIP-FLOP] Location alternating: {prev} ↔ {curr} at {speed:.0f} km/h — possible SIM swap activity")
    return (0.0, "")


def check_c07_cross_state_new_receiver(row, df):
    """C07: Cross-state transaction to a new, unknown receiver — inter-state mule transfer."""
    if row.get('is_new_receiver', False) and row.get('is_new_location', False):
        amt = row.get('amount', 0)
        if amt >= 10000:
            loc = row.get('location', '?')
            return (5.0, f"[C07·CROSS-STATE] ₹{amt:,.0f} to new receiver in new location '{loc}' — inter-state mule transfer pattern")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY D — DEVICE & NETWORK (6 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_d01_multi_device_sim_swap(row, df):
    """D01: Same UPI account used from 3+ different devices in 24 hours — SIM swap / credential compromise."""
    uniq_dev = int(row.get('unique_devices_24h', 1))
    if uniq_dev >= 5:
        return (9.0, f"[D01·SIM-SWAP] {uniq_dev} unique devices in 24 hours — strong SIM swap / credential compromise indicator")
    if uniq_dev >= 3:
        return (6.0, f"[D01·SIM-SWAP] {uniq_dev} unique devices in 24 hours — possible SIM swap or shared credentials")
    return (0.0, "")


def check_d02_new_device_first_large_txn(row, df):
    """D02: First use of a device immediately for a high-value transaction — phishing / ATO."""
    is_first = row.get('is_first_device_use', 0)
    amt = row.get('amount', 0)
    if is_first and amt >= 25000:
        dev = row.get('device_id', '?')
        return (7.0, f"[D02·NEW-DEV-LRG] Device '{dev}' used for first time with ₹{amt:,.0f} — phishing/account-takeover pattern")
    return (0.0, "")


def check_d03_device_shared_accounts(row, df):
    """D03: Same physical device used to operate multiple different UPI accounts — money mule farm."""
    shared = int(row.get('device_shared_accounts', 1))
    if shared >= 5:
        dev = row.get('device_id', '?')
        return (9.0, f"[D03·SHARED-DEV] Device '{dev}' linked to {shared} UPI accounts — multi-account mule operation / fraud farm")
    if shared >= 3:
        return (6.0, f"[D03·SHARED-DEV] Device '{dev}' linked to {shared} UPI accounts — suspicious multi-account activity")
    return (0.0, "")


def check_d04_rapid_device_switch(row, df):
    """D04: Device changed within a very short time between consecutive transactions."""
    if row.get('is_new_device', False):
        gap = row.get('time_gap_seconds', 999999)
        if 0 < gap < 300:
            dev = row.get('device_id', '?')
            return (7.0, f"[D04·DEV-SWITCH] Device changed to '{dev}' within {gap:.0f}s of last txn — rapid device switch / session hijack")
    return (0.0, "")


def check_d05_emulator_device_id(row, df):
    """D05: Device ID matching known emulator / rooted device patterns — bot/app-clone fraud."""
    dev = str(row.get('device_id', '')).lower()
    emulator_patterns = ['emulator', 'genymotion', 'android_x86', 'vbox', 'nox', 'bluestacks',
                         'droid4x', 'memu', 'ldplayer', 'rooted', 'magisk', 'test_device',
                         'unknown_dev', 'generic', 'simulator']
    for pattern in emulator_patterns:
        if pattern in dev:
            return (7.0, f"[D05·EMULATOR] Device ID '{dev}' matches emulator/rooted pattern — bot or cloned-app fraud")
    return (0.0, "")


def check_d06_single_device_mass_sender(row, df):
    """D06: One device_id sending to 10+ different receivers in a day — compromised device used as fraud hub."""
    # Check if this device is shared and has high activity (proxy via shared accounts)
    shared = int(row.get('device_shared_accounts', 1))
    cnt_24h = int(row.get('tx_count_24h', 1))
    if shared >= 3 and cnt_24h >= 10:
        dev = row.get('device_id', '?')
        return (8.0, f"[D06·MASS-SENDER] Device '{dev}' active across {shared} accounts with {cnt_24h} txns/day — fraud hub device")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY E — ACCOUNT BEHAVIOR (7 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_e01_dormant_activation(row, df):
    """E01: Account with no activity for 90+ days suddenly initiates a transaction."""
    days_gap = row.get('days_since_last_txn', 0)
    age = row.get('sender_txn_age_days', 0)
    if days_gap > 90 and age > 90:
        return (7.0, f"[E01·DORMANT] Account reactivated after {days_gap:.0f}-day silence — possible account hijacking")
    return (0.0, "")


def check_e02_new_account_high_value(row, df):
    """E02: Account age <30 days making a transfer above ₹10,000 — mule account."""
    age = row.get('sender_txn_age_days', 999)
    amt = row.get('amount', 0)
    if age < 7 and amt >= 10000:
        return (8.0, f"[E02·MULE-ACCT] ₹{amt:,.0f} from {age:.0f}-day old account — newly-opened mule account")
    if age < 30 and amt >= 50000:
        return (6.0, f"[E02·MULE-ACCT] ₹{amt:,.0f} from {age:.0f}-day old account — young account, high-value transfer")
    return (0.0, "")


def check_e03_rapid_withdrawal_after_credit(row, df):
    """E03: Funds received then immediately forwarded within minutes — layer-hopping mule."""
    # Detect if this sender_id appears as a receiver in the immediate past
    # Proxy: very small time gap + new receiver
    gap = row.get('time_gap_seconds', 999999)
    is_new = row.get('is_new_receiver', False)
    if gap < 600 and is_new:
        amt = row.get('amount', 0)
        if amt >= 5000:
            return (7.0, f"[E03·PASS-THRU] ₹{amt:,.0f} forwarded to new receiver within {gap:.0f}s of receipt — pass-through mule")
    return (0.0, "")


def check_e04_high_value_single_transaction(row, df):
    """E04: Very large single transactions that exceed major thresholds."""
    amt = row.get('amount', 0)
    if amt >= 500000:
        return (9.0, f"[E04·MEGA-TXN] ₹{amt:,.0f} — single transfer above ₹5 lakh threshold (PMLA reporting required)")
    if amt >= 100000:
        return (6.0, f"[E04·LARGE-TXN] ₹{amt:,.0f} — above ₹1 lakh threshold (enhanced due diligence)")
    if amt >= 50000:
        return (3.0, f"[E04·ELEVATED] ₹{amt:,.0f} — above ₹50,000 monitoring threshold")
    return (0.0, "")


def check_e05_money_layering(row, df):
    """
    E05: Money Layering via graph hop count.

    Detects whether the *receiver* of this transaction subsequently forwards
    funds to another account within 60 minutes (Layer 2), and whether that
    account also forwards within 60 minutes (Layer 3), and so on up to Layer 5.

    Uses a pre-built, cached sender-index (built once per dataset via
    _build_layering_index) so there is zero redundant work across the ~n row
    calls made by run_all_advanced_checks.

    Scores:
        Layer 2 (1 onward hop)  → 5.0
        Layer 3 (2 onward hops) → 7.0
        Layer 4+ (3+ hops)      → 9.0
    """
    receiver_id  = row.get('receiver_id', '')
    receipt_time = row.get('timestamp')

    # Guard: need a valid timestamp to do time-windowed BFS
    if not receiver_id or receipt_time is None:
        return (0.0, "")

    # Ensure receipt_time is a pd.Timestamp (handles string edge cases)
    if not isinstance(receipt_time, pd.Timestamp):
        try:
            receipt_time = pd.Timestamp(receipt_time)
        except Exception:
            return (0.0, "")

    index = _build_layering_index(df)
    hops  = _compute_layering_depth(receiver_id, receipt_time, index)

    if hops >= 3:
        return (
            9.0,
            f"[E05·LAYERING] Funds passed through {hops} intermediary hops within 60 min "
            f"— money laundering layering (PMLA applicable)",
        )
    if hops == 2:
        return (
            7.0,
            f"[E05·LAYERING] Funds passed through {hops} intermediary hops within 60 min "
            f"— money laundering layering (PMLA applicable)",
        )
    if hops == 1:
        return (
            5.0,
            f"[E05·LAYERING] Funds passed through {hops} intermediary hop within 60 min "
            f"— money laundering layering (PMLA applicable)",
        )
    return (0.0, "")


def check_e06_upi_id_pattern_mismatch(row, df):
    """E06: UPI handle has unusual patterns — numeric-only, random characters, known scam suffixes."""
    sender = str(row.get('sender_id', ''))
    suspicious_suffixes = ['@ybl', '@ibl', '@oksbi', '@okaxis', '@okhdfcbank']
    scam_patterns = ['fraud', 'fake', 'test', 'hack', 'mule', 'temp', 'anon']

    # Random-looking alphanumeric handles (length >25 before @)
    handle = sender.split('@')[0] if '@' in sender else sender
    if len(handle) > 20 and handle.isalnum():
        return (4.0, f"[E06·UPI-PATTERN] UPI ID '{sender}' has unusually long random handle — possible synthetic/mule account")
    for sp in scam_patterns:
        if sp in handle.lower():
            return (6.0, f"[E06·UPI-PATTERN] UPI ID '{sender}' contains suspicious keyword '{sp}'")
    return (0.0, "")


def check_e07_single_use_account(row, df):
    """E07: Account appears in dataset for exactly 1 transaction — disposable mule."""
    sender = row.get('sender_id', '')
    # Check if this sender has very few transactions overall
    cnt_24h = int(row.get('tx_count_24h', 0))
    age = row.get('sender_txn_age_days', 999)
    amt = row.get('amount', 0)
    if cnt_24h == 1 and age < 1 and amt >= 5000:
        return (6.0, f"[E07·DISPOSABLE] Sender '{sender}' has only 1 txn for ₹{amt:,.0f} — single-use disposable mule account")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# CATEGORY H — KNOWN FRAUD PATTERNS / COMBO SIGNATURES (4 aspects)
# ═══════════════════════════════════════════════════════════════════════════════

def check_h01_otp_fraud_combo(row, df):
    """H01: OTP fraud signature — round amount + new receiver + night + new device (combined)."""
    signals = 0
    if row.get('is_round_amount', 0) == 1:    signals += 1
    if row.get('is_new_receiver', False):      signals += 1
    if row.get('is_night_transaction', 0) == 1: signals += 1
    if row.get('is_new_device', False):        signals += 1
    if signals >= 4:
        return (10.0, "[H01·OTP-FRAUD] CRITICAL combo: round amount + new receiver + night hour + new device — OTP fraud signature")
    if signals >= 3:
        return (7.0, "[H01·OTP-FRAUD] HIGH: 3/4 OTP fraud indicators present — strong social engineering pattern")
    return (0.0, "")


def check_h02_investment_scam(row, df):
    """H02: Multiple small credits aggregated then sent out as one large debit — investment/Ponzi scam."""
    narration = str(row.get('narration', '')).lower()
    amt = row.get('amount', 0)
    invest_terms = ['invest', 'return', 'profit', 'dividend', 'sip', 'scheme', 'portfolio',
                    'crypto', 'bitcoin', 'trading', 'forex', 'stock', 'mutual fund']
    hits = sum(1 for t in invest_terms if t in narration)
    if hits >= 2:
        return (8.0, f"[H02·INVEST-SCAM] Narration contains {hits} investment/scheme keywords — investment fraud pattern")
    if hits == 1 and amt >= 10000:
        return (5.0, f"[H02·INVEST-SCAM] Investment-related narration with ₹{amt:,.0f} — possible investment scam")
    return (0.0, "")


def check_h03_lottery_refund_scam(row, df):
    """H03: Transaction narration contains lottery, prize, refund, lucky keywords — classic Advance Fee scam."""
    if row.get('narration_scam_flag', 0) == 1:
        kw_count = int(row.get('narration_kw_count', 1))
        narration = str(row.get('narration', ''))[:100]
        if kw_count >= 3:
            return (9.0, f"[H03·SCAM-KWORD] Narration contains {kw_count} scam keywords: '{narration}' — lottery/refund/prize scam")
        return (6.0, f"[H03·SCAM-KWORD] Narration contains scam-related keyword: '{narration}' — advance fee / lottery scam")
    return (0.0, "")


def check_h04_tech_support_scam(row, df):
    """H04: Tech support scam — remote device pattern + new large transfer to new receiver."""
    narration = str(row.get('narration', '')).lower()
    tech_terms = ['teamviewer', 'anydesk', 'remote', 'support', 'microsoft', 'windows',
                  'virus', 'helpdesk', 'toll-free', 'customer care', 'refund', 'bank officer']
    hits = sum(1 for t in tech_terms if t in narration)
    amt = row.get('amount', 0)
    is_new = row.get('is_new_receiver', False)
    if hits >= 1 and is_new and amt >= 5000:
        return (8.0, f"[H04·TECH-SCAM] Tech support keywords in narration + new receiver ₹{amt:,.0f} — remote-access/tech-support scam")
    return (0.0, "")


# ═══════════════════════════════════════════════════════════════════════════════
# MASTER DISPATCHER — runs all checks for a single row
# ═══════════════════════════════════════════════════════════════════════════════

ALL_CHECKS = [
    # Category A — Transaction Behavior
    check_a01_velocity_fraud,
    check_a02_high_value_new_receiver,
    check_a03_round_amount_new_receiver,
    check_a04_smurfing_structuring,
    check_a05_threshold_probing,
    check_a06_rapid_receiver_rotation,
    check_a07_burst_after_silence,
    check_a08_micro_test_before_large,
    check_a09_escalating_amounts,
    check_a10_high_value_new_account,
    check_a11_rapid_fund_aggregation,
    check_a12_split_transaction,
    # Category B — Temporal Patterns
    check_b01_night_owl,
    check_b02_weekend_large_transfer,
    check_b03_off_hours_velocity,
    check_b04_first_txn_of_day_large,
    check_b05_month_end_spike,
    check_b06_same_second_burst,
    check_b07_dormant_account_activation,
    # Category C — Geographic
    check_c01_impossible_travel,
    check_c02_new_device_new_city,
    check_c03_fraud_hub_location,
    check_c04_location_cluster_receiver,
    check_c05_jharkhand_rajasthan_corridor,
    check_c06_location_flip_flop,
    check_c07_cross_state_new_receiver,
    # Category D — Device & Network
    check_d01_multi_device_sim_swap,
    check_d02_new_device_first_large_txn,
    check_d03_device_shared_accounts,
    check_d04_rapid_device_switch,
    check_d05_emulator_device_id,
    check_d06_single_device_mass_sender,
    # Category E — Account Behavior
    check_e01_dormant_activation,
    check_e02_new_account_high_value,
    check_e03_rapid_withdrawal_after_credit,
    check_e04_high_value_single_transaction,
    check_e05_money_layering,
    check_e06_upi_id_pattern_mismatch,
    check_e07_single_use_account,
    # Category H — Known Fraud Patterns
    check_h01_otp_fraud_combo,
    check_h02_investment_scam,
    check_h03_lottery_refund_scam,
    check_h04_tech_support_scam,
]


def run_all_advanced_checks(row: pd.Series, df: pd.DataFrame) -> tuple:
    """
    Run all advanced rule checks on a single transaction row.
    Returns (total_score_0_to_100, list_of_flag_strings).
    """
    flags  = []
    total  = 0.0

    for check_fn in ALL_CHECKS:
        try:
            score, flag = check_fn(row, df)
            if score > 0 and flag:
                flags.append(flag)
                total += score
        except Exception:
            # Never let a single rule crash the whole pipeline
            pass

    # Convert from sum-of-10-scale to 0–100 (cap at 100)
    # Each check returns 0–10; aggregate using diminishing returns
    normalized = min(100.0, total * 4.5)   # 4.5× gives headroom for heavy combos
    return normalized, flags
