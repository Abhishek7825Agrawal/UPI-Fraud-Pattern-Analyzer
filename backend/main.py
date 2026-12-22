from fastapi import FastAPI, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from typing import List, Optional
import os, shutil, tempfile, pandas as pd, numpy as np
import logging, asyncio, json

from services.data_simulator   import generate_synthetic_data
from services.risk_scoring     import analyze_all_transactions
from services.cases_manager    import (
    get_all_cases, create_case, update_case, delete_case
)
from services.pdf_parser       import parse_bank_statement_pdf, EncryptedPDFError
from services.excel_parser     import parse_bank_statement_excel
from services.fir_generator    import build_fir_data
from services.database         import (
    create_user, verify_user, create_session, get_user_by_token, logout_session,
    log_upload, get_all_uploads, UPLOADS_DIR, init_db
)

from fastapi import Depends, Header
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("aegis")

# ─── Safe timestamp formatter ─────────────────────────────────────────────────
def _safe_ts(val) -> str:
    """Return a formatted timestamp string regardless of whether val is already
    a string or a pandas Timestamp / datetime object."""
    if val is None:
        return ""
    if hasattr(val, 'strftime'):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    s = str(val).strip()
    # Try to reformat common ISO-like strings
    try:
        import pandas as pd
        return pd.Timestamp(s).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return s

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR      = os.path.dirname(__file__)
DATA_FILE     = os.path.normpath(os.path.join(BASE_DIR, "..", "data", "synthetic_transactions.csv"))
FRONTEND_DIR  = os.path.normpath(os.path.join(BASE_DIR, "..", "frontend"))

