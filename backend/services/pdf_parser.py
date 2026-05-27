"""
pdf_parser.py — Smart Indian Bank Statement PDF Parser
Supports: SBI, HDFC, ICICI, Axis, Kotak, PNB, BOB, and any generic tabular statement
Converts parsed data → A.E.G.I.S standard CSV format

v2.1 additions:
  - Encrypted / password-protected PDF support
  - Raises EncryptedPDFError when PDF is locked (so caller can prompt user for password)
"""

import re
import io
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

# ─── Column mapping aliases ────────────────────────────────────────────────────
DATE_ALIASES    = ["date", "txn date", "transaction date", "value date", "posting date", "tran date", "trans date"]
DESC_ALIASES    = ["description", "narration", "particulars", "transaction details", "remarks",
                   "transaction description", "details", "transaction remarks"]
DEBIT_ALIASES   = ["debit", "debit(dr)", "debit amount", "withdrawal", "withdrawal amount",
                   "dr", "dr amount", "withdrawl", "paid out", "debit(inr)"]
CREDIT_ALIASES  = ["credit", "credit(cr)", "credit amount", "deposit", "deposit amount",
                   "cr", "cr amount", "paid in", "credit(inr)"]
AMOUNT_ALIASES  = ["amount", "transaction amount", "txn amount", "inr", "rs"]
BALANCE_ALIASES = ["balance", "closing balance", "available balance", "running balance"]
REF_ALIASES     = ["reference", "ref no", "ref number", "chq no", "chq/ref no",
                   "transaction id", "txn id", "utr no", "utr number", "upi ref", "ref"]


# ─── Utility helpers ──────────────────────────────────────────────────────────

def _normalize_col(col: str) -> str:
    return col.strip().lower().replace("\n", " ").replace("  ", " ")


def _match_col(cols: list, aliases: list) -> Optional[str]:
    """Find the first column whose normalized name matches any alias."""
    norm = {_normalize_col(c): c for c in cols}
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
    """Clean currency strings → float. Returns 0.0 on failure."""
    if pd.isna(val) or val is None:
        return 0.0
    s = str(val).replace(",", "").replace("₹", "").replace("INR", "").strip()
    # Remove trailing Dr/Cr markers
    s = re.sub(r'(?i)(dr|cr)\s*$', '', s).strip()
    try:
        return float(s) if s else 0.0
    except ValueError:
        return 0.0


def _parse_date(val) -> Optional[pd.Timestamp]:
    """Try multiple date formats common in Indian bank statements."""
    if pd.isna(val) or val is None:
        return None
    s = str(val).strip()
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


def _extract_upi_ids(text: str) -> tuple[Optional[str], Optional[str]]:
    """Extract UPI IDs from a narration / description string."""
    # Match VPA patterns like user@bank, mobile@upi, etc.
    upi_pattern = r'[a-zA-Z0-9.\-_+]+@[a-zA-Z0-9]+(?:\.[a-zA-Z]+)?'
    matches = re.findall(upi_pattern, text)
    # Filter obvious non-UPI matches (email-like with dots in domain aren't UPI)
    vpas = [m for m in matches if not re.search(r'@gmail|@yahoo|@hotmail|@outlook', m, re.I)]
    if len(vpas) >= 2:
        return vpas[0], vpas[1]
    elif len(vpas) == 1:
        return vpas[0], None
    return None, None


def _infer_upi_ids_from_narration(narration: str, account_holder: str = "self") -> tuple[str, str]:
    """
    Try to extract sender/receiver from narration.
    For UPI credit: external is sender, account holder is receiver.
    For UPI debit:  account holder is sender, external is receiver.
    """
    s, r = _extract_upi_ids(narration)

    # Patterns like "UPI-XXXXXX/UPI Ref No" to extract name hints
    name_hint = re.search(r'(?:UPI[-/]|P2P[-/]|IMPS[-/])([A-Z0-9]+)', narration, re.I)
    name_hint = name_hint.group(1).lower()[:12] if name_hint else "unknown"

    if s:
        return s, r or f"{name_hint}@upi"
    return f"{account_holder}@self", f"{name_hint}@upi"


def _build_transaction_id(row_idx: int, date_str: str, amount: float, prefix: str = "STMT") -> str:
    clean_date = re.sub(r'[^0-9]', '', str(date_str))[:8]
    amt_str    = str(int(abs(amount))).zfill(6)
    return f"{prefix}-{clean_date}-{amt_str}-{row_idx:04d}"


# ─── Encryption Check ─────────────────────────────────────────────────────────

def _check_pdf_encryption(pdf_path: str, password: Optional[str]) -> None:
    """
    Check whether a PDF is encrypted.  If it is:
      - password is None/empty  → raise EncryptedPDFError('NEEDS_PASSWORD')
      - password is wrong        → raise EncryptedPDFError('WRONG_PASSWORD')
      - password is correct      → return silently (pdfplumber will decrypt on open)

    Uses pypdf for encryption detection (lightweight, no full parse needed).
    Falls back gracefully if pypdf is not installed.
    """
    try:
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        if reader.is_encrypted:
            if not password:
                raise EncryptedPDFError("NEEDS_PASSWORD")
            # Try decrypting with supplied password
            result = reader.decrypt(password)
            # decrypt() returns 0 on failure, 1 for user-pw match, 2 for owner-pw match
            if result == 0:
                raise EncryptedPDFError("WRONG_PASSWORD")
            logger.info("PDF decrypted successfully with supplied password.")
    except EncryptedPDFError:
        raise  # re-raise our own errors unchanged
    except ImportError:
        # pypdf not installed — try pdfplumber directly and let it raise naturally
        logger.warning("pypdf not installed; skipping pre-encryption check.")
    except Exception as e:
        logger.warning(f"Encryption pre-check failed (non-critical): {e}")


