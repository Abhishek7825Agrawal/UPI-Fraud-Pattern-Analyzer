"""
Simple JSON-based Case Management for the investigation dashboard.
Stores cases in a local JSON file — no database needed.
"""
import json
import uuid
import os
from datetime import datetime

CASES_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "data", "cases.json")


def _load():
    if not os.path.exists(CASES_FILE):
        return []
    try:
        with open(CASES_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return []


def _save(cases):
    os.makedirs(os.path.dirname(os.path.abspath(CASES_FILE)), exist_ok=True)
    with open(CASES_FILE, "w") as f:
        json.dump(cases, f, indent=2, default=str)


def get_all_cases():
    return _load()


def create_case(title: str, description: str, linked_txns: list, severity: str = "HIGH"):
    cases = _load()
    case = {
        "case_id":       f"CASE-{uuid.uuid4().hex[:6].upper()}",
        "title":         title,
        "description":   description,
        "severity":      severity,
        "status":        "OPEN",
        "linked_txns":   linked_txns,
        "notes":         [],
        "created_at":    datetime.now().isoformat(),
        "updated_at":    datetime.now().isoformat(),
    }
    cases.append(case)
    _save(cases)
    return case


def update_case(case_id: str, status: str = None, note: str = None):
    cases = _load()
    for c in cases:
        if c["case_id"] == case_id:
            if status:
                c["status"] = status
            if note:
                c["notes"].append({
                    "text": note,
                    "timestamp": datetime.now().isoformat()
                })
            c["updated_at"] = datetime.now().isoformat()
            _save(cases)
            return c
    return None


def delete_case(case_id: str):
    cases = _load()
    cases = [c for c in cases if c["case_id"] != case_id]
    _save(cases)
