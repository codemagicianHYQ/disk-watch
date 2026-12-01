# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from config import DB_PATH, ensure_data_dir


def _connect() -> sqlite3.Connection:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              ts REAL NOT NULL,
              action TEXT NOT NULL,
              path TEXT NOT NULL,
              is_dir INTEGER NOT NULL DEFAULT 0,
              size_bytes INTEGER,
              size_delta INTEGER,
              note TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
            CREATE INDEX IF NOT EXISTS idx_events_action ON events(action);
            CREATE INDEX IF NOT EXISTS idx_events_path ON events(path);

            CREATE TABLE IF NOT EXISTS drive_stats (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              ts REAL NOT NULL,
              drive TEXT NOT NULL,
              total_bytes INTEGER,
              used_bytes INTEGER,
              free_bytes INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_drive_ts ON drive_stats(ts DESC);

            CREATE TABLE IF NOT EXISTS snapshots (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              ts REAL NOT NULL,
              root TEXT NOT NULL,
              note TEXT
            );

            CREATE TABLE IF NOT EXISTS snapshot_dirs (
              snapshot_id INTEGER NOT NULL,
              path TEXT NOT NULL,
              depth INTEGER NOT NULL,
              size_bytes INTEGER NOT NULL,
              file_count INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY (snapshot_id, path)
            );
            CREATE INDEX IF NOT EXISTS idx_snap_dirs ON snapshot_dirs(snapshot_id, size_bytes DESC);
            """
        )


def add_event(
    action: str,
    path: str,
    *,
    is_dir: bool = False,
    size_bytes: int | None = None,
    size_delta: int | None = None,
    note: str | None = None,
    ts: float | None = None,
) -> None:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO events(ts, action, path, is_dir, size_bytes, size_delta, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts if ts is not None else time.time(),
                action,
                path,
                1 if is_dir else 0,
                size_bytes,
                size_delta,
                note,
            ),
        )


def add_events_bulk(rows: list[tuple]) -> None:
    if not rows:
        return
    with db() as conn:
        conn.executemany(
            """
            INSERT INTO events(ts, action, path, is_dir, size_bytes, size_delta, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def list_events(
    *,
    limit: int = 500,
    action: str | None = None,
    path_contains: str | None = None,
    since_ts: float | None = None,
    min_abs_delta: int = 0,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM events WHERE 1=1"
    args: list[Any] = []
    if action:
        sql += " AND action = ?"
        args.append(action)
    if path_contains:
        sql += " AND path LIKE ?"
        args.append(f"%{path_contains}%")
    if since_ts is not None:
        sql += " AND ts >= ?"
        args.append(since_ts)
    if min_abs_delta > 0:
        sql += " AND ABS(COALESCE(size_delta, size_bytes, 0)) >= ?"
        args.append(min_abs_delta)
    sql += " ORDER BY ts DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def add_drive_stat(drive: str, total: int, used: int, free: int) -> None:
    with db() as conn:
        conn.execute(
            """
            INSERT INTO drive_stats(ts, drive, total_bytes, used_bytes, free_bytes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (time.time(), drive.upper().rstrip("\\/"), total, used, free),
        )


def list_drive_stats(drive: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    sql = "SELECT * FROM drive_stats"
    args: list[Any] = []
    if drive:
        sql += " WHERE drive = ?"
        args.append(drive.upper().rstrip("\\/"))
    sql += " ORDER BY ts DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def create_snapshot(root: str, note: str = "") -> int:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO snapshots(ts, root, note) VALUES (?, ?, ?)",
            (time.time(), root, note),
        )
        return int(cur.lastrowid)


def add_snapshot_dirs(snapshot_id: int, rows: list[tuple[str, int, int, int]]) -> None:
    """rows: (path, depth, size_bytes, file_count)"""
    if not rows:
        return
    with db() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO snapshot_dirs(snapshot_id, path, depth, size_bytes, file_count)
            VALUES (?, ?, ?, ?, ?)
            """,
            [(snapshot_id, p, d, s, c) for p, d, s, c in rows],
        )


def list_snapshots(limit: int = 50) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM snapshots ORDER BY ts DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_snapshot_dirs(snapshot_id: int) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT path, depth, size_bytes, file_count
            FROM snapshot_dirs WHERE snapshot_id = ?
            ORDER BY size_bytes DESC
            """,
            (snapshot_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def diff_snapshots(old_id: int, new_id: int, limit: int = 100) -> list[dict[str, Any]]:
    old_map = {r["path"]: r for r in get_snapshot_dirs(old_id)}
    new_map = {r["path"]: r for r in get_snapshot_dirs(new_id)}
    paths = set(old_map) | set(new_map)
    out: list[dict[str, Any]] = []
    for p in paths:
        o = old_map.get(p)
        n = new_map.get(p)
        old_b = int(o["size_bytes"]) if o else 0
        new_b = int(n["size_bytes"]) if n else 0
        out.append(
            {
                "path": p,
                "depth": int((n or o)["depth"]),
                "old_bytes": old_b,
                "new_bytes": new_b,
                "delta_bytes": new_b - old_b,
                "old_files": int(o["file_count"]) if o else 0,
                "new_files": int(n["file_count"]) if n else 0,
            }
        )
    out.sort(key=lambda x: abs(x["delta_bytes"]), reverse=True)
    return out[:limit]


def purge_events_older_than(days: int = 30) -> int:
    cutoff = time.time() - days * 86400
    with db() as conn:
        cur = conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
        return int(cur.rowcount or 0)


def fmt_bytes(n: int | float | None) -> str:
    if n is None:
        return "-"
    n = float(n)
    sign = "-" if n < 0 else ""
    n = abs(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{sign}{int(n)} {unit}"
            return f"{sign}{n:.2f} {unit}"
        n /= 1024
    return f"{sign}{n:.2f} TB"


def fmt_ts(ts: float | None) -> str:
    if not ts:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