app = FastAPI(title="A.E.G.I.S — UPI Fraud Analyzer", version="3.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ─── WebSocket Connection Manager ────────────────────────────────────────────
class WSManager:
    def __init__(self):
        self.active: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, msg: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

ws_manager = WSManager()

# ─── Startup: ensure DB is initialised before any request ─────────────────────
@app.on_event("startup")
def on_startup():
    init_db()
    logger.info("A.E.G.I.S backend started — DB ready.")

# ─── In-Memory Analysis Cache ─────────────────────────────────────────────────
cache: dict = {"all": None, "flagged": None, "graph": None, "stats": None}

def _clear_cache():
    """Wipe stale analysis results whenever new data is uploaded."""
    cache["all"] = cache["flagged"] = cache["graph"] = cache["stats"] = None

# ─── Auth Dependency ──────────────────────────────────────────────────────────
def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    token = authorization.split(" ")[1]
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Session expired or invalid")
    return user

def get_current_admin(user: dict = Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def _do_analysis():
    # ── Auto-generate ONLY if data file is completely missing ─────────────────
    # IMPORTANT: Do NOT overwrite real bank statement data. Real statements
    # can have as few as 20-100 rows and that is perfectly valid.
    if not os.path.exists(DATA_FILE):
        logger.warning("No data file found — auto-generating 5000 synthetic transactions.")
        data_dir = os.path.normpath(os.path.join(BASE_DIR, "..", "data"))
        os.makedirs(data_dir, exist_ok=True)
        generate_synthetic_data(5000, DATA_FILE)
    else:
        try:
            _check = pd.read_csv(DATA_FILE, nrows=2)
            if _check.empty:
                logger.warning("Data file is empty — auto-generating 5000 synthetic transactions.")
                generate_synthetic_data(5000, DATA_FILE)
        except Exception:
            logger.warning("Data file unreadable — auto-generating 5000 synthetic transactions.")
            generate_synthetic_data(5000, DATA_FILE)

    all_df, flagged_df, G = analyze_all_transactions(DATA_FILE)
    cache["all"]     = all_df
    cache["flagged"] = flagged_df
    cache["graph"]   = G
    cache["stats"]   = {
        "total_transactions":   len(all_df),
        "flagged_transactions": len(flagged_df),
        "critical_alerts": int((flagged_df['risk_level'] == 'CRITICAL').sum()),
        "high_alerts":     int((flagged_df['risk_level'] == 'HIGH').sum()),
        "medium_alerts":   int((flagged_df['risk_level'] == 'MEDIUM').sum()),
    }
    return cache["stats"]


# ─── Health ──────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "engine": "A.E.G.I.S v2.0"}


# ─── Simulate ─────────────────────────────────────────────────────────────────
@app.post("/simulate")
def simulate(num_records: int = 5000, user: dict = Depends(get_current_user)):
    try:
        # BUG FIX: use explicit absolute data dir — dirname() on normpath can
        # return empty string on some Windows configurations.
        data_dir = os.path.normpath(os.path.join(BASE_DIR, "..", "data"))
        os.makedirs(data_dir, exist_ok=True)
        generate_synthetic_data(num_records, DATA_FILE)
        _clear_cache()           # wipe stale analysis after new data
        logger.info(f"Simulate done: {num_records} records generated by {user['username']}")
        return {"status": "success", "message": f"{num_records} transactions generated successfully."}
    except Exception as e:
        logger.error(f"Simulate error: {e}", exc_info=True)
        raise HTTPException(500, f"Simulation failed: {e}")

# ─── Auth Endpoints ───────────────────────────────────────────────────────────
class AuthModel(BaseModel):
    username: str
    password: str

@app.post("/auth/register")
def register(body: AuthModel):
    if create_user(body.username, body.password):
        return {"status": "success", "message": "User registered successfully"}
    raise HTTPException(status_code=400, detail="Username already exists")

@app.post("/auth/login")
def login(body: AuthModel):
    user = verify_user(body.username, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_session(user['id'])
    return {
        "status": "success", 
        "token": token, 
        "username": user['username'], 
        "role": user['role']
    }

@app.post("/auth/logout")
def logout(authorization: str = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
        logout_session(token)
    return {"status": "success"}


# ─── CSV Upload ───────────────────────────────────────────────────────────────
@app.post("/upload")
async def upload(
    file: UploadFile = File(...),
    pdf_password: str = Form(None),   # optional — only needed for encrypted PDFs
    user: dict = Depends(get_current_user)
):
    fname = file.filename or ""
    ext   = os.path.splitext(fname)[-1].lower()

    if ext not in (".csv", ".pdf", ".xlsx", ".xls"):
        raise HTTPException(400, "Only CSV, PDF or Excel files are accepted.")

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)

    # Generate unique stored filename
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    stored_name = f"{user['username']}_{ts}{ext}"
    stored_path = os.path.join(UPLOADS_DIR, stored_name)

    # Always clear stale cache when new data arrives
    _clear_cache()

    # ── Excel path: parse → convert to CSV ─────────────────────────────────────
    if ext in (".xlsx", ".xls"):
        tmp_xlsx = DATA_FILE.replace(".csv", f"_tmp_upload{ext}")

        content = await file.read()
        if not content:
            raise HTTPException(400, "Uploaded Excel file is empty.")

        with open(tmp_xlsx, "wb") as fh:
            fh.write(content)

        shutil.copy2(tmp_xlsx, stored_path)
        log_upload(user['id'], fname, stored_name, 'xlsx')

        try:
            logger.info(f"Parsing Excel: {fname} for user {user['username']}")
            summary = parse_bank_statement_excel(tmp_xlsx, DATA_FILE)
            logger.info(f"Excel parsed OK: {summary['total_rows']} rows, format={summary['format_type']}")
        except ValueError as e:
            logger.error(f"Excel parse error: {e}")
            raise HTTPException(422, str(e))
        except Exception as e:
            logger.error(f"Excel unexpected error: {e}")
            raise HTTPException(500, f"Excel processing failed: {e}")
        finally:
            if os.path.exists(tmp_xlsx):
                os.remove(tmp_xlsx)

        return {
            "status":  "success",
            "message": (
                f"Excel parsed! Format: {summary['format_type']} · "
                f"{summary['total_rows']} transactions extracted "
                f"({summary['debit_count']} debits, {summary['credit_count']} credits)."
            ),
            "summary": summary,
        }

    # ── PDF path: parse → convert to CSV ──────────────────────────────────────
    if ext == ".pdf":
        tmp_pdf = DATA_FILE.replace(".csv", "_tmp_upload.pdf")

        # Read uploaded bytes
        content = await file.read()
        if not content:
            raise HTTPException(400, "Uploaded PDF file is empty.")

        with open(tmp_pdf, "wb") as fh:
            fh.write(content)

        # Save permanent copy
        shutil.copy2(tmp_pdf, stored_path)
        log_upload(user['id'], fname, stored_name, 'pdf')

        try:
            logger.info(f"Parsing PDF: {fname} for user {user['username']} (password={'yes' if pdf_password else 'no'})")
            summary = parse_bank_statement_pdf(tmp_pdf, DATA_FILE, password=pdf_password or None)
            logger.info(f"PDF parsed OK: {summary['total_rows']} rows, bank={summary['bank_detected']}")
        except EncryptedPDFError as e:
            reason = str(e)  # 'NEEDS_PASSWORD' or 'WRONG_PASSWORD'
            logger.warning(f"PDF encryption error: {reason} for file {fname}")
            # Return HTTP 423 (Locked) so frontend knows to prompt for password
            from fastapi.responses import JSONResponse
            return JSONResponse(
                status_code=423,
                content={
                    "status":    "encrypted",
                    "encrypted": True,
                    "reason":    reason,
                    "detail":    (
                        "This PDF is password-protected. Please enter the password to unlock it."
                        if reason == "NEEDS_PASSWORD"
                        else "Incorrect PDF password. Please try again."
                    ),
                }
            )
        except ValueError as e:
            logger.error(f"PDF parse error: {e}")
            raise HTTPException(422, str(e))
        except Exception as e:
            logger.error(f"PDF unexpected error: {e}")
            raise HTTPException(500, f"PDF processing failed: {e}")
        finally:
            if os.path.exists(tmp_pdf):
                os.remove(tmp_pdf)

        return {
            "status":  "success",
            "message": (
                f"PDF parsed! Bank: {summary['bank_detected']} · "
                f"{summary['total_rows']} transactions extracted "
                f"({summary['debit_count']} debits, {summary['credit_count']} credits)."
            ),
            "summary": summary,
        }

    # ── CSV path ───────────────────────────────────────────────────────────────
    content = await file.read()
    if not content:
        raise HTTPException(400, "Uploaded CSV file is empty.")

    with open(DATA_FILE, "wb") as fh:
        fh.write(content)

    # Save permanent copy
    shutil.copy2(DATA_FILE, stored_path)
    log_upload(user['id'], fname, stored_name, 'csv')

    # BUG FIX: validate only that MINIMUM required columns exist
    # (PDF-parsed CSVs have extra cols like 'type','narration' — that's fine)
    try:
        df_check = pd.read_csv(DATA_FILE, nrows=5, encoding='utf-8')
    except Exception as e:
        raise HTTPException(422, f"Cannot read CSV: {e}")

    REQUIRED = {"transaction_id", "sender_id", "receiver_id", "timestamp", "amount"}
    missing  = REQUIRED - set(df_check.columns)
    if missing:
        raise HTTPException(
            422,
            f"CSV is missing required columns: {sorted(missing)}. "
            f"Found columns: {sorted(df_check.columns.tolist())}"
        )

    logger.info(f"CSV uploaded: {fname} ({len(df_check)} preview rows) by {user['username']}")
    return {"status": "success", "message": f"'{fname}' uploaded — {len(pd.read_csv(DATA_FILE))} rows ready.", "rows": len(pd.read_csv(DATA_FILE))}


# ─── Analyze ──────────────────────────────────────────────────────────────────
@app.get("/analyze")
def analyze(user: dict = Depends(get_current_user)):
    try:
        stats = _do_analysis()
        return {"status": "success", "stats": stats}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


# ─── Stats ────────────────────────────────────────────────────────────────────
@app.get("/stats")
def stats():
    if not cache["stats"]:
        raise HTTPException(404, "No analysis run yet.")
    return cache["stats"]


# ─── Alerts ───────────────────────────────────────────────────────────────────
# ─── PATCH: Replace the /alerts endpoint in backend/main.py ──────────────────
# Find the existing @app.get("/alerts") block and replace it with this entire block.
# This adds 12 new fields to the response so the frontend Risk Analysis panel
# can display 19 factors instead of 7.

@app.get("/alerts")
def alerts(risk_level: str = None, limit: int = 200):
    if cache["flagged"] is None:
        _do_analysis()
    df = cache["flagged"].copy()
    if risk_level and risk_level.upper() != "ALL":
        df = df[df['risk_level'] == risk_level.upper()]
    out = []
    for _, r in df.head(limit).iterrows():
        out.append({
            # ── Original fields (keep as-is) ──────────────────────────────────
            "transaction_id":       r['transaction_id'],
            "sender_id":            r['sender_id'],
            "receiver_id":          r['receiver_id'],
            "amount":               round(float(r['amount']), 2),
            "timestamp":            _safe_ts(r.get('timestamp')),
            "risk_score":           round(float(r['final_risk_score']), 1),
            "risk_level":           r['risk_level'],
            "explanation":          r['explanation'],
            "location":             r.get('location', ''),
            "device_id":            r.get('device_id', ''),
            "hour_of_day":          int(r.get('hour_of_day', 0)),
            "is_night":             bool(r.get('is_night_transaction', 0)),
            "is_round":             bool(r.get('is_round_amount', 0)),
            "is_impossible_travel": bool(r.get('is_impossible_travel', 0)),
            "geo_speed_kmh":        round(float(r.get('geo_speed_kmh', 0)), 1),
            "unique_devices_24h":   int(r.get('unique_devices_24h', 1)),

            # ── NEW fields for expanded Risk Analysis panel ────────────────────
            # 1. Velocity — how many txns this sender did in last 1 hour
            "tx_count_1h":          int(r.get('tx_count_1h', 1)),

            # 2. Structuring — how many txns in 24h (combine with amount check in JS)
            "tx_count_24h":         int(r.get('tx_count_24h', 1)),

            # 3. New receiver flag (first-time relationship)
            "is_new_receiver":      bool(r.get('is_new_receiver', False)),

            # 4. Dormant account — days since last transaction before this one
            "days_since_last_txn":  round(float(r.get('days_since_last_txn', 0)), 1),

            # 5. Mule account — how many unique senders sent TO this receiver
            "recv_unique_senders":  int(r.get('recv_unique_senders', 1)),

            # 6. Near-threshold structuring flag (just below ₹10K/₹50K/₹1L/₹5L)
            "is_near_threshold":    bool(r.get('is_near_threshold', False)),

            # 7. Bot-like pattern — transactions in the same second burst
            "same_second_count":    int(r.get('same_second_count', 1)),

            # 8. Rapid receiver rotation — unique receivers in 1 hour
            "unique_recv_1h":       int(r.get('unique_recv_1h', 1)),

            # 9. Amount deviation ratio vs user's own 30-day average
            "amount_ratio":         round(float(r.get('amount_ratio', 1.0)), 1),

            # 10. Narration scam keyword flag
            "narration_scam_flag":  bool(r.get('narration_scam_flag', False)),
            "narration_kw_count":   int(r.get('narration_kw_count', 0)),
            "narration":            str(r.get('narration', '')),

            # 11. Score breakdown for panel sub-scores
            "score_breakdown":      r.get('score_breakdown', {}),

            # 12. Escalating amount pattern
            "is_escalating":        bool(r.get('is_escalating', False)),
        })
    return {"alerts": out, "count": len(out)}


@app.get("/transactions")
def get_transactions(risk_level: str = None, limit: int = 10000):
    if cache["all"] is None:
        try:
            _do_analysis()
        except Exception:
            return {"transactions": [], "count": 0}
    df = cache["all"].copy()
    
    # Merge risk levels from flagged cache if available
    if cache["flagged"] is not None and not cache["flagged"].empty:
        risk_map = cache["flagged"].set_index("transaction_id")[["risk_level", "final_risk_score"]].to_dict(orient="index")
        df["risk_level"] = df["transaction_id"].map(lambda x: risk_map.get(x, {}).get("risk_level", "LOW"))
        df["risk_score"] = df["transaction_id"].map(lambda x: risk_map.get(x, {}).get("final_risk_score", 0.0))
    else:
        df["risk_level"] = "LOW"
        df["risk_score"] = 0.0

    if risk_level and risk_level.upper() != "ALL":
        df = df[df['risk_level'] == risk_level.upper()]
        
    out = []
    for _, r in df.head(limit).iterrows():
        out.append({
            "transaction_id": r['transaction_id'],
            "sender_id":      r['sender_id'],
            "receiver_id":    r['receiver_id'],
            "amount":         round(float(r['amount']), 2),
            "timestamp":      _safe_ts(r.get('timestamp')),
            "type":           r.get('type', 'DEBIT'),
            "narration":      r.get('narration', ''),
            "risk_score":     round(float(r.get('risk_score', 0.0)), 1),
            "risk_level":     r.get('risk_level', 'LOW'),
            "location":       r.get('location', 'India'),
            "device_id":      r.get('device_id', 'unknown'),
        })
    return {"transactions": out, "count": len(out)}


# ─── Heatmap Data ────────────────────────────────────────────────────────────
@app.get("/heatmap-data")
def heatmap():
    if cache["flagged"] is None:
        _do_analysis()
    df = cache["flagged"].copy()
    # 7 × 24 matrix: rows = weekday (0-6), cols = hour (0-23)
    matrix = [[0]*24 for _ in range(7)]
    for _, r in df.iterrows():
        d = int(r.get('day_of_week', 0))
        h = int(r.get('hour_of_day', 0))
        matrix[d][h] += 1
    days = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
    return {"matrix": matrix, "days": days, "hours": list(range(24))}


# ─── (Graph Data with date filter defined below) ─────────────────────────────


# ─── Risk Distribution ────────────────────────────────────────────────────────
@app.get("/risk-distribution")
def risk_dist():
    if cache["flagged"] is None:
        _do_analysis()
    dist = cache["flagged"]['risk_level'].value_counts().to_dict()
    return {"distribution": dist}


# ─── Mule Accounts ────────────────────────────────────────────────────────────
@app.get("/mule-accounts")
def mules():
    if cache["all"] is None:
        _do_analysis()
    df = cache["all"]
    stats = (
        df.groupby('receiver_id')
        .agg(unique_senders=('sender_id','nunique'),
             total_received=('amount','sum'),
             num_transactions=('transaction_id','count'))
        .reset_index()
    )
    mule_df = stats[stats['unique_senders'] >= 8].sort_values('unique_senders', ascending=False)
    mule_df['total_received'] = mule_df['total_received'].round(2)
    return {"mule_accounts": mule_df.head(50).to_dict(orient='records'), "count": len(mule_df)}


# ─── User Profile ─────────────────────────────────────────────────────────────
@app.get("/user-profile/{user_id}")
def user_profile(user_id: str):
    if cache["all"] is None:
        _do_analysis()
    all_df = cache["all"]
    fl_df  = cache["flagged"]
    sent   = all_df[all_df['sender_id']   == user_id]
    recv   = all_df[all_df['receiver_id'] == user_id]
    flagged = fl_df[fl_df['sender_id']    == user_id]
    if sent.empty and recv.empty:
        raise HTTPException(404, "User not found.")
    return {
        "user_id":            user_id,
        "total_sent":         len(sent),
        "total_received":     len(recv),
        "total_amount_sent":  round(float(sent['amount'].sum()), 2),
        "avg_transaction":    round(float(sent['amount'].mean()), 2) if not sent.empty else 0,
        "flagged_count":      len(flagged),
        "max_risk_score":     round(float(flagged['final_risk_score'].max()), 1) if not flagged.empty else 0,
        "risk_level":         flagged['risk_level'].iloc[0] if not flagged.empty else "LOW",
        "unique_receivers":   int(sent['receiver_id'].nunique()),
        "devices":            list(sent['device_id'].unique()),
        "locations":          list(sent['location'].unique()),
    }


# ─── Case Management ──────────────────────────────────────────────────────────
class CaseCreate(BaseModel):
    title:       str
    description: str
    linked_txns: List[str] = []
    severity:    str = "HIGH"

class CaseUpdate(BaseModel):
    status: Optional[str] = None
    note:   Optional[str] = None

@app.get("/cases")
def list_cases(user: dict = Depends(get_current_user)):
    return {"cases": get_all_cases()}

@app.post("/cases")
def new_case(body: CaseCreate, user: dict = Depends(get_current_user)):
    c = create_case(body.title, body.description, body.linked_txns, body.severity)
    return {"status": "created", "case": c}

@app.put("/cases/{case_id}")
def edit_case(case_id: str, body: CaseUpdate, user: dict = Depends(get_current_user)):
    c = update_case(case_id, body.status, body.note)
    if not c:
        raise HTTPException(404, "Case not found.")
    return {"status": "updated", "case": c}

@app.delete("/cases/{case_id}")
def remove_case(case_id: str, user: dict = Depends(get_current_user)):
    delete_case(case_id)
    return {"status": "deleted"}


# ─── Report Data ──────────────────────────────────────────────────────────────
@app.get("/report-data")
def report_data(user: dict = Depends(get_current_user)):
    if cache["flagged"] is None:
        _do_analysis()
    s = cache["stats"]
    top = cache["flagged"]
    rows = []
    for _, r in top.iterrows():
        rows.append({
            "transaction_id": r['transaction_id'],
            "sender_id":      r['sender_id'],
            "receiver_id":    r['receiver_id'],
            "amount":         round(float(r['amount']),2),
            "timestamp":      _safe_ts(r.get('timestamp')),
            "risk_score":     round(float(r['final_risk_score']),1),
            "risk_level":     r['risk_level'],
            "explanation":    r['explanation'],
        })
    return {"stats": s, "top_alerts": rows, "generated_at": pd.Timestamp.now().isoformat()}

# ─── Admin Endpoints ─────────────────────────────────────────────────────────
@app.get("/admin/uploads")
def admin_list_uploads(admin: dict = Depends(get_current_admin)):
    return {"status": "success", "uploads": get_all_uploads()}

@app.get("/admin/download/{filename}")
def admin_download_file(filename: str, admin: dict = Depends(get_current_admin)):
    file_path = os.path.join(UPLOADS_DIR, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(file_path, filename=filename)


# ─── WebSocket: Real-time Alert Feed ─────────────────────────────────────────
@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    await ws_manager.connect(websocket)
    logger.info("WebSocket client connected")
    try:
        last_count = 0
        while True:
            await asyncio.sleep(4)
            if cache["flagged"] is not None:
                flagged = cache["flagged"]
                current_count = len(flagged)
                # Send latest critical alert if new ones detected
                if current_count != last_count:
                    last_count = current_count
                    critical = flagged[flagged['risk_level'] == 'CRITICAL'].head(3)
                    alerts_out = []
                    for _, r in critical.iterrows():
                        alerts_out.append({
                            "transaction_id": r['transaction_id'],
                            "sender_id":      r['sender_id'],
                            "receiver_id":    r['receiver_id'],
                            "amount":         round(float(r['amount']), 2),
                            "risk_score":     round(float(r['final_risk_score']), 1),
                            "risk_level":     r['risk_level'],
                            "timestamp":      _safe_ts(r.get('timestamp')),
                            "flags":          r['explanation'][:2] if isinstance(r['explanation'], list) else [],
                        })
                    await ws_manager.broadcast({
                        "type": "NEW_ALERTS",
                        "count": current_count,
                        "alerts": alerts_out,
                        "ts": datetime.now().isoformat()
                    })
                else:
                    # Heartbeat ping
                    await websocket.send_json({"type": "PING", "ts": datetime.now().isoformat()})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
        logger.info("WebSocket client disconnected")
    except Exception as e:
        ws_manager.disconnect(websocket)
        logger.error(f"WebSocket error: {e}")


# ─── Batch Upload (multiple PDFs / CSVs) ──────────────────────────────────────
@app.post("/upload-batch")
async def upload_batch(files: List[UploadFile] = File(...), user: dict = Depends(get_current_user)):
    if len(files) > 10:
        raise HTTPException(400, "Maximum 10 files per batch.")

    results = []
    combined_dfs = []

    for file in files:
        fname = file.filename or ""
        ext   = os.path.splitext(fname)[-1].lower()
        if ext not in (".csv", ".pdf", ".xlsx", ".xls"):
            results.append({"file": fname, "status": "skipped", "reason": "Not CSV/PDF/XLSX"})
            continue

        content = await file.read()
        if not content:
            results.append({"file": fname, "status": "skipped", "reason": "Empty file"})
            continue

        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        stored_name = f"{user['username']}_{ts}{ext}"
        stored_path = os.path.join(UPLOADS_DIR, stored_name)

        try:
            if ext in (".xlsx", ".xls"):
                tmp_xlsx = os.path.join(UPLOADS_DIR, f"tmp_{ts}{ext}")
                tmp_csv = os.path.join(UPLOADS_DIR, f"tmp_{ts}.csv")
                with open(tmp_xlsx, "wb") as fh: fh.write(content)
                shutil.copy2(tmp_xlsx, stored_path)
                log_upload(user['id'], fname, stored_name, 'xlsx')
                summary = parse_bank_statement_excel(tmp_xlsx, tmp_csv)
                df = pd.read_csv(tmp_csv, encoding='utf-8')
                combined_dfs.append(df)
                os.remove(tmp_xlsx); os.remove(tmp_csv)
                results.append({"file": fname, "status": "ok", "rows": summary['total_rows'],
                                 "bank": summary['bank_detected']})
            elif ext == ".pdf":
                tmp_pdf = os.path.join(UPLOADS_DIR, f"tmp_{ts}.pdf")
                tmp_csv = os.path.join(UPLOADS_DIR, f"tmp_{ts}.csv")
                with open(tmp_pdf, "wb") as fh: fh.write(content)
                shutil.copy2(tmp_pdf, stored_path)
                log_upload(user['id'], fname, stored_name, 'pdf')
                summary = parse_bank_statement_pdf(tmp_pdf, tmp_csv)
                df = pd.read_csv(tmp_csv, encoding='utf-8')
                combined_dfs.append(df)
                os.remove(tmp_pdf); os.remove(tmp_csv)
                results.append({"file": fname, "status": "ok", "rows": summary['total_rows'],
                                 "bank": summary['bank_detected']})
            else:
                with open(stored_path, "wb") as fh: fh.write(content)
                log_upload(user['id'], fname, stored_name, 'csv')
                df = pd.read_csv(stored_path, encoding='utf-8')
                combined_dfs.append(df)
                results.append({"file": fname, "status": "ok", "rows": len(df)})
        except Exception as e:
            results.append({"file": fname, "status": "error", "reason": str(e)})

    if combined_dfs:
        merged = pd.concat(combined_dfs, ignore_index=True)
        # Ensure required cols
        for col in ['location', 'device_id', 'upi_app']:
            if col not in merged.columns:
                merged[col] = 'unknown'
        if 'timestamp' not in merged.columns:
            raise HTTPException(422, "Files missing 'timestamp' column.")
        merged['timestamp'] = pd.to_datetime(merged['timestamp'], errors='coerce')
        merged.dropna(subset=['timestamp'], inplace=True)
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        merged.to_csv(DATA_FILE, index=False, encoding='utf-8')
        _clear_cache()
        total_rows = len(merged)
    else:
        total_rows = 0

    return {
        "status": "success",
        "files_processed": len(results),
        "total_rows_merged": total_rows,
        "results": results,
        "message": f"Batch processed: {total_rows} total transactions merged."
    }


# ─── FIR Data Generation ──────────────────────────────────────────────────────
@app.get("/fir-data")
def fir_data(user: dict = Depends(get_current_user)):
    if cache["flagged"] is None:
        _do_analysis()
    try:
        data = build_fir_data(cache["flagged"], cache["all"])
        return data
    except Exception as e:
        raise HTTPException(500, f"FIR generation failed: {e}")


# ─── Suspect Profiles ─────────────────────────────────────────────────────────
@app.get("/suspects")
def get_suspects(user: dict = Depends(get_current_user)):
    if cache["flagged"] is None:
        _do_analysis()
    flagged = cache["flagged"]
    suspects = []
    for sender_id, grp in flagged.groupby('sender_id'):
        flags_all = []
        for expl in grp['explanation']:
            if isinstance(expl, list):
                flags_all.extend(expl)
        suspects.append({
            "upi_id":          sender_id,
            "alias":           sender_id.split('@')[0],
            "risk_level":      grp['risk_level'].value_counts().index[0],
            "max_score":       round(float(grp['final_risk_score'].max()), 1),
            "txn_count":       len(grp),
            "total_amount":    round(float(grp['amount'].sum()), 2),
            "unique_receivers":int(grp['receiver_id'].nunique()),
            "top_flags":       list(set(flags_all))[:5],
            "last_seen":       _safe_ts(grp['timestamp'].max()),
        })
    suspects.sort(key=lambda x: x['max_score'], reverse=True)
    return {"suspects": suspects[:50], "count": len(suspects)}


# ─── Geo-Map Data (transaction city heatmap) ──────────────────────────────────
CITY_COORDS = {
    "Mumbai": [19.0760, 72.8777], "Delhi": [28.7041, 77.1025],
    "Bangalore": [12.9716, 77.5946], "Hyderabad": [17.3850, 78.4867],
    "Pune": [18.5204, 73.8567], "Chennai": [13.0827, 80.2707],
    "Kolkata": [22.5726, 88.3639], "Ahmedabad": [23.0225, 72.5714],
    "Jaipur": [26.9124, 75.7873], "Lucknow": [26.8467, 80.9462],
    "Surat": [21.1702, 72.8311], "Kanpur": [26.4499, 80.3319],
    "Nagpur": [21.1458, 79.0882], "Bhopal": [23.2599, 77.4126],
    "Patna": [25.5941, 85.1376], "Indore": [22.7196, 75.8577],
}

@app.get("/geo-data")
def geo_data(user: dict = Depends(get_current_user)):
    if cache["flagged"] is None:
        _do_analysis()
    flagged = cache["flagged"]
    all_df  = cache["all"]

    points = []
    if 'location' in flagged.columns:
        loc_counts = flagged.groupby('location').agg(
            fraud_count=('transaction_id', 'count'),
            total_amount=('amount', 'sum'),
            avg_risk=('final_risk_score', 'mean')
        ).reset_index()
        for _, r in loc_counts.iterrows():
            city = r['location']
            coords = CITY_COORDS.get(city)
            if coords:
                points.append({
                    "city": city,
                    "lat": coords[0], "lng": coords[1],
                    "fraud_count": int(r['fraud_count']),
                    "total_amount": round(float(r['total_amount']), 2),
                    "avg_risk": round(float(r['avg_risk']), 1),
                })
    return {"points": points, "total": len(points)}


# ─── Date-Filtered Graph Data ─────────────────────────────────────────────────
@app.get("/graph-data")
def graph_data(from_date: str = None, to_date: str = None):
    if cache["graph"] is None:
        _do_analysis()
    G   = cache["graph"]
    df  = cache["flagged"].copy()

    # Apply date filter if provided
    if from_date:
        try:
            df = df[df['timestamp'] >= pd.Timestamp(from_date)]
        except Exception:
            pass
    if to_date:
        try:
            df = df[df['timestamp'] <= pd.Timestamp(to_date + " 23:59:59")]
        except Exception:
            pass

    hi  = df[df['risk_level'].isin(['CRITICAL','HIGH'])]
    nodes_set = set(hi['sender_id']) | set(hi['receiver_id'])
    if len(nodes_set) < 5:
        top = df.head(30)
        nodes_set = set(top['sender_id']) | set(top['receiver_id'])
    sg  = G.subgraph(nodes_set)
    in_deg = dict(G.in_degree())
    nodes, links = [], []
    for n in sg.nodes():
        deg = in_deg.get(n, 0)
        nodes.append({"id": n, "label": n.split('@')[0], "isMule": deg >= 10, "val": max(1,deg), "in_degree": deg})
    for u, v, d in sg.edges(data=True):
        links.append({"source": u, "target": v, "amount": round(float(d.get('weight',0)),2), "count": int(d.get('count',1))})
    return {"nodes": nodes, "links": links}


# ─── Add Note to Case ─────────────────────────────────────────────────────────
@app.post("/cases/{case_id}/note")
def add_case_note(case_id: str, body: CaseUpdate, user: dict = Depends(get_current_user)):
    c = update_case(case_id, note=body.note)
    if not c:
        raise HTTPException(404, "Case not found.")
    return {"status": "updated", "case": c}


# ─── Broadcast alert when analysis completes ──────────────────────────────────
def _do_analysis_and_broadcast():
    stats = _do_analysis()
    # Fire-and-forget broadcast to all WS clients
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(ws_manager.broadcast({
                "type": "ANALYSIS_DONE",
                "stats": stats,
                "ts": datetime.now().isoformat()
            }))
    except Exception:
        pass
    return stats


# ─── Mount Frontend Static Files ─────────────────────────────────────────────
_frontend = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
app.mount("/", StaticFiles(directory=_frontend, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)