# ─── Core Table Extractor ─────────────────────────────────────────────────────

def _tables_from_pdf(pdf_path: str, password: Optional[str] = None) -> list[pd.DataFrame]:
    """Extract all tables from every page of a PDF using pdfplumber."""
    all_tables = []
    open_kwargs = {"password": password} if password else {}
    with pdfplumber.open(pdf_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            for tbl in tables:
                if not tbl or len(tbl) < 2:
                    continue
                # Use first row as header if it looks like one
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
    Map an arbitrary extracted table to the standard A.E.G.I.S columns:
    transaction_id, sender_id, receiver_id, timestamp, amount, narration, type
    Returns None if the table doesn't look like a transaction table.
    """
    cols = list(df.columns)

    date_col    = _match_col(cols, DATE_ALIASES)
    desc_col    = _match_col(cols, DESC_ALIASES)
    debit_col   = _match_col(cols, DEBIT_ALIASES)
    credit_col  = _match_col(cols, CREDIT_ALIASES)
    amount_col  = _match_col(cols, AMOUNT_ALIASES) if not (debit_col or credit_col) else None
    ref_col     = _match_col(cols, REF_ALIASES)

    # Need at least date + amount info to be a valid transaction table
    has_amount = debit_col or credit_col or amount_col
    if not date_col or not has_amount:
        return None

    records = []
    for idx, row in df.iterrows():
        date_val = _parse_date(row.get(date_col))
        if date_val is None:
            continue  # Skip rows with unparseable dates (often headers/footers)

        narration = str(row.get(desc_col, "")) if desc_col else ""

        debit  = _parse_amount(row.get(debit_col))  if debit_col  else 0.0
        credit = _parse_amount(row.get(credit_col)) if credit_col else 0.0

        if amount_col:
            raw_amt = str(row.get(amount_col, "0"))
            # Some banks put Dr/Cr suffix in the amount column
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

        # Determine transaction type and amount
        if debit > 0:
            txn_type  = "DEBIT"
            amount    = debit
        elif credit > 0:
            txn_type  = "CREDIT"
            amount    = credit
        else:
            continue  # Zero-amount row, skip

        # Extract UPI IDs from narration
        upi_s, upi_r = _extract_upi_ids(narration)

        if txn_type == "DEBIT":
            sender_id   = upi_s or "account_holder@self"
            receiver_id = upi_r or "payee@upi"
        else:
            sender_id   = upi_s or "payer@upi"
            receiver_id = upi_r or "account_holder@self"

        ref_no = str(row.get(ref_col, "")).strip() if ref_col else ""
        txn_id = ref_no if ref_no and ref_no.lower() not in ("nan", "") else \
                 _build_transaction_id(idx, date_val, amount)

        records.append({
            "transaction_id": txn_id,
            "sender_id":      sender_id,
            "receiver_id":    receiver_id,
            "timestamp":      date_val,
            "amount":         amount,
            "type":           txn_type,
            "narration":      narration[:200],
            # Dummy columns expected by A.E.G.I.S feature engine (filled with defaults)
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
    """
    # Pattern: date  ...description...  amount  balance
    line_pattern = re.compile(
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4})'  # date
        r'(.{5,80}?)'  # description (non-greedy)
        r'([\d,]+\.\d{2})'  # amount
        r'(?:\s+([\d,]+\.\d{2}))?',  # optional balance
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

        # Try to guess Dr/Cr from context keywords
        line_l = line.lower()
        if any(k in line_l for k in ["dr ", "debit", "withdrawal", "paid"]):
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
    Main entry point.  Parses a bank statement PDF and saves it as a standard CSV.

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
        EncryptedPDFError   — if the PDF is password-protected and no / wrong password given.
        ValueError          — if the PDF cannot be parsed (scanned image, no tables, etc.).
    """
    warnings = []

    # ── Step 0: Check for encryption BEFORE trying full extraction ────────────
    _check_pdf_encryption(pdf_path, password)

    # Step 1: Full text extraction for bank detection
    try:
        full_text = _full_text_from_pdf(pdf_path, password)
    except Exception as e:
        raise ValueError(f"Cannot read PDF: {e}")

    if not full_text.strip():
        raise ValueError("PDF appears to be image-based (scanned). Text extraction failed. "
                         "Please use a text-based/digital bank statement PDF.")

    bank = _detect_bank(full_text)

    # Step 2: Extract tables
    tables = []
    try:
        tables = _tables_from_pdf(pdf_path, password)
    except Exception as e:
        warnings.append(f"Table extraction warning: {e}")

    # Step 3: Map tables to standard format
    dfs = []
    for tbl in tables:
        mapped = _map_table_to_standard(tbl)
        if mapped is not None and len(mapped) > 0:
            dfs.append(mapped)

    # Step 4: Fallback to line-based parsing if no tables found
    if not dfs:
        warnings.append("No structured tables found — using text-line fallback parser.")
        fb = _text_line_parser(full_text)
        if fb is not None and len(fb) > 0:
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

    # Step 6: Fill any remaining required columns with sensible defaults
    for col in ["location", "device_id", "upi_app", "narration", "type"]:
        if col not in final_df.columns:
            final_df[col] = "unknown"

    # Step 7: Save to CSV
    final_df.to_csv(output_csv_path, index=False, encoding="utf-8")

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
