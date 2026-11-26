import time
import subprocess
from contextlib import closing
from datetime import datetime
import requests
import db

BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"  # BotFather থেকে পাওয়া টোকেন বসান
ADMIN_ID = 123456789                   # আপনার নিজের Telegram Chat ID বসান
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"


def send_msg(chat_id, text):
    try:
        requests.post(
            f"{API_URL}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10
        )
    except Exception:
        pass


def deauth_user(user_id):
    with closing(db.get_conn()) as conn:
        macs = conn.execute(
            "SELECT mac FROM devices WHERE user_id = ?", (user_id,)
        ).fetchall()

    for row in macs:
        if not row["mac"]:
            continue
        try:
            subprocess.run(
                ["ndsctl", "deauth", row["mac"]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5
            )
        except (FileNotFoundError, subprocess.SubprocessError):
            pass


def handle_command(chat_id, text):
    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    if cmd == "/add" and len(parts) == 3:
        uid, pwd = parts[1], parts[2]
        today = datetime.now().strftime("%Y-%m-%d")
        with closing(db.get_conn()) as conn:
            with conn:
                conn.execute(
                    """INSERT OR REPLACE INTO customers
                       (user_id, password, status, created_at)
                       VALUES (?, ?, 'ON', ?)""",
                    (uid, pwd, today)
                )
        send_msg(chat_id, f"কাস্টমার '{uid}' সেভ করা হয়েছে (Status: ON)।")

    elif cmd == "/on" and len(parts) == 2:
        uid = parts[1]
        with closing(db.get_conn()) as conn:
            with conn:
                cur = conn.execute(
                    "UPDATE customers SET status = 'ON' WHERE user_id = ?", (uid,)
                )
        if cur.rowcount == 0:
            send_msg(chat_id, f"'{uid}' নামে কোনো কাস্টমার পাওয়া যায়নি।")
        else:
            send_msg(chat_id, f"'{uid}'-এর ইন্টারনেট চালু (ON) করা হয়েছে।")

    elif cmd == "/off" and len(parts) == 2:
        uid = parts[1]
        with closing(db.get_conn()) as conn:
            with conn:
                cur = conn.execute(
                    "UPDATE customers SET status = 'OFF' WHERE user_id = ?", (uid,)
                )
        if cur.rowcount == 0:
            send_msg(chat_id, f"'{uid}' নামে কোনো কাস্টমার পাওয়া যায়নি।")
        else:
            deauth_user(uid)
            send_msg(chat_id, f"'{uid}'-এর ইন্টারনেট বন্ধ (OFF) এবং সব ডিভাইস ডিসকানেক্ট করা হয়েছে।")

    elif cmd == "/list":
        with closing(db.get_conn()) as conn:
            rows = conn.execute(
                "SELECT user_id, status FROM customers ORDER BY user_id"
            ).fetchall()
        if not rows:
            send_msg(chat_id, "কোনো কাস্টমার নেই।")
            return
        lines = ["কাস্টমার তালিকা:"] + [f"- {r['user_id']} [{r['status']}]" for r in rows]
        send_msg(chat_id, "\n".join(lines))

    elif cmd == "/report":
        month = parts[1] if len(parts) == 2 else datetime.now().strftime("%Y-%m")
        with closing(db.get_conn()) as conn:
            rows = conn.execute("""
                SELECT c.user_id, c.status, COUNT(d.token) AS dev_count
                FROM customers c
                LEFT JOIN devices d
                  ON c.user_id = d.user_id AND d.last_active_date LIKE ?
                GROUP BY c.user_id
                ORDER BY c.user_id
            """, (f"{month}%",)).fetchall()
        if not rows:
            send_msg(chat_id, "কোনো কাস্টমার পাওয়া যায়নি।")
            return
        lines = [f"মাসিক রিপোর্ট ({month}):"]
        for r in rows:
            lines.append(f"- {r['user_id']} [{r['status']}]: {r['dev_count']} টি ডিভাইস")
        send_msg(chat_id, "\n".join(lines))

    else:
        send_msg(
            chat_id,
            "কমান্ডসমূহ:\n"
            "/add <user> <pass>\n"
            "/on <user>\n"
            "/off <user>\n"
            "/list\n"
            "/report [YYYY-MM]"
        )


def main():
    db.init_db()
    offset = 0
    while True:
        try:
            res = requests.get(
                f"{API_URL}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=35
            ).json()
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message", {})
                if msg.get("chat", {}).get("id") == ADMIN_ID and "text" in msg:
                    handle_command(ADMIN_ID, msg["text"])
        except Exception:
            time.sleep(5)


if __name__ == "__main__":
    main()