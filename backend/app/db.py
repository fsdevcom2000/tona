"""Users and sessions (SQLite)."""
import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path

ROLES = ("admin", "editor", "listener")
SESSION_TTL = 30 * 24 * 3600
_SCRYPT = {"n": 2**14, "r": 8, "p": 5, "maxmem": 64 * 1024 * 1024}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password TEXT NOT NULL,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    must_change INTEGER NOT NULL DEFAULT 1,
    created INTEGER NOT NULL,
    last_login INTEGER,
    language TEXT,
    share_all INTEGER NOT NULL DEFAULT 0,
    record_bitrate INTEGER NOT NULL DEFAULT 96,
    record_format TEXT NOT NULL DEFAULT 'opus'
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS favorite_shares (
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    viewer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (owner_id, viewer_id)
);
CREATE TABLE IF NOT EXISTS hidden_sources (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    PRIMARY KEY (user_id, source_id)
);
CREATE TABLE IF NOT EXISTS recordings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    station_id TEXT NOT NULL,
    station_name TEXT NOT NULL,
    url TEXT NOT NULL,
    start_at INTEGER NOT NULL,
    duration INTEGER NOT NULL,
    bitrate INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',
    size INTEGER NOT NULL DEFAULT 0,
    length INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    ended INTEGER NOT NULL DEFAULT 0,
    repeat_days TEXT NOT NULL DEFAULT '',
    repeat_time TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT '',
    restricted INTEGER NOT NULL DEFAULT 0,
    format TEXT NOT NULL DEFAULT 'opus'
);
CREATE TABLE IF NOT EXISTS hidden_shares (
    viewer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (viewer_id, owner_id)
);
CREATE TABLE IF NOT EXISTS favorites (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    station_id TEXT NOT NULL,
    PRIMARY KEY (user_id, station_id)
);
"""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT).hex()
    return hmac.compare_digest(actual, digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _adopt_old_database(path: Path) -> None:
    """The file was named differently before the project was renamed."""
    old = next(path.parent.glob("*.db"), None)
    if path.exists() or not old:
        return
    for suffix in ("-wal", "-shm", ""):
        source = old.with_name(old.name + suffix)
        if source.exists():
            source.rename(path.with_name(path.name + suffix))


class Database:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        path = data_dir / "tona.db"
        _adopt_old_database(path)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(users)")]
        if "language" not in columns:  # database from an earlier version
            self.conn.execute("ALTER TABLE users ADD COLUMN language TEXT")
        if "share_all" not in columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN share_all INTEGER NOT NULL DEFAULT 0")
        if "record_bitrate" not in columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN record_bitrate INTEGER NOT NULL DEFAULT 96")
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(recordings)")]
        for name in ("repeat_days", "repeat_time", "timezone"):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE recordings ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        if "restricted" not in columns:
            self.conn.execute("ALTER TABLE recordings ADD COLUMN restricted INTEGER NOT NULL DEFAULT 0")
        if "format" not in columns:
            self.conn.execute("ALTER TABLE recordings ADD COLUMN format TEXT NOT NULL DEFAULT 'opus'")
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(users)")]
        if "record_format" not in columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN record_format TEXT NOT NULL DEFAULT 'opus'")

    def close(self) -> None:
        self.conn.close()

    def _one(self, sql: str, *args) -> dict | None:
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def has_users(self) -> bool:
        return self._one("SELECT 1 FROM users LIMIT 1") is not None

    def users(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM users ORDER BY username")]

    def user(self, user_id: int) -> dict | None:
        return self._one("SELECT * FROM users WHERE id = ?", user_id)

    def user_by_name(self, username: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE username = ?", username)

    def create_user(self, username: str, password_hash: str, role: str) -> dict:
        cursor = self.conn.execute(
            "INSERT INTO users (username, password, role, created) VALUES (?, ?, ?, ?)",
            (username, password_hash, role, int(time.time())),
        )
        return self.user(cursor.lastrowid)

    def update_user(self, user_id: int, **fields) -> None:
        allowed = {"password", "role", "active", "must_change", "last_login", "language", "record_bitrate", "record_format"}
        assert fields.keys() <= allowed
        columns = ", ".join(f"{name} = ?" for name in fields)
        self.conn.execute(f"UPDATE users SET {columns} WHERE id = ?", (*fields.values(), user_id))

    def delete_user(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def favorites(self, user_id: int) -> list[str]:
        rows = self.conn.execute("SELECT station_id FROM favorites WHERE user_id = ?", (user_id,))
        return [r["station_id"] for r in rows]

    def set_favorite(self, user_id: int, station_id: str, on: bool) -> None:
        sql = (
            "INSERT OR IGNORE INTO favorites (user_id, station_id) VALUES (?, ?)"
            if on else "DELETE FROM favorites WHERE user_id = ? AND station_id = ?"
        )
        self.conn.execute(sql, (user_id, station_id))

    def hidden_sources(self, user_id: int) -> set[str]:
        rows = self.conn.execute("SELECT source_id FROM hidden_sources WHERE user_id = ?", (user_id,))
        return {r["source_id"] for r in rows}

    def set_source_hidden(self, user_id: int, source_id: str, hidden: bool) -> None:
        sql = (
            "INSERT OR IGNORE INTO hidden_sources VALUES (?, ?)"
            if hidden else "DELETE FROM hidden_sources WHERE user_id = ? AND source_id = ?"
        )
        self.conn.execute(sql, (user_id, source_id))

    def shares(self, owner_id: int) -> dict:
        rows = self.conn.execute("SELECT viewer_id FROM favorite_shares WHERE owner_id = ?", (owner_id,))
        return {"everyone": bool(self.user(owner_id)["share_all"]), "users": [r["viewer_id"] for r in rows]}

    def set_shares(self, owner_id: int, everyone: bool, viewers: list[int]) -> None:
        self.conn.execute("UPDATE users SET share_all = ? WHERE id = ?", (int(everyone), owner_id))
        self.conn.execute("DELETE FROM favorite_shares WHERE owner_id = ?", (owner_id,))
        self.conn.executemany(
            "INSERT OR IGNORE INTO favorite_shares SELECT ?, id FROM users WHERE id = ? AND id != ?",
            [(owner_id, viewer, owner_id) for viewer in viewers],
        )
        if not everyone:  # whoever lost access sees the favorites again if they are shared anew
            self.conn.execute(
                "DELETE FROM hidden_shares WHERE owner_id = ? AND viewer_id NOT IN "
                "(SELECT viewer_id FROM favorite_shares WHERE owner_id = ?)",
                (owner_id, owner_id),
            )

    def hide_share(self, viewer_id: int, owner_id: int) -> None:
        self.conn.execute("INSERT OR IGNORE INTO hidden_shares VALUES (?, ?)", (viewer_id, owner_id))

    def unhide_share(self, viewer_id: int, owner_id: int) -> None:
        self.conn.execute("DELETE FROM hidden_shares WHERE viewer_id = ? AND owner_id = ?", (viewer_id, owner_id))

    def hidden_shares(self, viewer_id: int) -> set[int]:
        rows = self.conn.execute("SELECT owner_id FROM hidden_shares WHERE viewer_id = ?", (viewer_id,))
        return {r["owner_id"] for r in rows}

    def clear_favorites(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM favorites WHERE user_id = ?", (user_id,))

    def shared_with(self, viewer_id: int) -> list[dict]:
        """Active users whose favorites this user may see."""
        rows = self.conn.execute(
            "SELECT id, username FROM users u WHERE u.id != ? AND u.active = 1 AND (u.share_all = 1 OR EXISTS "
            "(SELECT 1 FROM favorite_shares s WHERE s.owner_id = u.id AND s.viewer_id = ?)) ORDER BY username",
            (viewer_id, viewer_id),
        )
        return [dict(r) for r in rows]

    def recordings(self, user_id: int | None = None, status: str | None = None) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM recordings WHERE (?1 IS NULL OR user_id = ?1) AND (?2 IS NULL OR status = ?2) "
            "ORDER BY start_at DESC, id DESC",
            (user_id, status),
        )
        return [dict(r) for r in rows]

    def recording(self, recording_id: int) -> dict | None:
        return self._one("SELECT * FROM recordings WHERE id = ?", recording_id)

    def create_recording(self, user_id, station_id, name, url, start_at, duration, bitrate,
                         repeat_days="", repeat_time="", timezone="", restricted=False, format="opus") -> int:
        return self.conn.execute(
            "INSERT INTO recordings (user_id, station_id, station_name, url, start_at, duration, bitrate, "
            "repeat_days, repeat_time, timezone, restricted, format) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, station_id, name, url, start_at, duration, bitrate, repeat_days, repeat_time, timezone,
             int(restricted), format),
        ).lastrowid

    def update_recording(self, recording_id: int, **fields) -> None:
        assert fields.keys() <= {"status", "size", "length", "error", "ended", "repeat_days"}
        columns = ", ".join(f"{name} = ?" for name in fields)
        self.conn.execute(f"UPDATE recordings SET {columns} WHERE id = ?", (*fields.values(), recording_id))

    def delete_recording(self, recording_id: int) -> None:
        self.conn.execute("DELETE FROM recordings WHERE id = ?", (recording_id,))

    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        self.conn.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
        self.conn.execute(
            "INSERT INTO sessions VALUES (?, ?, ?)", (_token_hash(token), user_id, int(time.time()) + SESSION_TTL)
        )
        return token

    def session_user(self, token: str) -> dict | None:
        return self._one(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token = ? AND s.expires > ? AND u.active = 1",
            _token_hash(token), int(time.time()),
        )

    def extend_session(self, token: str) -> None:
        self.conn.execute(
            "UPDATE sessions SET expires = ? WHERE token = ?", (int(time.time()) + SESSION_TTL, _token_hash(token))
        )

    def delete_session(self, token: str) -> None:
        self.conn.execute("DELETE FROM sessions WHERE token = ?", (_token_hash(token),))

    def delete_user_sessions(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
