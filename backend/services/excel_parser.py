"""
excel_parser.py — Smart Indian Bank Statement / Money Trail XLSX Parser (v2.0)

NEW in v2.0:
  - Auto-detects the REAL header row (scans first 30 rows, skips bank name / account info junk)
  - Supports 15+ Indian bank formats: IPPB, SBI, HDFC, ICICI, Axis, Kotak, PNB, BOB,
    Canara, Union, IndusInd, Yes Bank, Federal, Paytm, PhonePe, GPay export
  - Fuzzy column matching using keyword scoring
  - Police cyber cell Money Trail format support (existing)
  - Robust fallback: even if format unknown, tries best-guess column mapping

Outputs: A.E.G.I.S standard CSV with columns:
  transaction_id, sender_id, receiver_id, timestamp, amount, type,
  narration, location, device_id, upi_app
"""

import re
import os
import logging
from datetime import datetime
from typing import Optional, Tuple, List

import pandas as pd
import numpy as np

try:
    import openpyxl
except ImportError:
    openpyxl = None

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# COLUMN KEYWORD BANKS  (all lowercase, matched with "in" operator)
# ──────────────────────────────────────────────────────────────────────────────

DATE_KEYWORDS = [
    "date", "txn date", "transaction date", "value date", "posting date",
    "tran date", "trans date", "entry date", "book date", "effective date",
    "sl.date", "trn date", "transaction\ndate", "txn\ndate", "trans\ndate",
    "sl no", "sl.", "value\ndate", "posting\ndate",
]

DESC_KEYWORDS = [
    "description", "narration", "particulars", "transaction details",
    "remarks", "transaction description", "details", "transaction remarks",
    "particular", "narrations", "trn description", "transaction\ndescription",
    "chq/ref no", "ref detail", "payment details", "payment narration",
    "beneficiary name", "sender name", "txn description", "info",
]

DEBIT_KEYWORDS = [
    "debit", "debit(dr)", "debit amount", "withdrawal", "withdrawal amount",
    "dr", "dr amount", "withdrawl", "paid out", "debit(inr)", "withdraw",
    "debits", "dr.", "debit amt", "debit\namount", "withdrawal\namount",
    "money out", "outflow", "sent", "paid", "withdraw amount",
]

CREDIT_KEYWORDS = [
    "credit", "credit(cr)", "credit amount", "deposit", "deposit amount",
    "cr", "cr amount", "paid in", "credit(inr)", "deposits",
    "cr.", "credit amt", "credit\namount", "deposit\namount",
    "money in", "inflow", "received", "receive amount",
]

AMOUNT_KEYWORDS = [
    "amount", "transaction amount", "txn amount", "inr", "rs", "amt",
    "transaction\namount", "txn amt", "rs.", "₹", "total amount",
]

REF_KEYWORDS = [
    "reference", "ref no", "ref number", "chq no", "chq/ref no",
    "transaction id", "txn id", "utr no", "utr number", "upi ref",
    "ref", "utr", "transaction ref", "cheque no", "cheque number",
    "rrn", "rrn number", "arn", "approval no", "upi transaction id",
]

BALANCE_KEYWORDS = [
    "balance", "closing balance", "available balance", "running balance",
    "bal", "balance(inr)", "balance amount", "running bal",
]

# ──────────────────────────────────────────────────────────────────────────────
# BANK FORMAT SIGNATURES (for detecting specific banks from header rows)
# ──────────────────────────────────────────────────────────────────────────────

BANK_SIGNATURES = {
    "IPPB":     ["india post", "ippb", "india post payment"],
    "SBI":      ["state bank", "sbi", "sb account"],
    "HDFC":     ["hdfc", "hdfc bank"],
    "ICICI":    ["icici"],
    "AXIS":     ["axis bank", "axis"],
    "KOTAK":    ["kotak"],
    "PNB":      ["punjab national", "pnb"],
    "BOB":      ["bank of baroda", "bob"],
    "CANARA":   ["canara bank"],
    "UNION":    ["union bank"],
    "INDUSIND": ["indusind"],
    "YESBANK":  ["yes bank"],
    "FEDERAL":  ["federal bank"],
    "PAYTM":    ["paytm payments bank", "paytm"],
    "PHONEPE":  ["phonepe"],
}


