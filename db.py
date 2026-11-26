import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta

DB_PATH = "/root/wifi_billing/billing.db"


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    with closing(get_conn()) as conn:
        with conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS customers (
                    user_id TEXT PRIMARY KEY,
                    password TEXT NOT NULL,
                    status TEXT DEFAULT 'ON',
                    created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS devices (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    mac TEXT NOT NULL,
                    user_agent TEXT,
                    last_active_date TEXT,
                    created_at TEXT,
                    FOREIGN KEY (user_id) REFERENCES customers(user_id)
                );
                CREATE TABLE IF NOT EXISTS guests (
                    token TEXT PRIMARY KEY,
                    mac TEXT NOT NULL,
                    start_date TEXT,
                    expiry_date TEXT
                );
            """)


def check_customer_token(token, current_mac):
    if not token:
        return None
    today = datetime.now().strftime("%Y-%m-%d")
    with closing(get_conn()) as conn:
        with conn:
            row = conn.execute("""
                SELECT d.token, d.user_id, d.mac, d.last_active_date, c.status
                FROM devices d
                JOIN customers c ON d.user_id = c.user_id
                WHERE d.token = ?
            """, (token,)).fetchone()

            if not row:
                return None

            if current_mac and (row["mac"] != current_mac or row["last_active_date"] != today):
                conn.execute(
                    "UPDATE devices SET mac = ?, last_active_date = ? WHERE token = ?",
                    (current_mac, today, token)
                )
            return dict(row)


def login_customer(user_id, password, mac, user_agent):
    today = datetime.now().strftime("%Y-%m-%d")
    with closing(get_conn()) as conn:
        with conn:
            cust = conn.execute(
                "SELECT * FROM customers WHERE user_id = ? AND password = ?",
                (user_id, password)
            ).fetchone()

            if not cust:
                return None, "ভুল ইউজার আইডি বা পাসওয়ার্ড!"
            if cust["status"] != "ON":
                return None, "আপনার ইন্টারনেট সংযোগটি বর্তমানে বন্ধ (OFF) আছে।"

            existing = conn.execute(
                "SELECT token FROM devices WHERE user_id = ? AND mac = ?",
                (user_id, mac)
            ).fetchone()

            if existing:
                token = existing["token"]
                conn.execute(
                    "UPDATE devices SET last_active_date = ?, user_agent = ? WHERE token = ?",
                    (today, user_agent, token)
                )
            else:
                token = str(uuid.uuid4())
                conn.execute(
                    """INSERT INTO devices
                       (token, user_id, mac, user_agent, last_active_date, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (token, user_id, mac, user_agent, today, today)
                )
            return token, "OK"


def check_or_create_guest(token, mac, create=False):
    now = datetime.now()
    with closing(get_conn()) as conn:
        with conn:
            row = conn.execute(
                "SELECT * FROM guests WHERE (token = ? AND token != '') OR (mac = ? AND mac != '')",
                (token or "", mac or "")
            ).fetchone()

            if row:
                expiry = datetime.strptime(row["expiry_date"], "%Y-%m-%d %H:%M:%S")
                if now <= expiry:
                    return row["token"], True, "OK"
                return row["token"], False, "আপনার ৭ দিনের ফ্রি গেস্ট ট্রায়াল শেষ হয়ে গেছে।"

            if not create:
                return None, False, None

            new_token = str(uuid.uuid4())
            start_str = now.strftime("%Y-%m-%d %H:%M:%S")
            expiry_str = (now + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO guests (token, mac, start_date, expiry_date) VALUES (?, ?, ?, ?)",
                (new_token, mac or "", start_str, expiry_str)
            )
            return new_token, True, "OK"


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")