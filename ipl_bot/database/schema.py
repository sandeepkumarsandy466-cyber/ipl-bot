import sqlite3
from config import DB_PATH


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize_db() -> None:
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS matches (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                match_number    INTEGER NOT NULL UNIQUE,
                team1           TEXT NOT NULL,
                team2           TEXT NOT NULL,
                match_time      TEXT NOT NULL,
                venue           TEXT,
                winner          TEXT,
                result_declared INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS polls (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id         INTEGER NOT NULL REFERENCES matches(id),
                telegram_poll_id TEXT NOT NULL UNIQUE,
                message_id       INTEGER NOT NULL,
                chat_id          INTEGER NOT NULL,
                created_at       TEXT NOT NULL,
                closed_at        TEXT,
                status           TEXT DEFAULT 'open'
            );

            CREATE TABLE IF NOT EXISTS votes (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id         INTEGER NOT NULL REFERENCES matches(id),
                telegram_user_id INTEGER NOT NULL,
                username         TEXT,
                first_name       TEXT,
                voted_for        TEXT NOT NULL,
                voted_at         TEXT NOT NULL,
                UNIQUE(match_id, telegram_user_id)
            );

            CREATE TABLE IF NOT EXISTS known_users (
                telegram_user_id INTEGER PRIMARY KEY,
                username         TEXT,
                first_name       TEXT,
                last_seen        TEXT NOT NULL,
                first_seen       TEXT
            );

            CREATE TABLE IF NOT EXISTS points_ledger (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id         INTEGER NOT NULL REFERENCES matches(id),
                telegram_user_id INTEGER NOT NULL,
                event_type       TEXT NOT NULL,
                points           INTEGER NOT NULL,
                description      TEXT,
                created_at       TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_votes_match ON votes(match_id);
            CREATE INDEX IF NOT EXISTS idx_votes_user  ON votes(telegram_user_id);
            CREATE INDEX IF NOT EXISTS idx_ledger_user ON points_ledger(telegram_user_id);
            CREATE INDEX IF NOT EXISTS idx_ledger_match ON points_ledger(match_id);
        """)

        # Migration: add first_seen column if DB was created before this change
        try:
            conn.execute("ALTER TABLE known_users ADD COLUMN first_seen TEXT")
        except Exception:
            pass  # Column already exists
        # Always backfill any rows where first_seen is still NULL
        conn.execute("UPDATE known_users SET first_seen = last_seen WHERE first_seen IS NULL")
        conn.commit()