# ──────────────────────────────────────────────────────────────────────────────
# UTILITY HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def _norm(col) -> str:
    """Lowercase, strip, collapse whitespace."""
    if col is None:
        return ""
    return re.sub(r'\s+', ' ', str(col).strip().lower())


def _score_row_as_header(row_values: list) -> int:
    """
    Score how likely a row is to be a REAL header row.
    Higher score = more likely to be the actual column header row.
    """
    # Skip completely empty rows — they cannot be headers
    non_empty = [v for v in row_values if v is not None and str(v).strip() not in ('', 'nan', 'None')]
    if not non_empty:
        return -99

    score = 0
    row_text = " ".join(_norm(v) for v in non_empty)

    for kw in DATE_KEYWORDS:
        if kw in row_text:
            score += 4
            break

    for kw in DEBIT_KEYWORDS:
        if kw in row_text:
            score += 3
            break

    for kw in CREDIT_KEYWORDS:
        if kw in row_text:
            score += 3
            break

    for kw in AMOUNT_KEYWORDS:
        if kw in row_text:
            score += 2
            break

    for kw in DESC_KEYWORDS:
        if kw in row_text:
            score += 2
            break

    for kw in REF_KEYWORDS:
        if kw in row_text:
            score += 1
            break

    for kw in BALANCE_KEYWORDS:
        if kw in row_text:
            score += 1
            break

    # Bonus: multiple short text cells = likely header row
    short_text_cells = sum(1 for v in non_empty if len(str(v).strip()) < 25)
    if short_text_cells >= 3 and score >= 2:
        score += 1

    # Penalise rows that look like bank name / account info (not headers)
    non_header_indicators = [
        "account no", "account number", "customer id", "branch",
        "statement period", "opening balance", "generated on",
        "ifsc", "micr", "mobile number", "email",
    ]
    for ind in non_header_indicators:
        if ind in row_text and score < 5:
            score -= 2

    return score


def _find_header_row(xlsx_path: str, sheet_name=0, max_scan_rows: int = 40) -> int:
    """
    Scan the first `max_scan_rows` rows of an Excel sheet and return the
    0-based row index that is most likely the actual column header row.
    Returns 0 if no good candidate is found (pandas default).
    """
    try:
        # Read without any header so every row is data
        raw = pd.read_excel(xlsx_path, header=None, engine="openpyxl",
                            sheet_name=sheet_name, nrows=max_scan_rows)
    except Exception as e:
        logger.warning(f"Header scan failed: {e}")
        return 0

    best_row = 0
    best_score = -1  # Minimum threshold — row 0 wins only if it actually looks like a header
    scored_rows = []  # (score, idx) for debug

    for idx, row in raw.iterrows():
        row_vals = list(row.values)
        score = _score_row_as_header(row_vals)
        scored_rows.append((score, idx, row_vals[:6]))
        if score > best_score:
            best_score = score
            best_row = idx

    # Log top-3 candidates for debugging
    scored_rows.sort(reverse=True)
    for s, i, vals in scored_rows[:3]:
        logger.info(f"  Header candidate row {i}: score={s}  vals={vals}")

    # If no row had a meaningful header score, try rows 0-10 as header and
    # pick the one that gives the most non-NaN columns after parsing
    MIN_GOOD_SCORE = 3
    if best_score < MIN_GOOD_SCORE:
        logger.warning(
            f"Low header confidence (best score={best_score}). "
            f"Trying brute-force scan of rows 0-10 to find best header."
        )
        best_cols = 0
        for try_row in range(min(10, len(raw))):
            try:
                trial = pd.read_excel(
                    xlsx_path, header=try_row, engine="openpyxl",
                    sheet_name=sheet_name, nrows=5
                )
                trial.dropna(how="all", axis=1, inplace=True)
                valid_cols = len([c for c in trial.columns
                                  if not str(c).startswith("Unnamed")])
                if valid_cols > best_cols:
                    best_cols = valid_cols
                    best_row  = try_row
            except Exception:
                continue
        logger.info(f"Brute-force selected header row: {best_row} ({best_cols} named cols)")
    else:
        logger.info(f"Auto-detected header row: {best_row} (score={best_score})")

    return int(best_row)


