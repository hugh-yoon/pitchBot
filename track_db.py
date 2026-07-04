"""
Local storage for your own tracks -- caches audio analysis results and lets
you assign genre tags once, so `match` doesn't require retyping genres and
re-running librosa every time. Lives in the same SQLite file as the curator
database.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent / "curators.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    file_path TEXT,
    genres TEXT,              -- comma-separated, user-assigned (Spotify no longer provides this)
    tempo_bpm REAL,
    key TEXT,
    energy REAL,
    danceability_proxy REAL,
    brightness REAL,
    mood_tags TEXT,           -- comma-separated, derived from audio_features
    duration_sec REAL,
    updated_at TEXT NOT NULL
);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def save_track(name: str, file_path: str = None, genres: list = None, features: dict = None) -> int:
    """
    Upsert a track record by name. Any argument left as None keeps the
    existing stored value (if any) rather than overwriting it -- so you can
    call this once from `analyze --save` to cache features, and again later
    from `tag-track` to add genres, without losing data either time.
    """
    conn = get_connection()
    row = conn.execute("SELECT * FROM tracks WHERE name = ?", (name,)).fetchone()
    existing = dict(row) if row else {}
    features = features or {}

    merged = {
        "file_path": file_path if file_path is not None else existing.get("file_path"),
        "genres": ",".join(genres) if genres is not None else existing.get("genres"),
        "tempo_bpm": features.get("tempo_bpm", existing.get("tempo_bpm")),
        "key": features.get("key", existing.get("key")),
        "energy": features.get("energy", existing.get("energy")),
        "danceability_proxy": features.get("danceability_proxy", existing.get("danceability_proxy")),
        "brightness": features.get("brightness", existing.get("brightness")),
        "mood_tags": ",".join(features["mood_tags"]) if "mood_tags" in features else existing.get("mood_tags"),
        "duration_sec": features.get("duration_sec", existing.get("duration_sec")),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    if row:
        conn.execute(
            """UPDATE tracks SET file_path=?, genres=?, tempo_bpm=?, key=?, energy=?,
               danceability_proxy=?, brightness=?, mood_tags=?, duration_sec=?, updated_at=?
               WHERE name=?""",
            (*merged.values(), name),
        )
        track_id = row["id"]
    else:
        conn.execute(
            """INSERT INTO tracks (name, file_path, genres, tempo_bpm, key, energy,
               danceability_proxy, brightness, mood_tags, duration_sec, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (name, *merged.values()),
        )
        track_id = conn.execute("SELECT id FROM tracks WHERE name = ?", (name,)).fetchone()["id"]

    conn.commit()
    conn.close()
    return track_id


def get_track(name: str) -> dict:
    conn = get_connection()
    row = conn.execute("SELECT * FROM tracks WHERE name = ?", (name,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_tracks() -> list:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM tracks").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_track_genres(name: str) -> list:
    t = get_track(name)
    if not t or not t.get("genres"):
        return []
    return [g.strip() for g in t["genres"].split(",") if g.strip()]


def get_track_mood_tags(name: str) -> list:
    t = get_track(name)
    if not t or not t.get("mood_tags"):
        return []
    return [m.strip() for m in t["mood_tags"].split(",") if m.strip()]
