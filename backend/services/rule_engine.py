"""
Rule-Based Forensic Engine — 9 Rules mirroring real cyber cell SOP.
Each rule adds a risk score and an explanatory flag string.
"""


def apply_rules(df):
    results = []

    for _, row in df.iterrows():
        flags      = []
        risk_score = 0

        # ── Rule 1: Velocity Fraud ────────────────────────────────────────────
        # >4 transactions by same sender in any 2-minute window
        if row.get('tx_count_2m', 0) >= 5:
            cnt = int(row['tx_count_2m'])
            flags.append(f"[VELOCITY] {cnt} transactions in 2 minutes — rapid draining pattern")
            risk_score += 40

        # ── Rule 2: High-Value Amount Anomaly ────────────────────────────────
        # Amount is >10× the user's 30-day average AND sent to a new receiver
        ratio = row.get('amount_ratio', 1)
        if ratio > 10 and row.get('is_new_receiver', False):
            flags.append(
                f"[HIGH VALUE] ₹{row['amount']:.0f} is {ratio:.1f}× user's normal avg — "
                f"sent to NEW receiver"
            )
            risk_score += 50

        # ── Rule 3: New Device + New Location Combo ───────────────────────────
        # Classic account-takeover signature
        if row.get('is_new_device', False) and row.get('is_new_location', False):
            flags.append(
                f"[CONTEXT] Unknown device '{row.get('device_id','?')}' + "
                f"new location '{row.get('location','?')}' — possible account takeover"
            )
            risk_score += 35

        # ── Rule 4: Night-Owl Transaction ────────────────────────────────────
        # Transactions between 1 AM and 5 AM to a new receiver are highly suspicious
        hour = row.get('hour_of_day', 12)
        if row.get('is_night_transaction', 0) == 1 and row.get('is_new_receiver', False):
            flags.append(
                f"[NIGHT OWL] Transaction at {hour:02d}:00 (1–5 AM window) "
                f"to an unknown receiver — victim likely asleep"
            )
            risk_score += 35

        # ── Rule 5: Round Amount Anomaly ─────────────────────────────────────
        # Perfectly round amounts to new receivers are a common OTP fraud pattern
        if row.get('is_round_amount', 0) == 1 and row.get('is_new_receiver', False):
            flags.append(
                f"[ROUND AMOUNT] ₹{row['amount']:.0f} is an exact round figure "
                f"to an unknown receiver — OTP/social engineering pattern"
            )
            risk_score += 20

        # ── Rule 6: Smurfing / Structuring ───────────────────────────────────
        # ≥4 tx in 30 min AND very low variance in amounts (structuring to avoid limits)
        cnt_30m = row.get('tx_count_30m', 0)
        std_30m = row.get('amount_std_30m', 9999)
        if cnt_30m >= 4 and std_30m < 200:
            flags.append(
                f"[SMURFING] {int(cnt_30m)} similar-amount transactions in 30 min "
                f"(std=₹{std_30m:.0f}) — structuring to evade reporting thresholds"
            )
            risk_score += 50

        # ── Rule 7: Geo-Velocity (Impossible Travel) ─────────────────────────
        # Speed > 500 km/h between two consecutive transaction cities is impossible
        speed = row.get('geo_speed_kmh', 0)
        if row.get('is_impossible_travel', 0) == 1:
            prev_loc = row.get('prev_location', '?')
            curr_loc = row.get('location', '?')
            flags.append(
                f"[GEO-VELOCITY] {prev_loc} → {curr_loc} at {speed:.0f} km/h — "
                f"physically impossible (SIM clone / credential sharing)"
            )
            risk_score += 60

        # ── Rule 8: Multi-Device / SIM Swap Attack ────────────────────────────
        # Same UPI account used from 3+ different devices in 24 hours
        uniq_dev = row.get('unique_devices_24h', 1)
        if uniq_dev >= 3:
            flags.append(
                f"[SIM SWAP] {int(uniq_dev)} unique devices used in 24 hours — "
                f"possible SIM swap or credential compromise"
            )
            risk_score += 45

        # ── Rule 9: New Receiver baseline ────────────────────────────────────
        # Minor penalty — not fraud by itself but amplifies other signals
        if row.get('is_new_receiver', False) and risk_score == 0:
            risk_score += 5

        # ── Rule 10: High-Value Bank Statement Transaction ───────────────────
        # Large transactions (>₹1 lakh) are inherently higher risk in bank statements
        amount = row.get('amount', 0)
        if amount >= 500000:
            flags.append(
                f"[HIGH VALUE] ₹{amount:,.0f} — very large transfer "
                f"(above ₹5 lakh threshold)"
            )
            risk_score += 55
        elif amount >= 100000:
            flags.append(
                f"[HIGH VALUE] ₹{amount:,.0f} — large transfer "
                f"(above ₹1 lakh threshold)"
            )
            risk_score += 35
        elif amount >= 50000:
            flags.append(
                f"[ELEVATED VALUE] ₹{amount:,.0f} — above ₹50,000 "
                f"monitoring threshold"
            )
            risk_score += 15

        # ── Rule 11: Money Trail Layer Hopping ───────────────────────────────
        # Multi-layer money trail from police cyber cell data — each hop adds risk
        device_id = str(row.get('device_id', ''))
        if 'layer' in device_id:
            try:
                layer_num = int(device_id.replace('layer', '').replace('_stmt', ''))
                if layer_num >= 3:
                    flags.append(
                        f"[LAYERING] Money trail Layer-{layer_num} — "
                        f"deep layering indicates money laundering"
                    )
                    risk_score += 30 + (layer_num * 5)
                elif layer_num >= 2:
                    flags.append(
                        f"[LAYERING] Money trail Layer-{layer_num} — "
                        f"funds moving through intermediary accounts"
                    )
                    risk_score += 20
            except (ValueError, TypeError):
                pass

        # Cap rule score at 100
        risk_score = min(risk_score, 100)

        results.append({
            "transaction_id": row['transaction_id'],
            "rule_flags":     flags,
            "rule_risk_score": risk_score,
        })

    return results