def _detect_bank_from_raw(xlsx_path: str, sheet_name=0) -> str:
    """
    Peek at first 10 rows (before the real header) to detect bank name.
    """
    try:
        raw = pd.read_excel(xlsx_path, header=None, engine="openpyxl",
                            sheet_name=sheet_name, nrows=10)
        text = " ".join(
            str(v).lower()
            for row in raw.values
            for v in row
            if v is not None and str(v).strip()
        )
        for bank_name, signatures in BANK_SIGNATURES.items():
            for sig in signatures:
                if sig in text:
                    return bank_name
    except Exception:
        pass
    return "GENERIC"


def _match_col(cols: list, keywords: list) -> Optional[str]:
    """
    Find the best-matching column from a list using keyword scoring.
    Returns the original column name (not normalized).
    """
    norm_map = {_norm(c): c for c in cols}

    # Exact match first
    for kw in keywords:
        if kw in norm_map:
            return norm_map[kw]

    # Partial match (keyword inside column name)
    for kw in keywords:
        for nc, orig in norm_map.items():
            if kw in nc:
                return orig

    # Partial match (column name inside keyword)
    for kw in keywords:
        for nc, orig in norm_map.items():
            if nc and nc in kw:
                return orig

    return None


def _parse_amount(val) -> float:
    """Parse Indian-format currency strings like '16,50,000.00' → 1650000.0"""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return 0.0
    s = str(val).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
    s = re.sub(r'(?i)(dr|cr)\s*$', '', s).strip()
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def _parse_date(val) -> Optional[pd.Timestamp]:
    """Parse dates like '24/03/2026 11:27:00 AM', '27/03/2026', '27-Mar-2026', etc."""
    if val is None:
        return None
    if isinstance(val, (pd.Timestamp, datetime)):
        return pd.Timestamp(val)
    if isinstance(val, float) and np.isnan(val):
        return None
    s = str(val).strip()
    if not s or s.lower() in ('nan', 'na', 'none', ''):
        return None

    # Normalize non-standard hyphens like En-dash (–) and Em-dash (—)
    s = s.replace("–", "-").replace("—", "-")

    # Fix malformed times like "16:17:PM" → "16:17:00"
    s = re.sub(r'(\d{2}:\d{2}):([AP]M)', r'\1:00 \2', s)
    s = re.sub(r'(\d{2}:\d{2}):PM$', r'\1:00', s)
    s = re.sub(r'(\d{2}:\d{2}):AM$', r'\1:00', s)

    formats = [
        "%d/%m/%Y %I:%M:%S %p",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%d-%m-%Y %I:%M:%S %p",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d/%b/%Y",
        "%d %B %Y",
        "%d-%b-%y",
        "%d/%b/%y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d.%m.%Y",
        "%d.%m.%y",
        "%d%b%Y",
    ]
    for fmt in formats:
        try:
            return pd.Timestamp(datetime.strptime(s, fmt))
        except ValueError:
            continue
    try:
        return pd.Timestamp(s)
    except Exception:
        return None


def _extract_upi_from_narration(text: str) -> Optional[str]:
    """Extract UPI VPA from narration."""
    if not text or _norm(text) in ('na', 'nan', 'none', ''):
        return None
    upi_pattern = r'[a-zA-Z0-9.\-_+]+@[a-zA-Z0-9]+(?:\.[a-zA-Z]+)?'
    matches = re.findall(upi_pattern, str(text))
    vpas = [m for m in matches if not re.search(r'@gmail|@yahoo|@hotmail|@outlook', m, re.I)]
    return vpas[0] if vpas else None


