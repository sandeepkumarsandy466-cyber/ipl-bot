from datetime import datetime, timezone
from typing import Optional
import sqlite3


def _utc_str() -> str:
    """Current UTC time as 'YYYY-MM-DDTHH:MM:SS' — no timezone suffix, consistent with match_time format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def create_poll_record(
    conn: sqlite3.Connection,
    match_id: int,
    telegram_poll_id: str,
    message_id: int,
    chat_id: int,
) -> None:
    conn.execute(
        """INSERT OR IGNORE INTO polls
           (match_id, telegram_poll_id, message_id, chat_id, created_at, status)
           VALUES (?, ?, ?, ?, ?, 'open')""",
        (match_id, telegram_poll_id, message_id, chat_id, _utc_str()),
    )
    conn.commit()


def get_open_poll_for_match(conn: sqlite3.Connection, match_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM polls WHERE match_id = ? AND status = 'open'", (match_id,)
    ).fetchone()
    return dict(row) if row else None


def get_poll_by_telegram_id(conn: sqlite3.Connection, telegram_poll_id: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM polls WHERE telegram_poll_id = ?", (telegram_poll_id,)
    ).fetchone()
    return dict(row) if row else None


def mark_poll_closed(conn: sqlite3.Connection, poll_id: int) -> None:
    conn.execute(
        "UPDATE polls SET status = 'closed', closed_at = ? WHERE id = ?",
        (_utc_str(), poll_id),
    )
    conn.commit()


def mark_poll_processed(conn: sqlite3.Connection, poll_id: int) -> None:
    conn.execute(
        "UPDATE polls SET status = 'processed' WHERE id = ?", (poll_id,)
    )
    conn.commit()


def poll_exists_for_match(conn: sqlite3.Connection, match_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM polls WHERE match_id = ?", (match_id,)
    ).fetchone()
    return row is not None
