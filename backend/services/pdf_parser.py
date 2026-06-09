"""
pdf_parser.py — Smart Indian Bank Statement PDF Parser
Supports: SBI, HDFC, ICICI, Axis, Kotak, PNB, BOB, and any generic tabular statement
Converts parsed data → A.E.G.I.S standard CSV format

v2.2 fixes:
  - ICICI En-dash (–) dates now parsed correctly
  - Extra columns (Autosweep, Reverse Sweep, Chq.No.) no longer break column mapping
  - Zero-amount "0.00" rows in Withdrawals/Deposits handled properly
  - Amount parser handles Indian comma-format (1,42,996.00) correctly
  - Encrypted / password-protected PDF support
"""

import re
import logging
from datetime import datetime
from typing import Optional

import pdfplumber
import pandas as pd

logger = logging.getLogger(__name__)


# ─── Custom Exceptions ────────────────────────────────────────────────────────

class EncryptedPDFError(ValueError):
    """Raised when a PDF is password-protected and no (or wrong) password was supplied."""
    pass


# ─── Column mapping aliases ───────────────────────────────────────────────────
DATE_ALIASES    = ["date", "txn date", "transaction date", "value date", "posting date",
                   "tran date", "trans date"]
DESC_ALIASES    = ["description", "narration", "particulars", "transaction details",
                   "remarks", "transaction description", "details", "transaction remarks"]
DEBIT_ALIASES   = ["debit", "debit(dr)", "debit amount", "withdrawal", "withdrawal amount",
                   "withdrawals", "dr", "dr amount", "withdrawl", "paid out", "debit(inr)"]
CREDIT_ALIASES  = ["credit", "credit(cr)", "credit amount", "deposit", "deposit amount",
                   "deposits", "cr", "cr amount", "paid in", "credit(inr)"]
AMOUNT_ALIASES  = ["amount", "transaction amount", "txn amount", "inr", "rs"]
BALANCE_ALIASES = ["balance", "closing balance", "available balance", "running balance",
                   "balance(inr)"]
REF_ALIASES     = ["reference", "ref no", "ref number", "chq no", "chq/ref no",
                   "transaction id", "txn id", "utr no", "utr number", "upi ref", "ref",
                   "chq.no."]

# Columns to IGNORE so they don't interfere with debit/credit detection
IGNORE_ALIASES  = ["autosweep", "reverse sweep", "auto sweep"]


# ─── Utility helpers ──────────────────────────────────────────────────────────

def _normalize_col(col: str) -> str:
    """Lowercase, strip whitespace/newlines from a column name."""
    return col.strip().lower().replace("\n", " ").replace("  ", " ")


def _is_ignore_col(col: str) -> bool:
    """Return True if this column should be skipped (Autosweep, Reverse Sweep, etc.)"""
    nc = _normalize_col(col)
    return any(alias in nc for alias in IGNORE_ALIASES)


def _match_col(cols: list, aliases: list) -> Optional[str]:
    """
    Find the first column whose normalized name matches any alias.
    Skips columns that are in the IGNORE list.
    """
    filtered = [c for c in cols if not _is_ignore_col(c)]
    norm = {_normalize_col(c): c for c in filtered}
    # Exact match first
    for alias in aliases:
        if alias in norm:
            return norm[alias]
    # Partial match fallback
    for alias in aliases:
        for nc, orig in norm.items():
            if alias in nc or nc in alias:
                return orig
    return None