def _make_account_id(account_no, bank_name="", ifsc=None) -> str:
    acc = str(account_no).strip() if account_no else ""
    bank = str(bank_name).strip() if bank_name else ""
    if acc and '@' in acc:
        return acc
    if not acc or _norm(acc) in ('na', 'nan', 'none', ''):
        return f"unknown@{bank.lower().replace(' ', '')[:10]}" if bank else "unknown@bank"
    short_acc = acc[-6:] if len(acc) > 6 else acc
    bank_short = re.sub(r'[^a-zA-Z]', '', bank)[:8].lower() if bank else "bank"
    return f"acc{short_acc}@{bank_short}"


def _guess_location_from_text(text: str) -> str:
    """Guess Indian city from bank/narration text."""
    combined = str(text).lower()
    city_map = {
        "delhi": "Delhi", "new delhi": "Delhi",
        "mumbai": "Mumbai", "bombay": "Mumbai",
        "bangalore": "Bangalore", "bengaluru": "Bangalore",
        "hyderabad": "Hyderabad",
        "chennai": "Chennai", "madras": "Chennai",
        "kolkata": "Kolkata", "calcutta": "Kolkata",
        "pune": "Pune",
        "jaipur": "Jaipur",
        "lucknow": "Lucknow",
        "ahmedabad": "Ahmedabad",
        "surat": "Surat",
        "kanpur": "Kanpur",
        "nagpur": "Nagpur",
        "bhopal": "Bhopal",
        "patna": "Patna",
        "indore": "Indore",
        "doraha": "Lucknow",
        "uttar pradesh": "Lucknow",
        "rajasthan": "Jaipur",
    }
    for kw, city in city_map.items():
        if kw in combined:
            return city
    return "India"


# ──────────────────────────────────────────────────────────────────────────────
# MONEY TRAIL FORMAT (Police Cyber Cell)
# ──────────────────────────────────────────────────────────────────────────────

def _is_money_trail_format(headers: list) -> bool:
    normalized = [_norm(h) for h in headers if h]
    indicators = ['layer', 'acknowledgement', 'disputed amount', 'action taken',
                  'pisnodal', 'ifsc code', 'bank/fis']
    return sum(1 for ind in indicators if any(ind in h for h in normalized)) >= 2


def _map_money_trail_headers(columns: list) -> dict:
    mapping = {}
    norm_cols = {_norm(c): c for c in columns}

    def _find(aliases):
        for alias in aliases:
            for nc, orig in norm_cols.items():
                if alias in nc:
                    return orig
        return None

    mapping['source_account'] = _find(['account no./ (wallet /pg/pa) id', 'source account', 'account no./'])
    mapping['dest_account'] = _find(['destination account', 'beneficiary account'])
    if not mapping['dest_account'] and len(columns) >= 7:
        mapping['dest_account'] = columns[6]
    mapping['bank'] = _find(['bank/fis', 'financial institution'])
    mapping['layer'] = _find(['layer'])
    mapping['ifsc'] = _find(['ifsc'])
    mapping['txn_date'] = _find(['transaction date', 'txn date', 'date'])
    mapping['txn_amount'] = _find(['transaction amount', 'txn amount'])
    mapping['disputed_amount'] = _find(['disputed'])
    mapping['remarks'] = _find(['remark', 'description', 'particular'])
    mapping['action'] = _find(['action'])
    mapping['ack_no'] = _find(['acknowledgement', 'ack'])
    mapping['pisnodal'] = _find(['pisnodal'])

    utr_cols = [orig for nc, orig in norm_cols.items()
                if 'transaction id' in nc or 'utr' in nc]
    if len(utr_cols) >= 2:
        mapping['utr1'], mapping['utr2'] = utr_cols[0], utr_cols[1]
    elif utr_cols:
        mapping['utr1'] = mapping['utr2'] = utr_cols[0]

    return {k: v for k, v in mapping.items() if v}


