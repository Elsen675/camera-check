"""SQLite event log and media folder helpers."""

from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    kind        TEXT    NOT NULL,          -- 'detection' (new object) | 'rule' (rule fired)
    track_id    INTEGER,
    class_name  TEXT,
    label       TEXT,
    confidence  REAL,
    zone        TEXT,
    rule        TEXT,
    actions     TEXT,                      -- JSON list
    thumbnail   TEXT,                      -- paths relative to the data dir
    snapshot    TEXT,
    clip        TEXT,
    source      TEXT
);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS ix_events_class ON events(class_name);
"""

MEDIA_DIRS = {"snapshots": "snapshots", "clips": "clips", "thumbs": "thumbs"}
MEDIA_EXT = {"snapshots": {".jpg", ".jpeg", ".png"}, "clips": {".mp4", ".webm", ".avi"}}
_UPDATABLE = {"thumbnail", "snapshot", "clip", "actions"}


class Storage:
    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        for sub in MEDIA_DIRS.values():
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "events.db"
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def media_dir(self, kind: str) -> Path:
        return self.data_dir / MEDIA_DIRS[kind]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- events ------------------------------------------------------------
    def add_event(self, *, kind: str, ts: float | None = None, track_id: int | None = None,
                  class_name: str | None = None, label: str | None = None, confidence: float | None = None,
                  zone: str | None = None, rule: str | None = None, actions: list[str] | None = None,
                  thumbnail: str | None = None, snapshot: str | None = None, clip: str | None = None,
                  source: str | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO events (ts, kind, track_id, class_name, label, confidence, zone, rule, actions,"
                " thumbnail, snapshot, clip, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ts if ts is not None else time.time(), kind, track_id, class_name, label,
                 None if confidence is None else round(float(confidence), 4), zone, rule,
                 json.dumps(actions or [], ensure_ascii=False), thumbnail, snapshot, clip, source),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def update_event(self, event_id: int, **fields: Any) -> None:
        bad = set(fields) - _UPDATABLE
        if bad:
            raise ValueError(f"cannot update {bad}")
        if not fields:
            return
        if "actions" in fields and not isinstance(fields["actions"], str):
            fields["actions"] = json.dumps(fields["actions"], ensure_ascii=False)
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._lock:
            self._conn.execute(f"UPDATE events SET {sets} WHERE id = ?", (*fields.values(), event_id))
            self._conn.commit()

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["actions"] = json.loads(d.get("actions") or "[]")
        except ValueError:
            d["actions"] = []
        d["time"] = dt.datetime.fromtimestamp(d["ts"]).strftime("%Y-%m-%d %H:%M:%S")
        return d

    def get_event(self, event_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row(row) if row else None

    def list_events(self, *, class_name: str | None = None, date: str | dt.date | None = None,
                    kind: str | None = None, rule: str | None = None, limit: int = 50,
                    offset: int = 0) -> list[dict[str, Any]]:
        where, args = self._filters(class_name, date, kind, rule)
        sql = f"SELECT * FROM events{where} ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, (*args, max(1, min(limit, 1000)), max(0, offset))).fetchall()
        return [self._row(r) for r in rows]

    def count_events(self, *, class_name: str | None = None, date: str | dt.date | None = None,
                     kind: str | None = None, rule: str | None = None) -> int:
        where, args = self._filters(class_name, date, kind, rule)
        with self._lock:
            return int(self._conn.execute(f"SELECT COUNT(*) FROM events{where}", args).fetchone()[0])

    @staticmethod
    def _filters(class_name, date, kind, rule) -> tuple[str, list[Any]]:
        clauses, args = [], []
        if class_name:
            clauses.append("class_name = ?")
            args.append(class_name)
        if kind:
            clauses.append("kind = ?")
            args.append(kind)
        if rule:
            clauses.append("rule = ?")
            args.append(rule)
        if date:
            day = date if isinstance(date, dt.date) else dt.date.fromisoformat(str(date))
            start = dt.datetime.combine(day, dt.time()).timestamp()
            end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time()).timestamp()
            clauses.append("ts >= ? AND ts < ?")
            args += [start, end]
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", args

    def class_counts(self, since_ts: float | None = None) -> dict[str, int]:
        sql = "SELECT class_name, COUNT(*) FROM events WHERE kind = 'detection'"
        args: list[Any] = []
        if since_ts is not None:
            sql += " AND ts >= ?"
            args.append(since_ts)
        sql += " GROUP BY class_name"
        with self._lock:
            return {r[0]: r[1] for r in self._conn.execute(sql, args).fetchall() if r[0]}

    # -- media -------------------------------------------------------------
    def list_media(self, kind: str, limit: int = 100) -> list[dict[str, Any]]:
        folder = self.media_dir(kind)
        files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXT[kind]]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        out = []
        for p in files[:limit]:
            st = p.stat()
            out.append({
                "name": p.name,
                "path": f"{MEDIA_DIRS[kind]}/{p.name}",
                "size": st.st_size,
                "time": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            })
        return out

    def delete_media(self, kind: str, name: str) -> bool:
        if "/" in name or "\\" in name or name.startswith("."):
            return False
        path = self.media_dir(kind) / name
        if not path.is_file():
            return False
        path.unlink()
        rel = f"{MEDIA_DIRS[kind]}/{name}"
        column = "snapshot" if kind == "snapshots" else "clip"
        with self._lock:
            self._conn.execute(f"UPDATE events SET {column} = NULL WHERE {column} = ?", (rel,))
            self._conn.commit()
        return True

    def cleanup(self, retention_days: int) -> int:
        """Delete events and media files older than ``retention_days`` (0 = keep all)."""
        if retention_days <= 0:
            return 0
        cutoff = time.time() - retention_days * 86400
        removed = 0
        for sub in MEDIA_DIRS.values():
            for p in (self.data_dir / sub).iterdir():
                try:
                    if p.is_file() and p.stat().st_mtime < cutoff:
                        p.unlink()
                        removed += 1
                except OSError:
                    pass
        with self._lock:
            self._conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
            self._conn.commit()
        if removed:
            log.info("Retention cleanup removed %d old files", removed)
        return removed
