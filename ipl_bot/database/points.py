from datetime import datetime, timezone
from typing import Optional
import sqlite3


def upsert_known_user(
    conn: sqlite3.Connection, user_id: int, username: Optional[str], first_name: str
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO known_users (telegram_user_id, username, first_name, last_seen, first_seen)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(telegram_user_id) DO UPDATE SET
               username = excluded.username,
               first_name = excluded.first_name,
               last_seen = excluded.last_seen""",
        (user_id, username, first_name, now, now),
    )
    conn.commit()


def record_vote(
    conn: sqlite3.Connection,
    match_id: int,
    user_id: int,
    username: Optional[str],
    first_name: str,
    voted_for: str,
) -> bool:
    """Insert vote. Returns True if recorded, False if already exists (first vote locked)."""
    try:
        conn.execute(
            """INSERT INTO votes
               (match_id, telegram_user_id, username, first_name, voted_for, voted_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (match_id, user_id, username, first_name, voted_for,
             datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False  # UNIQUE constraint - vote already exists


def get_votes_for_match(conn: sqlite3.Connection, match_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM votes WHERE match_id = ? ORDER BY voted_at",
        (match_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_all_known_users(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM known_users").fetchall()
    return [dict(r) for r in rows]


def get_known_users_before(conn: sqlite3.Connection, before_time: str) -> list[dict]:
    """Users who first registered before the poll was created — eligible for missed-vote penalty."""
    rows = conn.execute(
        "SELECT * FROM known_users WHERE first_seen <= ?", (before_time,)
    ).fetchall()
    return [dict(r) for r in rows]


def append_ledger_entry(
    conn: sqlite3.Connection,
    match_id: int,
    user_id: int,
    event_type: str,
    points: int,
    description: str,
) -> None:
    conn.execute(
        """INSERT INTO points_ledger
           (match_id, telegram_user_id, event_type, points, description, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (match_id, user_id, event_type, points, description,
         datetime.now(timezone.utc).isoformat()),
    )


def get_user_total_points(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(points), 0) AS total FROM points_ledger WHERE telegram_user_id = ?",
        (user_id,)
    ).fetchone()
    return row["total"]


def get_leaderboard(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("""
        SELECT ku.telegram_user_id, ku.username, ku.first_name,
               COALESCE(SUM(pl.points), 0) AS total_points
        FROM known_users ku
        LEFT JOIN points_ledger pl ON pl.telegram_user_id = ku.telegram_user_id
        GROUP BY ku.telegram_user_id
        ORDER BY total_points DESC
    """).fetchall()
    return [dict(r) for r in rows]


def get_user_vote_history(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Per-match history for a user.
    - Declared results come from the ledger (includes correct, wrong AND missed votes).
    - Matches voted on but result not yet declared come from the votes table."""

    # Declared matches — pull from ledger so missed votes appear too
    declared = conn.execute("""
        SELECT m.match_number, m.team1, m.team2, m.winner,
               pl.points, pl.event_type, v.voted_for
        FROM points_ledger pl
        JOIN matches m ON m.id = pl.match_id
        LEFT JOIN votes v ON v.match_id    = pl.match_id
                         AND v.telegram_user_id = pl.telegram_user_id
        WHERE pl.telegram_user_id = ?
        ORDER BY m.match_time
    """, (user_id,)).fetchall()

    # Pending — voted but result not declared yet
    pending = conn.execute("""
        SELECT m.match_number, m.team1, m.team2, m.winner,
               NULL AS points, 'pending' AS event_type, v.voted_for
        FROM votes v
        JOIN matches m ON m.id = v.match_id
        WHERE v.telegram_user_id = ?
          AND NOT EXISTS (
              SELECT 1 FROM points_ledger pl
              WHERE pl.match_id          = v.match_id
                AND pl.telegram_user_id  = ?
          )
        ORDER BY m.match_time
    """, (user_id, user_id)).fetchall()

    return [dict(r) for r in declared] + [dict(r) for r in pending]


def get_ledger_in_range(
    conn: sqlite3.Connection, start: str, end: str
) -> list[dict]:
    rows = conn.execute("""
        SELECT pl.*, ku.username, ku.first_name, m.match_number, m.team1, m.team2, m.winner
        FROM points_ledger pl
        JOIN known_users ku ON ku.telegram_user_id = pl.telegram_user_id
        JOIN matches m ON m.id = pl.match_id
        WHERE pl.created_at >= ? AND pl.created_at < ?
        ORDER BY pl.match_id, pl.points DESC
    """, (start, end)).fetchall()
    return [dict(r) for r in rows]


def points_already_calculated(conn: sqlite3.Connection, match_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM points_ledger WHERE match_id = ? LIMIT 1", (match_id,)
    ).fetchone()
    return row is not None