def _parse_money_trail(df: pd.DataFrame, headers_map: dict) -> pd.DataFrame:
    records = []
    for idx, row in df.iterrows():
        source_acc = row.get(headers_map.get('source_account', ''), '')
        dest_acc   = row.get(headers_map.get('dest_account', ''), '')
        bank       = row.get(headers_map.get('bank', ''), '')
        ifsc       = row.get(headers_map.get('ifsc', ''), '')
        layer      = row.get(headers_map.get('layer', ''), 1)
        try:
            layer = int(layer) if layer else 1
        except (ValueError, TypeError):
            layer = 1

        date_val = _parse_date(row.get(headers_map.get('txn_date', ''), ''))
        if date_val is None:
            continue

        amount = _parse_amount(row.get(headers_map.get('txn_amount', ''), ''))
        if amount <= 0:
            continue

        disputed = _parse_amount(row.get(headers_map.get('disputed_amount', ''), ''))
        utr1 = str(row.get(headers_map.get('utr1', ''), '')).strip()
        utr2 = str(row.get(headers_map.get('utr2', ''), '')).strip()
        txn_id = utr2 if utr2 and utr2.lower() not in ('nan', 'na', 'none', '') else utr1
        if not txn_id or txn_id.lower() in ('nan', 'na', 'none', ''):
            txn_id = f"TRAIL-{idx:04d}-{int(amount)}"

        remarks = str(row.get(headers_map.get('remarks', ''), '') or '')
        action  = str(row.get(headers_map.get('action', ''), '') or '')
        ack_no  = str(row.get(headers_map.get('ack_no', ''), '') or '')

        upi_from_dest    = _extract_upi_from_narration(str(dest_acc))
        receiver_id = upi_from_dest or _make_account_id(dest_acc, bank, ifsc)
        sender_id   = _make_account_id(source_acc, action if action.lower() not in ('na', 'nan', 'none', '') else bank)

        narration_parts = []
        if bank:   narration_parts.append(f"Bank: {bank}")
        if layer:  narration_parts.append(f"Layer-{layer}")
        if utr1 and utr1.lower() not in ('nan', 'na', 'none', ''):
            narration_parts.append(f"UTR: {utr1}")
        if remarks and remarks.lower() not in ('nan', 'na', 'none', ''):
            narration_parts.append(remarks[:150])
        narration = " | ".join(narration_parts)

        records.append({
            "transaction_id":  txn_id,
            "sender_id":       sender_id,
            "receiver_id":     receiver_id,
            "timestamp":       date_val,
            "amount":          amount,
            "type":            "DEBIT",
            "narration":       narration[:200],
            "location":        _guess_location_from_text(f"{bank} {remarks}"),
            "device_id":       f"layer{layer}_stmt",
            "upi_app":         bank.lower().replace(' ', '_')[:20] if bank else "bank_trail",
            "layer":           layer,
            "disputed_amount": disputed,
            "ack_no":          ack_no,
            "ifsc_code":       str(ifsc) if ifsc else "",
            "is_fraud_label":  1 if disputed > 0 else 0,
        })

    return pd.DataFrame(records) if records else pd.DataFrame()


# ──────────────────────────────────────────────────────────────────────────────
# GENERIC BANK STATEMENT PARSER (works for ALL banks)
# ──────────────────────────────────────────────────────────────────────────────

