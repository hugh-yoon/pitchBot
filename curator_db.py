"""
SQLite-backed curator/blog database.

Schema is intentionally simple: one row per curator, with a comma-separated
genre tag list (fine at this scale -- hundreds of curators, not millions).
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent / "curators.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS curators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    platform TEXT NOT NULL,              -- 'playlist', 'blog', 'youtube', etc.
    genres TEXT NOT NULL,                -- comma-separated, e.g. "lofi,chillhop"
    contact TEXT,                        -- email or submission URL
    method TEXT,                         -- 'email', 'submithub', 'groover', 'form'
    spotify_playlist_id TEXT,            -- optional, if platform == 'playlist'
    follower_count INTEGER,              -- almost always NULL -- Spotify's API doesn't reliably expose this
    track_count INTEGER,                 -- rough free proxy for playlist size/activity
    search_rank INTEGER,                 -- position in Spotify search results when found, if any
    accepts_cold_pitches INTEGER DEFAULT 1,  -- 0 if they've said "no unsolicited"
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outreach_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    curator_id INTEGER NOT NULL,
    track_name TEXT,
    status TEXT NOT NULL,                -- 'pitched', 'replied', 'added', 'declined'
    notes TEXT,
    logged_at TEXT NOT NULL,
    FOREIGN KEY (curator_id) REFERENCES curators(id)
);
"""

# Columns added after the initial release -- applied via ALTER TABLE for
# anyone with an existing curators.db, since CREATE TABLE IF NOT EXISTS
# won't add columns to a table that already exists.
_MIGRATIONS = [
    "ALTER TABLE curators ADD COLUMN track_count INTEGER",
    "ALTER TABLE curators ADD COLUMN search_rank INTEGER",
]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    for migration in _MIGRATIONS:
        try:
            conn.execute(migration)
            conn.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
    return conn


def add_curator(name: str, platform: str, genres: list, contact: str = None,
                 method: str = None, spotify_playlist_id: str = None,
                 follower_count: int = None, track_count: int = None,
                 search_rank: int = None, accepts_cold_pitches: bool = True,
                 notes: str = None) -> int:
    conn = get_connection()
    cur = conn.execute(
        """INSERT INTO curators
           (name, platform, genres, contact, method, spotify_playlist_id,
            follower_count, track_count, search_rank, accepts_cold_pitches, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, platform, ",".join(genres), contact, method, spotify_playlist_id,
         follower_count, track_count, search_rank, int(accepts_cold_pitches), notes,
         datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    curator_id = cur.lastrowid
    conn.close()
    return curator_id


def list_curators(genre_filter: str = None) -> list:
    conn = get_connection()
    if genre_filter:
        rows = conn.execute(
            "SELECT * FROM curators WHERE genres LIKE ?", (f"%{genre_filter}%",)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM curators").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def log_outreach(curator_id: int, status: str, track_name: str = None, notes: str = None) -> int:
    valid_statuses = {"pitched", "replied", "added", "declined"}
    if status not in valid_statuses:
        raise ValueError(f"status must be one of {valid_statuses}")

    conn = get_connection()
    cur = conn.execute(
        """INSERT INTO outreach_log (curator_id, track_name, status, notes, logged_at)
           VALUES (?, ?, ?, ?, ?)""",
        (curator_id, track_name, status, notes, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    log_id = cur.lastrowid
    conn.close()
    return log_id


def get_outreach_history(curator_id: int) -> list:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM outreach_log WHERE curator_id = ? ORDER BY logged_at", (curator_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def already_pitched_recently(curator_id: int, within_days: int = 30) -> bool:
    """Check whether we've pitched this curator in the last N days, to avoid re-pitching."""
    history = get_outreach_history(curator_id)
    if not history:
        return False
    cutoff = datetime.now(timezone.utc).timestamp() - within_days * 86400
    for entry in history:
        if entry["status"] == "pitched":
            logged = datetime.fromisoformat(entry["logged_at"]).timestamp()
            if logged > cutoff:
                return True
    return False
