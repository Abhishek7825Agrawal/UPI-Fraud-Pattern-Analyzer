"""
fir_generator.py — Auto-generate FIR-ready forensic data for police use.
Compiles suspect profile, transaction timeline, legal sections, and evidence summary.
"""
import re
from datetime import datetime
from typing import Optional
import pandas as pd


# Indian IPC/IT Act sections commonly invoked in UPI fraud cases
LEGAL_SECTIONS = {
    "VELOCITY":        {"ipc": "420 IPC", "it": "Sec 66D IT Act", "desc": "Cheating by personation using computer resources"},
    "HIGH VALUE":      {"ipc": "406 IPC", "it": "Sec 66C IT Act", "desc": "Criminal breach of trust / Identity theft"},
    "NIGHT OWL":       {"ipc": "420 IPC", "it": "Sec 66D IT Act", "desc": "Cheating and dishonestly inducing delivery of property"},
    "ROUND AMOUNT":    {"ipc": "420 IPC", "it": "Sec 66C IT Act", "desc": "Structured transactions to evade detection (Smurfing)"},
    "SMURFING":        {"ipc": "3 PMLA", "it": "Sec 66C IT Act",  "desc": "Money laundering through structured transactions"},
    "GEO-VELOCITY":    {"ipc": "420 IPC", "it": "Sec 66C IT Act", "desc": "SIM cloning / credential sharing across locations"},
    "SIM SWAP":        {"ipc": "420 IPC", "it": "Sec 66C IT Act", "desc": "SIM swap attack — unauthorized account access"},
    "CONTEXT":         {"ipc": "405 IPC", "it": "Sec 66 IT Act",  "desc": "Criminal breach of trust via unauthorized device/location"},
    "Mule Pattern":    {"ipc": "3 PMLA", "it": "Sec 66C IT Act",  "desc": "Mule account — receiving illicit funds from multiple sources"},
    "AI Anomaly":      {"ipc": "420 IPC", "it": "Sec 66D IT Act", "desc": "Statistical anomaly — pattern inconsistent with legitimate use"},
}


def _extract_rule_key(flag_str: str) -> str:
    """Extract bracket key from flag string like '[VELOCITY] ...' → 'VELOCITY'"""
    m = re.match(r'\[([^\]]+)\]', flag_str)
    if m:
        return m.group(1)
    for key in LEGAL_SECTIONS:
        if key.lower() in flag_str.lower():
            return key
    return "AI Anomaly"


def build_fir_data(flagged_df: pd.DataFrame, all_df: pd.DataFrame, case_info: Optional[dict] = None) -> dict:
    """
    Build a comprehensive FIR data package from flagged transactions.

    Returns a dict with:
        - case_summary
        - suspect_list (top senders with risk profiles)
        - victim_analysis
        - transaction_timeline (chronological)
        - applicable_sections (unique IPC/IT Act sections)
        - mule_accounts
        - evidence_summary
        - generated_at
    """
    if flagged_df is None or len(flagged_df) == 0:
        return {"error": "No flagged transactions to generate FIR from."}

    now = datetime.now()

    # ── Suspect profiling ─────────────────────────────────────────────────────
    suspect_rows = []
    for sender_id, grp in flagged_df.groupby('sender_id'):
        flags_all = []
        for expl in grp['explanation']:
            if isinstance(expl, list):
                flags_all.extend(expl)

        unique_receivers = grp['receiver_id'].nunique()
        total_amount     = float(grp['amount'].sum())
        max_risk         = float(grp['final_risk_score'].max())
        txn_count        = len(grp)
        dominant_level   = grp['risk_level'].value_counts().index[0]

        # Gather applicable sections
        sections = {}
        for f in flags_all:
            key = _extract_rule_key(f)
            if key in LEGAL_SECTIONS:
                sec = LEGAL_SECTIONS[key]
                sections[sec['ipc']] = sec['desc']
                sections[sec['it']]  = sec['desc']

        suspect_rows.append({
            "suspect_id":        sender_id,
            "upi_id":            sender_id,
            "alias":             sender_id.split('@')[0],
            "risk_level":        dominant_level,
            "max_risk_score":    round(max_risk, 1),
            "total_txns":        txn_count,
            "total_amount_sent": round(total_amount, 2),
            "unique_receivers":  unique_receivers,
            "flags":             list(set(flags_all))[:8],
            "applicable_sections": sections,
        })

    suspect_rows.sort(key=lambda x: x['max_risk_score'], reverse=True)

    # ── Transaction Timeline (top 100 flagged, chronological) ─────────────────
    timeline_df = flagged_df.sort_values('timestamp').head(100)
    timeline = []
    for _, r in timeline_df.iterrows():
        timeline.append({
            "transaction_id": r['transaction_id'],
            "timestamp":      str(r['timestamp']),
            "sender_id":      r['sender_id'],
            "receiver_id":    r['receiver_id'],
            "amount":         round(float(r['amount']), 2),
            "risk_level":     r['risk_level'],
            "risk_score":     round(float(r['final_risk_score']), 1),
            "flags":          r['explanation'] if isinstance(r['explanation'], list) else [],
        })

    # ── Mule Accounts ─────────────────────────────────────────────────────────
    mule_stats = (
        all_df.groupby('receiver_id')
        .agg(
            unique_senders=('sender_id', 'nunique'),
            total_received=('amount', 'sum'),
            txn_count=('transaction_id', 'count')
        )
        .reset_index()
    )
    mules = mule_stats[mule_stats['unique_senders'] >= 8].sort_values('unique_senders', ascending=False).head(20)
    mule_list = mules.to_dict(orient='records')

    # ── All applicable legal sections (aggregate) ─────────────────────────────
    all_sections = {}
    for s in suspect_rows:
        all_sections.update(s.get('applicable_sections', {}))

    # ── Case Summary ──────────────────────────────────────────────────────────
    critical_count = int((flagged_df['risk_level'] == 'CRITICAL').sum())
    high_count     = int((flagged_df['risk_level'] == 'HIGH').sum())
    total_fraud_amt = round(float(flagged_df['amount'].sum()), 2)

    # Date range
    min_date = str(flagged_df['timestamp'].min())[:10]
    max_date = str(flagged_df['timestamp'].max())[:10]

    case_summary = {
        "fir_number":        f"FIR-{now.strftime('%Y%m%d-%H%M%S')}",
        "generated_at":      now.isoformat(),
        "reporting_officer": case_info.get('officer', 'Investigating Officer') if case_info else 'Investigating Officer',
        "station":           case_info.get('station', 'Cyber Crime Cell') if case_info else 'Cyber Crime Cell',
        "incident_period":   f"{min_date} to {max_date}",
        "total_flagged_txns":len(flagged_df),
        "critical_alerts":   critical_count,
        "high_alerts":       high_count,
        "total_fraud_amount": total_fraud_amt,
        "total_suspects":    len(suspect_rows),
        "total_mule_accounts": len(mule_list),
    }

    return {
        "case_summary":       case_summary,
        "suspect_list":       suspect_rows[:20],
        "transaction_timeline": timeline,
        "applicable_sections": all_sections,
        "mule_accounts":      mule_list,
        "evidence_summary":   {
            "total_flagged":      len(flagged_df),
            "unique_suspects":    len(suspect_rows),
            "unique_mules":       len(mule_list),
            "total_fraud_amount": total_fraud_amt,
            "date_range":         f"{min_date} to {max_date}",
        },
        "generated_at": now.isoformat(),
    }