def _parse_generic_statement(df: pd.DataFrame, bank_name: str = "GENERIC") -> pd.DataFrame:
    """
    Parse ANY bank statement DataFrame (already trimmed to start at header row).
    Uses fuzzy column matching to find date, debit, credit, narration, ref columns.
    """
    cols = list(df.columns)
    logger.info(f"Generic parser — columns found: {cols}")

    date_col   = _match_col(cols, DATE_KEYWORDS)
    desc_col   = _match_col(cols, DESC_KEYWORDS)
    debit_col  = _match_col(cols, DEBIT_KEYWORDS)
    credit_col = _match_col(cols, CREDIT_KEYWORDS)
    ref_col    = _match_col(cols, REF_KEYWORDS)

    # If separate debit/credit not found, try a single "amount" column
    amount_col = None
    if not debit_col and not credit_col:
        amount_col = _match_col(cols, AMOUNT_KEYWORDS)

    logger.info(
        f"Column mapping — date={date_col}, desc={desc_col}, "
        f"debit={debit_col}, credit={credit_col}, amount={amount_col}, ref={ref_col}"
    )

    if not date_col:
        logger.warning("No date column found — cannot parse this sheet.")
        return pd.DataFrame()

    records = []
    for idx, row in df.iterrows():
        date_val = _parse_date(row.get(date_col))
        if date_val is None:
            continue  # skip non-data rows (footers, summaries, blank lines)

        narration = str(row.get(desc_col, "")) if desc_col else ""
        if narration.lower() in ("nan", "none"):
            narration = ""

        debit  = _parse_amount(row.get(debit_col))  if debit_col  else 0.0
        credit = _parse_amount(row.get(credit_col)) if credit_col else 0.0

        if amount_col:
            raw_amt = str(row.get(amount_col, "0"))
            if re.search(r'(?i)dr', raw_amt):
                debit = _parse_amount(raw_amt)
            elif re.search(r'(?i)cr', raw_amt):
                credit = _parse_amount(raw_amt)
            else:
                amt = _parse_amount(raw_amt)
                if amt > 0:
                    # No sign info: try to guess from narration keywords
                    narr_l = narration.lower()
                    if any(k in narr_l for k in ["debit", "withdrawal", "paid to", "dr "]):
                        debit = amt
                    else:
                        credit = amt

        if debit > 0:
            txn_type, amount = "DEBIT", debit
        elif credit > 0:
            txn_type, amount = "CREDIT", credit
        else:
            continue  # zero-amount row

        # UPI IDs from narration
        upi_id = _extract_upi_from_narration(narration)

        if txn_type == "DEBIT":
            sender_id   = "account_holder@self"
            receiver_id = upi_id or "payee@upi"
        else:
            sender_id   = upi_id or "payer@upi"
            receiver_id = "account_holder@self"

        ref_no = str(row.get(ref_col, "")).strip() if ref_col else ""
        if ref_no.lower() in ("nan", "none", ""):
            ref_no = ""
        txn_id = ref_no or f"XLSX-{idx:04d}-{int(amount)}"

        records.append({
            "transaction_id": txn_id,
            "sender_id":      sender_id,
            "receiver_id":    receiver_id,
            "timestamp":      date_val,
            "amount":         amount,
            "type":           txn_type,
            "narration":      narration[:200],
            "location":       _guess_location_from_text(narration),
            "device_id":      f"{bank_name.lower()}_import",
            "upi_app":        "bank_statement",
        })

    return pd.DataFrame(records) if records else pd.DataFrame()


# ──────────────────────────────────────────────────────────────────────────────
# PUBLIC API
# ──────────────────────────────────────────────────────────────────────────────

