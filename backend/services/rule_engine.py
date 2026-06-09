"""
rule_engine.py — A.E.G.I.S Master Rule Orchestrator
Runs all 44 rule-based checks (original + advanced) for each transaction.

Architecture:
  - Original 3 rules preserved: velocity, high-value+new-receiver, night-owl
  - advanced_rules.py provides 41 additional modular checks
  - All checks are invoked via run_all_advanced_checks() dispatcher
  - Output: {transaction_id, rule_flags, rule_risk_score}
"""

import logging
from .advanced_rules import run_all_advanced_checks

logger = logging.getLogger(__name__)


def apply_rules(df):
    """
    Apply all 44+ rule-based fraud detection checks to every transaction row.
    Uses the unified dispatcher in advanced_rules.py (which includes all
    Category A–H checks covering all original rules).

    Returns list of dicts: {transaction_id, rule_flags, rule_risk_score}
    """
    results = []

    for _, row in df.iterrows():
        try:
            score, flags = run_all_advanced_checks(row, df)
        except Exception as e:
            logger.warning(f"Rule check failed for txn {row.get('transaction_id', '?')}: {e}")
            score = 0.0
            flags = []

        results.append({
            "transaction_id":  row['transaction_id'],
            "rule_flags":      flags,
            "rule_risk_score": round(min(score, 100.0), 2),
        })

    logger.info(f"Rule engine processed {len(results)} transactions — "
                f"{sum(1 for r in results if r['rule_risk_score'] > 0)} had rule hits.")
    return results
