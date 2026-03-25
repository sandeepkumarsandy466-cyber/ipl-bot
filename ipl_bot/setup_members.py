"""
Run this ONCE before starting the bot to pre-register all group members.
This ensures everyone is eligible for missed-vote penalties from match 1.

Fill in the MEMBERS list below with each person's Telegram user ID and name.
To find someone's user ID: have them send /chatid in the group while bot is running.
"""

import sqlite3
from datetime import datetime, timezone
from config import DB_PATH

# ── Fill this list with all group members ────────────────────────────────────
MEMBERS = [
    # (telegram_user_id, first_name, username_or_None)
    # Example rows — replace with your actual group members:
    # (123456789, "Rahul",  "rahul_ipl"),
    # (987654321, "Priya",  None),
]
# ─────────────────────────────────────────────────────────────────────────────


def register_members():
    if not MEMBERS:
        print("No members defined. Fill in the MEMBERS list in this file first.")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    now = datetime.now(timezone.utc).isoformat()

    for user_id, first_name, username in MEMBERS:
        conn.execute(
            """INSERT INTO known_users (telegram_user_id, username, first_name, last_seen, first_seen)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(telegram_user_id) DO UPDATE SET
                   username   = excluded.username,
                   first_name = excluded.first_name,
                   last_seen  = excluded.last_seen""",
            (user_id, username, first_name, now, now),
        )
        display = f"@{username}" if username else first_name
        print(f"  Registered: {display} (ID: {user_id})")

    conn.commit()
    conn.close()
    print(f"\nDone. {len(MEMBERS)} member(s) registered.")


if __name__ == "__main__":
    register_members()