def parse_bank_statement_excel(xlsx_path: str, output_csv_path: str) -> dict:
    """
    Main entry point. Parses ANY bank statement / money trail XLSX.
    Auto-detects header row, bank format, and column mapping.

    Returns a summary dict with:
      bank_detected, format_type, total_rows, debit_count, credit_count,
      total_debit, total_credit, layers_found, warnings
    """
    warnings_list: List[str] = []

    if openpyxl is None:
        raise ValueError("openpyxl is required. Run: pip install openpyxl")

    # ── Step 1: Detect bank from raw first rows ────────────────────────────────
    bank_detected = _detect_bank_from_raw(xlsx_path)
    logger.info(f"Bank detected: {bank_detected}")

    # ── Step 2: Find the real header row ──────────────────────────────────────
    header_row_idx = _find_header_row(xlsx_path)
    logger.info(f"Using header row index: {header_row_idx}")

    # ── Step 3: Read Excel with correct header ─────────────────────────────────
    try:
        df = pd.read_excel(
            xlsx_path,
            header=header_row_idx,
            engine="openpyxl",
            dtype=str,          # read everything as string first — safer for mixed types
        )
    except Exception as e:
        raise ValueError(f"Cannot read Excel file: {e}")

    # Drop columns and rows that are entirely NaN
    df.dropna(how="all", axis=1, inplace=True)
    df.dropna(how="all", axis=0, inplace=True)
    df.reset_index(drop=True, inplace=True)

    if df.empty:
        raise ValueError("Excel file is empty or has no data after header row.")

    logger.info(f"Excel loaded: {len(df)} rows × {len(df.columns)} cols")
    logger.info(f"Columns: {list(df.columns)}")

    # ── Step 4: Detect format and parse ───────────────────────────────────────
    headers = list(df.columns)

    if _is_money_trail_format(headers):
        format_type = "money_trail"
        logger.info("Format: Police cyber cell money trail")
        headers_map = _map_money_trail_headers(headers)
        final_df = _parse_money_trail(df, headers_map)

        if final_df.empty:
            warnings_list.append("Money trail parsing yielded 0 rows — retrying as generic statement.")
            final_df = _parse_generic_statement(df, bank_detected)
    else:
        format_type = "standard_statement"
        logger.info("Format: Standard/Generic bank statement")
        final_df = _parse_generic_statement(df, bank_detected)

    # ── Step 5: If still empty, try every sheet ────────────────────────────────
    if final_df.empty:
        try:
            xl = pd.ExcelFile(xlsx_path, engine="openpyxl")
            for sheet in xl.sheet_names:
                if sheet == 0 or sheet == xl.sheet_names[0]:
                    continue
                logger.info(f"Trying sheet: {sheet}")
                hdr = _find_header_row(xlsx_path, sheet_name=sheet)
                df2 = pd.read_excel(xlsx_path, header=hdr, sheet_name=sheet,
                                    engine="openpyxl", dtype=str)
                df2.dropna(how="all", axis=1, inplace=True)
                df2.dropna(how="all", axis=0, inplace=True)
                if not df2.empty:
                    final_df = _parse_generic_statement(df2, bank_detected)
                if not final_df.empty:
                    warnings_list.append(f"Data found in sheet '{sheet}'.")
                    break
        except Exception as e:
            warnings_list.append(f"Multi-sheet scan failed: {e}")

    if final_df.empty:
        detected_cols = list(df.columns)
        # Give a detailed error message to help the user understand the problem
        raise ValueError(
            f"Could not extract any transactions from this Excel file. "
            f"Columns found in your file: {detected_cols}. "
            f"The parser needs at least: a DATE column (e.g. 'Date', 'Transaction Date') "
            f"AND an AMOUNT column (e.g. 'Debit', 'Credit', 'Amount', 'Withdrawal', 'Deposit'). "
            f"Please check if your file has a different sheet or uses a different column layout."
        )

    # ── Step 6: Post-processing ────────────────────────────────────────────────
    final_df.drop_duplicates(subset=["transaction_id"], keep="first", inplace=True)
    final_df.sort_values("timestamp", inplace=True)
    final_df.reset_index(drop=True, inplace=True)

    # Ensure all required columns exist
    for col in ["location", "device_id", "upi_app", "narration", "type"]:
        if col not in final_df.columns:
            final_df[col] = "unknown"

    # ── Step 7: Save CSV ───────────────────────────────────────────────────────
    standard_cols = [
        "transaction_id", "sender_id", "receiver_id", "timestamp",
        "amount", "type", "narration", "location", "device_id", "upi_app"
    ]
    if "is_fraud_label" in final_df.columns:
        standard_cols.append("is_fraud_label")

    save_df = final_df[[c for c in standard_cols if c in final_df.columns]]
    os.makedirs(os.path.dirname(output_csv_path), exist_ok=True)
    save_df.to_csv(output_csv_path, index=False, encoding="utf-8")
    logger.info(f"Saved {len(save_df)} rows → {output_csv_path}")

    # ── Step 8: Build summary ──────────────────────────────────────────────────
    debit_mask  = final_df["type"] == "DEBIT"
    credit_mask = final_df["type"] == "CREDIT"

    layers_found = []
    if "layer" in final_df.columns:
        layers_found = sorted(final_df["layer"].dropna().unique().tolist())

    summary = {
        "bank_detected":  bank_detected,
        "format_type":    format_type,
        "total_rows":     len(final_df),
        "debit_count":    int(debit_mask.sum()),
        "credit_count":   int(credit_mask.sum()),
        "total_debit":    round(float(final_df.loc[debit_mask,  "amount"].astype(float).sum()), 2),
        "total_credit":   round(float(final_df.loc[credit_mask, "amount"].astype(float).sum()), 2),
        "layers_found":   layers_found,
        "warnings":       warnings_list,
    }

    logger.info(f"Excel parse complete: {summary}")
    return summary
