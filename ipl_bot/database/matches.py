from datetime import datetime, timezone, timedelta
from typing import Optional
import sqlite3
import config


def _utc_str(dt: datetime) -> str:
    """Format a UTC datetime as 'YYYY-MM-DDTHH:MM:SS' for consistent SQLite text comparison."""
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def get_all_future_matches(conn: sqlite3.Connection) -> list[dict]:
    now = _utc_str(datetime.now(timezone.utc))
    rows = conn.execute(
        "SELECT * FROM matches WHERE match_time > ? ORDER BY match_time",
        (now,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_matches_needing_poll_open(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Matches whose poll-open window has arrived but poll not yet created.
    Also guards that the close window has NOT yet passed — prevents creating a poll
    that would be immediately closed on the next tick."""
    open_mins = config.POLL_OPEN_BEFORE_MINS
    close_mins = config.POLL_CLOSE_BEFORE_MINS
    now_str = _utc_str(now)
    rows = conn.execute(f"""
        SELECT m.* FROM matches m
        LEFT JOIN polls p ON p.match_id = m.id
        WHERE p.id IS NULL
          AND m.match_time > ?
          AND datetime(m.match_time, '-{open_mins} minutes') <= ?
          AND datetime(m.match_time, '-{close_mins} minutes') > ?
        ORDER BY m.match_time
    """, (now_str, now_str, now_str)).fetchall()
    return [dict(r) for r in rows]


def get_matches_needing_poll_close(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Matches with open poll whose close window has arrived.
    Guard: poll must be open for at least 3 minutes (uses julianday to avoid
    SQLite text-format comparison bugs with timezone-suffixed timestamps)."""
    close_mins = config.POLL_CLOSE_BEFORE_MINS
    now_str = _utc_str(now)
    rows = conn.execute(f"""
        SELECT m.*, p.id AS poll_pk, p.telegram_poll_id, p.message_id, p.chat_id
        FROM matches m
        JOIN polls p ON p.match_id = m.id
        WHERE p.status = 'open'
          AND datetime(m.match_time, '-{close_mins} minutes') <= ?
          AND (julianday(?) - julianday(p.created_at)) * 1440.0 >= 3.0
        ORDER BY m.match_time
    """, (now_str, now_str)).fetchall()
    return [dict(r) for r in rows]


def get_match_by_id(conn: sqlite3.Connection, match_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    return dict(row) if row else None


def get_match_by_number(conn: sqlite3.Connection, match_number: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM matches WHERE match_number = ?", (match_number,)
    ).fetchone()
    return dict(row) if row else None


def set_match_winner(conn: sqlite3.Connection, match_id: int, winner: str) -> None:
    conn.execute(
        "UPDATE matches SET winner = ? WHERE id = ?", (winner, match_id)
    )
    conn.commit()


def mark_result_declared(conn: sqlite3.Connection, match_id: int) -> None:
    conn.execute(
        "UPDATE matches SET result_declared = 1 WHERE id = ?", (match_id,)
    )
    conn.commit()


def get_upcoming_matches(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    now = _utc_str(datetime.now(timezone.utc))
    rows = conn.execute(
        "SELECT * FROM matches WHERE match_time > ? ORDER BY match_time LIMIT ?",
        (now, limit)
    ).fetchall()
    return [dict(r) for r in rows]


def get_matches_in_range(conn: sqlite3.Connection, start: str, end: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM matches WHERE match_time >= ? AND match_time < ? ORDER BY match_time",
        (start, end)
    ).fetchall()
    return [dict(r) for r in rows]