def _parse_amount(val) -> float:
    """
    Clean Indian currency strings → float.
    Handles: "1,42,996.00", "₹2,600", "2600", "0.00", "2,000 Dr"
    Returns 0.0 on failure.
    """
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val) if not pd.isna(val) else 0.0
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "-", ""):
        return 0.0
    # Remove currency symbols and labels
    s = s.replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
    # Remove trailing Dr/Cr markers
    s = re.sub(r'(?i)\s*(dr|cr)\s*$', '', s).strip()
    # Remove any remaining non-numeric chars except dot
    s = re.sub(r'[^\d.]', '', s)
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def _parse_date(val) -> Optional[pd.Timestamp]:
    """
    Try multiple date formats common in Indian bank statements.
    KEY FIX: Normalises En-dash (–) and Em-dash (—) to hyphen BEFORE parsing.
    """
    if val is None:
        return None
    if isinstance(val, pd.Timestamp):
        return val
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", ""):
        return None
    # ✅ FIX: Normalize En-dash (–) and Em-dash (—) → regular hyphen (-)
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("–", "-").replace("—", "-")
    # Also normalize slash-variants
    s = s.replace("\\", "/")

    formats = [
        "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d-%b-%Y", "%d/%b/%Y",
        "%Y-%m-%d", "%d/%m/%y", "%d-%m-%y", "%d%b%Y", "%d %B %Y",
        "%d-%b-%y", "%d/%b/%y", "%d.%m.%Y", "%d.%m.%y",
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


def _detect_bank(text: str) -> str:
    """Detect which bank the statement belongs to."""
    text_l = text[:3000].lower()
    if "state bank of india" in text_l or "sbi" in text_l:
        return "SBI"
    if "hdfc bank" in text_l:
        return "HDFC"
    if "icici bank" in text_l:
        return "ICICI"
    if "axis bank" in text_l:
        return "AXIS"
    if "kotak mahindra" in text_l or "kotak bank" in text_l:
        return "KOTAK"
    if "punjab national bank" in text_l or "pnb" in text_l:
        return "PNB"
    if "bank of baroda" in text_l or "bob" in text_l:
        return "BOB"
    if "canara bank" in text_l:
        return "CANARA"
    if "union bank" in text_l:
        return "UNION"
    if "yes bank" in text_l:
        return "YESBANK"
    if "idbi bank" in text_l:
        return "IDBI"
    if "federal bank" in text_l:
        return "FEDERAL"
    if "indusind" in text_l:
        return "INDUSIND"
    if "paytm payments bank" in text_l or "paytm" in text_l:
        return "PAYTM"
    return "GENERIC"


def _extract_upi_ids(text: str) -> tuple:
    """Extract UPI IDs from a narration / description string."""
    upi_pattern = r'[a-zA-Z0-9.\-_+]+@[a-zA-Z0-9]+(?:\.[a-zA-Z]+)?'
    matches = re.findall(upi_pattern, text)
    vpas = [m for m in matches if not re.search(r'@gmail|@yahoo|@hotmail|@outlook', m, re.I)]
    if len(vpas) >= 2:
        return vpas[0], vpas[1]
    elif len(vpas) == 1:
        return vpas[0], None
    return None, None


def _build_transaction_id(row_idx: int, date_val, amount: float, prefix: str = "STMT") -> str:
    clean_date = re.sub(r'[^0-9]', '', str(date_val))[:8]
    amt_str    = str(int(abs(amount))).zfill(6)
    return f"{prefix}-{clean_date}-{amt_str}-{row_idx:04d}"


# ─── Encryption Check ─────────────────────────────────────────────────────────

def _check_pdf_encryption(pdf_path: str, password: Optional[str]) -> None:
    try:
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        if reader.is_encrypted:
            if not password:
                raise EncryptedPDFError("NEEDS_PASSWORD")
            result = reader.decrypt(password)
            if result == 0:
                raise EncryptedPDFError("WRONG_PASSWORD")
            logger.info("PDF decrypted successfully with supplied password.")
    except EncryptedPDFError:
        raise
    except ImportError:
        logger.warning("pypdf not installed; skipping pre-encryption check.")
    except Exception as e:
        logger.warning(f"Encryption pre-check failed (non-critical): {e}")


# ─── Core Table Extractor ─────────────────────────────────────────────────────

def _tables_from_pdf(pdf_path: str, password: Optional[str] = None) -> list:
    """Extract all tables from every page of a PDF using pdfplumber."""
    all_tables = []
    open_kwargs = {"password": password} if password else {}
    with pdfplumber.open(pdf_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            for tbl in tables:
                if not tbl or len(tbl) < 2:
                    continue
                header = [str(c).strip() if c else f"col{i}" for i, c in enumerate(tbl[0])]
                rows   = tbl[1:]
                df = pd.DataFrame(rows, columns=header)
                if len(df) > 0:
                    all_tables.append(df)
    return all_tables


def _full_text_from_pdf(pdf_path: str, password: Optional[str] = None) -> str:
    """Extract complete text from PDF for bank detection and fallback parsing."""
    text = ""
    open_kwargs = {"password": password} if password else {}
    with pdfplumber.open(pdf_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
    return text


# ─── Table → Standard DataFrame ───────────────────────────────────────────────

def _map_table_to_standard(df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """
    Map an arbitrary extracted table to the standard A.E.G.I.S columns.

    KEY FIXES vs v2.1:
    1. IGNORE Autosweep / Reverse Sweep columns — they look like amount cols and confuse matching
    2. amount_col is used ONLY when BOTH debit_col and credit_col are missing
    3. A row with withdrawal=0.00 AND deposit>0 is a valid CREDIT (not skipped)
    4. A row with withdrawal>0 AND deposit=0.00 is a valid DEBIT (not skipped)
    5. En-dash in dates handled by _parse_date
    """
    cols = list(df.columns)

    date_col   = _match_col(cols, DATE_ALIASES)
    desc_col   = _match_col(cols, DESC_ALIASES)
    debit_col  = _match_col(cols, DEBIT_ALIASES)
    credit_col = _match_col(cols, CREDIT_ALIASES)
    ref_col    = _match_col(cols, REF_ALIASES)

    # ✅ FIX: Only use single amount_col if NEITHER debit nor credit col found
    amount_col = None
    if not debit_col and not credit_col:
        amount_col = _match_col(cols, AMOUNT_ALIASES)

    # Need at least date + some amount info
    has_amount = debit_col or credit_col or amount_col
    if not date_col or not has_amount:
        logger.debug(f"Table skipped — date_col={date_col}, has_amount={has_amount}, cols={cols}")
        return None

    logger.info(f"Mapping table: date={date_col}, desc={desc_col}, "
                f"debit={debit_col}, credit={credit_col}, amount={amount_col}, ref={ref_col}")

    records = []
    for idx, row in df.iterrows():
        # ── Date ──────────────────────────────────────────────────────────────
        date_val = _parse_date(row.get(date_col))
        if date_val is None:
            continue  # Skip header repeats / footer rows

        narration = str(row.get(desc_col, "")).strip() if desc_col else ""

        # ── Amounts ───────────────────────────────────────────────────────────
        # ✅ FIX: Parse both columns always; determine txn_type from which is non-zero
        debit  = _parse_amount(row.get(debit_col))  if debit_col  else 0.0
        credit = _parse_amount(row.get(credit_col)) if credit_col else 0.0

        if amount_col:
            # Single amount column — check for Dr/Cr suffix
            raw_amt = str(row.get(amount_col, "0"))
            if re.search(r'(?i)dr', raw_amt):
                debit  = _parse_amount(raw_amt)
                credit = 0.0
            elif re.search(r'(?i)cr', raw_amt):
                credit = _parse_amount(raw_amt)
                debit  = 0.0
            else:
                amt = _parse_amount(raw_amt)
                if amt > 0:
                    credit = amt  # Default to credit if no sign info

        # ✅ FIX: Skip ONLY if BOTH are truly zero (not just one of them)
        if debit == 0.0 and credit == 0.0:
            continue

        if debit > 0:
            txn_type = "DEBIT"
            amount   = debit
        else:
            txn_type = "CREDIT"
            amount   = credit

        # ── UPI ID extraction ─────────────────────────────────────────────────
        upi_s, upi_r = _extract_upi_ids(narration)

        if txn_type == "DEBIT":
            sender_id   = upi_s or "account_holder@self"
            receiver_id = upi_r or "payee@upi"
        else:
            sender_id   = upi_s or "payer@upi"
            receiver_id = upi_r or "account_holder@self"

        # ── Transaction ID ────────────────────────────────────────────────────
        ref_no = str(row.get(ref_col, "")).strip() if ref_col else ""
        if ref_no and ref_no.lower() not in ("nan", "", "0", "none"):
            txn_id = ref_no
        else:
            txn_id = _build_transaction_id(idx, date_val, amount)

        records.append({
            "transaction_id": txn_id,
            "sender_id":      sender_id,
            "receiver_id":    receiver_id,
            "timestamp":      date_val,
            "amount":         amount,
            "type":           txn_type,
            "narration":      narration[:200],
            "location":       "India",
            "device_id":      "stmt_import",
            "upi_app":        "bank_statement",
        })

    if not records:
        return None

    return pd.DataFrame(records)


# ─── Fallback: Text-based Line Parser ─────────────────────────────────────────

def _text_line_parser(full_text: str) -> Optional[pd.DataFrame]:
    """
    Fallback parser for PDFs where pdfplumber can't extract clean tables.
    Uses regex to find lines with date + amount patterns.

    KEY FIX: decimal (.XX) is now optional so amounts like "1,450" are matched.
    """
    # Normalize dashes globally first
    full_text = full_text.replace("\u2013", "-").replace("\u2014", "-")
    full_text = full_text.replace("–", "-").replace("—", "-")

    # ✅ FIX: Made decimal part optional: (?:\.\d{1,2})?
    line_pattern = re.compile(
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4})'  # date
        r'(.{5,80}?)'                                                            # description
        r'([\d,]+(?:\.\d{1,2})?)'                                               # ✅ amount (decimal optional)
        r'(?:\s+([\d,]+(?:\.\d{1,2})?))?',                                      # optional balance
        re.IGNORECASE
    )

    records = []
    lines = full_text.split('\n')
    for idx, line in enumerate(lines):
        m = line_pattern.search(line)
        if not m:
            continue
        date_str = m.group(1)
        desc     = m.group(2).strip()
        amount   = _parse_amount(m.group(3))

        date_val = _parse_date(date_str)
        if date_val is None or amount == 0:
            continue

        line_l = line.lower()
        if any(k in line_l for k in ["dr ", "debit", "withdrawal", "paid out"]):
            txn_type = "DEBIT"
        elif any(k in line_l for k in ["cr ", "credit", "deposit", "received"]):
            txn_type = "CREDIT"
        else:
            txn_type = "CREDIT"  # Default

        upi_s, upi_r = _extract_upi_ids(desc)
        if txn_type == "DEBIT":
            sender_id   = upi_s or "account_holder@self"
            receiver_id = upi_r or "payee@upi"
        else:
            sender_id   = upi_s or "payer@upi"
            receiver_id = upi_r or "account_holder@self"

        records.append({
            "transaction_id": _build_transaction_id(idx, date_val, amount, "TXT"),
            "sender_id":      sender_id,
            "receiver_id":    receiver_id,
            "timestamp":      date_val,
            "amount":         amount,
            "type":           txn_type,
            "narration":      desc[:200],
            "location":       "India",
            "device_id":      "stmt_import",
            "upi_app":        "bank_statement",
        })

    return pd.DataFrame(records) if records else None


# ─── Public API ───────────────────────────────────────────────────────────────

def parse_bank_statement_pdf(pdf_path: str, output_csv_path: str,
                             password: Optional[str] = None) -> dict:
    """
    Main entry point. Parses a bank statement PDF and saves it as a standard CSV.

    Args:
        pdf_path:         Path to the PDF file.
        output_csv_path:  Where to save the parsed CSV.
        password:         Optional decryption password for password-protected PDFs.

    Returns a summary dict with:
      - bank_detected
      - total_rows
      - debit_count / credit_count
      - total_debit / total_credit
      - warnings (list of strings)

    Raises:
        EncryptedPDFError — if the PDF is password-protected and no/wrong password given.
        ValueError        — if the PDF cannot be parsed at all.
    """
    warnings = []

    # Step 0: Encryption check
    _check_pdf_encryption(pdf_path, password)

    # Step 1: Full text for bank detection
    try:
        full_text = _full_text_from_pdf(pdf_path, password)
    except Exception as e:
        raise ValueError(f"Cannot read PDF: {e}")

    if not full_text.strip():
        raise ValueError(
            "PDF appears to be image-based (scanned). Text extraction failed. "
            "Please use a text-based/digital bank statement PDF."
        )

    bank = _detect_bank(full_text)
    logger.info(f"Bank detected: {bank}")

    # Step 2: Extract tables
    tables = []
    try:
        tables = _tables_from_pdf(pdf_path, password)
        logger.info(f"Tables found: {len(tables)}")
    except Exception as e:
        warnings.append(f"Table extraction warning: {e}")

    # Step 3: Map tables → standard format
    dfs = []
    for i, tbl in enumerate(tables):
        mapped = _map_table_to_standard(tbl)
        if mapped is not None and len(mapped) > 0:
            logger.info(f"Table {i}: extracted {len(mapped)} rows")
            dfs.append(mapped)
        else:
            logger.debug(f"Table {i}: no valid rows extracted")

    # Step 4: Fallback to line-based parsing
    if not dfs:
        warnings.append("No structured tables found — using text-line fallback parser.")
        fb = _text_line_parser(full_text)
        if fb is not None and len(fb) > 0:
            logger.info(f"Fallback parser extracted {len(fb)} rows")
            dfs.append(fb)

    if not dfs:
        raise ValueError(
            f"Could not extract any transactions from this PDF (bank detected: {bank}). "
            "Ensure it is a digital (not scanned) bank statement with transaction tables."
        )

    # Step 5: Combine and deduplicate
    final_df = pd.concat(dfs, ignore_index=True)
    final_df.drop_duplicates(subset=["transaction_id"], inplace=True)
    final_df.sort_values("timestamp", inplace=True)
    final_df.reset_index(drop=True, inplace=True)

    # Step 6: Fill required columns with defaults
    for col in ["location", "device_id", "upi_app", "narration", "type"]:
        if col not in final_df.columns:
            final_df[col] = "unknown"

    # Step 7: Save CSV
    final_df.to_csv(output_csv_path, index=False, encoding="utf-8")
    logger.info(f"CSV saved: {output_csv_path} ({len(final_df)} rows)")

    debit_count  = int((final_df["type"] == "DEBIT").sum())
    credit_count = int((final_df["type"] == "CREDIT").sum())

    return {
        "bank_detected":  bank,
        "total_rows":     len(final_df),
        "debit_count":    debit_count,
        "credit_count":   credit_count,
        "total_debit":    round(float(final_df.loc[final_df["type"] == "DEBIT",  "amount"].sum()), 2),
        "total_credit":   round(float(final_df.loc[final_df["type"] == "CREDIT", "amount"].sum()), 2),
        "warnings":       warnings,
    }