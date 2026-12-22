import sqlite3
import os
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, List

BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "..", "data", "aegis.db"))
UPLOADS_DIR = os.path.normpath(os.path.join(BASE_DIR, "..", "..", "data", "uploads"))

# Ensure directories exist
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    try:
        c = conn.cursor()
        
        # Users table
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Sessions table
        c.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at DATETIME NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        # Uploads table
        c.execute('''
            CREATE TABLE IF NOT EXISTS uploads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        # Check if admin exists
        c.execute("SELECT id FROM users WHERE username = 'admin'")
        if not c.fetchone():
            salt = secrets.token_hex(16)
            pwd_hash = hashlib.pbkdf2_hmac('sha256', 'admin123'.encode('utf-8'), salt.encode('utf-8'), 100000).hex()
            c.execute(
                "INSERT INTO users (username, password_hash, salt, role) VALUES (?, ?, ?, ?)",
                ('admin', pwd_hash, salt, 'admin')
            )
            
        # Check if a default normal user exists
        c.execute("SELECT id FROM users WHERE username = 'officer'")
        if not c.fetchone():
            salt = secrets.token_hex(16)
            pwd_hash = hashlib.pbkdf2_hmac('sha256', 'officer123'.encode('utf-8'), salt.encode('utf-8'), 100000).hex()
            c.execute(
                "INSERT INTO users (username, password_hash, salt, role) VALUES (?, ?, ?, ?)",
                ('officer', pwd_hash, salt, 'user')
            )
            
        conn.commit()
    finally:
        conn.close()

def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000).hex()

def create_user(username: str, password: str, role: str = 'user') -> bool:
    conn = get_connection()
    try:
        c = conn.cursor()
        salt = secrets.token_hex(16)
        pwd_hash = hash_password(password, salt)
        c.execute(
            "INSERT INTO users (username, password_hash, salt, role) VALUES (?, ?, ?, ?)",
            (username, pwd_hash, salt, role)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def verify_user(username: str, password: str) -> Optional[Dict]:
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute("SELECT id, username, password_hash, salt, role FROM users WHERE username = ?", (username,))
        user = c.fetchone()
        if user and user['password_hash'] == hash_password(password, user['salt']):
            return dict(user)
        return None
    finally:
        conn.close()

def create_session(user_id: int) -> str:
    token = secrets.token_hex(32)
    expires = datetime.now() + timedelta(days=30)
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires.isoformat())
        )
        conn.commit()
        return token
    finally:
        conn.close()

def get_user_by_token(token: str) -> Optional[Dict]:
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            SELECT u.id, u.username, u.role, s.expires_at 
            FROM users u 
            JOIN sessions s ON u.id = s.user_id 
            WHERE s.token = ?
        ''', (token,))
        row = c.fetchone()
        if row:
            expires_at = datetime.fromisoformat(row['expires_at'])
            if expires_at > datetime.now():
                return dict(row)
            else:
                c.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
        return None
    finally:
        conn.close()

def logout_session(token: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
    finally:
        conn.close()

def log_upload(user_id: int, original_name: str, stored_name: str, file_type: str):
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute(
            "INSERT INTO uploads (user_id, original_filename, stored_filename, file_type) VALUES (?, ?, ?, ?)",
            (user_id, original_name, stored_name, file_type)
        )
        conn.commit()
    finally:
        conn.close()

def get_all_uploads() -> List[Dict]:
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            SELECT u.id, u.original_filename, u.stored_filename, u.file_type, u.uploaded_at, usr.username 
            FROM uploads u
            JOIN users usr ON u.user_id = usr.id
            ORDER BY u.uploaded_at DESC
        ''')
        rows = c.fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

# Run init on module load
init_db()
