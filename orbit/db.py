"""SQLite metadata. The files on disk remain the scientific record."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from orbit.config import archive_root

SCHEMA = """
CREATE TABLE IF NOT EXISTS tle (
    norad INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    line1 TEXT NOT NULL,
    line2 TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS passes (
    id INTEGER PRIMARY KEY,
    norad INTEGER NOT NULL,
    name TEXT NOT NULL,
    aos TEXT NOT NULL,
    los TEXT NOT NULL,
    max_el REAL NOT NULL,
    max_az REAL NOT NULL,
    priority INTEGER NOT NULL,
    status TEXT NOT NULL,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    pass_id INTEGER,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    claimed_by TEXT,
    claimed_at TEXT,
    log_path TEXT
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    job_id INTEGER,
    kind TEXT NOT NULL,
    norad INTEGER,
    name TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    frequency_hz INTEGER,
    status TEXT NOT NULL,
    quality REAL,
    raw_path TEXT,
    image_path TEXT,
    preview_path TEXT,
    metadata TEXT NOT NULL,
    sha256 TEXT
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY,
    node TEXT NOT NULL,
    camera TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    brightness REAL,
    sharpness REAL,
    cloud_score REAL,
    change_score REAL,
    path TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    node TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    score REAL NOT NULL,
    path TEXT,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_cache (
    input_hash TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    model TEXT,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
    name TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hardware (
    id INTEGER PRIMARY KEY,
    node TEXT NOT NULL,
    kind TEXT NOT NULL,
    identity TEXT NOT NULL,
    details TEXT NOT NULL,
    seen_at TEXT NOT NULL
);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def db_path():
    return archive_root() / "orbit.db"


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def upsert_tle(con: sqlite3.Connection, norad: int, name: str, line1: str, line2: str, fetched_at: str) -> None:
    con.execute(
        """
        INSERT INTO tle (norad, name, line1, line2, fetched_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(norad) DO UPDATE SET
            name=excluded.name, line1=excluded.line1, line2=excluded.line2, fetched_at=excluded.fetched_at
        """,
        (norad, name, line1, line2, fetched_at),
    )


def insert_pass(con: sqlite3.Connection, row: dict) -> int:
    cur = con.execute(
        """
        INSERT INTO passes (norad, name, aos, los, max_el, max_az, priority, status, reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["norad"],
            row["name"],
            row["aos"],
            row["los"],
            row["max_el"],
            row["max_az"],
            row["priority"],
            row["status"],
            row.get("reason"),
        ),
    )
    if row["status"] == "scheduled":
        con.execute(
            "INSERT INTO jobs (pass_id, kind, status) VALUES (?, 'sdr', 'scheduled')",
            (cur.lastrowid,),
        )
    return int(cur.lastrowid)


def clear_future_schedule(con: sqlite3.Connection, now_iso: str) -> None:
    con.execute(
        """
        DELETE FROM jobs WHERE status='scheduled' AND pass_id IN (
            SELECT id FROM passes WHERE status IN ('scheduled', 'skipped_conflict') AND aos >= ?
        )
        """,
        (now_iso,),
    )
    con.execute(
        "DELETE FROM passes WHERE status IN ('scheduled', 'skipped_conflict') AND aos >= ?",
        (now_iso,),
    )


def claim_sdr_job(
    con: sqlite3.Connection, node: str, now_iso: str, lead_iso: str, retry_before_iso: str
) -> sqlite3.Row | None:
    con.execute("BEGIN IMMEDIATE")
    row = con.execute(
        """
        SELECT jobs.id AS job_id, passes.id AS pass_id, passes.norad, passes.name,
               passes.aos, passes.los, passes.max_el
        FROM jobs
        JOIN passes ON passes.id = jobs.pass_id
        WHERE jobs.kind='sdr' AND jobs.status='scheduled'
          AND passes.aos <= ? AND passes.los >= ?
          AND (jobs.claimed_at IS NULL OR jobs.claimed_at <= ?)
        ORDER BY passes.priority DESC, passes.max_el DESC, passes.aos
        LIMIT 1
        """,
        (lead_iso, now_iso, retry_before_iso),
    ).fetchone()
    if row is None:
        return None
    updated = con.execute(
        """
        UPDATE jobs SET status='running', claimed_by=?, claimed_at=?
        WHERE id=? AND status='scheduled'
        """,
        (node, now_iso, row["job_id"]),
    )
    if updated.rowcount != 1:
        return None
    con.execute("UPDATE passes SET status='recording' WHERE id=?", (row["pass_id"],))
    return row


def finish_job(con: sqlite3.Connection, job_id: int, pass_id: int, status: str, log_path: str | None) -> None:
    con.execute(
        "UPDATE jobs SET status=?, log_path=? WHERE id=?",
        (status, log_path, job_id),
    )
    con.execute("UPDATE passes SET status=? WHERE id=?", (status, pass_id))


def add_observation(con: sqlite3.Connection, row: dict) -> int:
    cur = con.execute(
        """
        INSERT INTO observations (
            job_id, kind, norad, name, started_at, ended_at, frequency_hz, status,
            quality, raw_path, image_path, preview_path, metadata, sha256
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row.get("job_id"),
            row["kind"],
            row.get("norad"),
            row.get("name"),
            row["started_at"],
            row.get("ended_at"),
            row.get("frequency_hz"),
            row["status"],
            row.get("quality"),
            row.get("raw_path"),
            row.get("image_path"),
            row.get("preview_path"),
            json.dumps(row.get("metadata") or {}, sort_keys=True),
            row.get("sha256"),
        ),
    )
    return int(cur.lastrowid)


def add_metric(con: sqlite3.Connection, row: dict) -> int:
    cur = con.execute(
        """
        INSERT INTO metrics (node, camera, taken_at, brightness, sharpness, cloud_score, change_score, path)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["node"],
            row["camera"],
            row["taken_at"],
            row.get("brightness"),
            row.get("sharpness"),
            row.get("cloud_score"),
            row.get("change_score"),
            row.get("path"),
        ),
    )
    return int(cur.lastrowid)


def add_event(con: sqlite3.Connection, row: dict) -> int:
    cur = con.execute(
        """
        INSERT INTO events (node, taken_at, kind, score, path, note)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (row["node"], row["taken_at"], row["kind"], row["score"], row.get("path"), row["note"]),
    )
    return int(cur.lastrowid)


def upsert_node(con: sqlite3.Connection, name: str, payload: dict, seen_at: str) -> None:
    con.execute(
        """
        INSERT INTO nodes (name, payload, seen_at) VALUES (?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET payload=excluded.payload, seen_at=excluded.seen_at
        """,
        (name, json.dumps(payload, sort_keys=True), seen_at),
    )


def add_hardware(con: sqlite3.Connection, node: str, kind: str, identity: str, details: dict, seen_at: str) -> None:
    con.execute(
        "INSERT INTO hardware (node, kind, identity, details, seen_at) VALUES (?, ?, ?, ?, ?)",
        (node, kind, identity, json.dumps(details, sort_keys=True), seen_at),
    )


def add_proposal(con: sqlite3.Connection, agent: str, title: str, body: str, created_at: str) -> int:
    cur = con.execute(
        "INSERT INTO proposals (agent, title, body, status, created_at) VALUES (?, ?, ?, 'proposed', ?)",
        (agent, title, body, created_at),
    )
    return int(cur.lastrowid)


def rows(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(row) for row in con.execute(sql, args).fetchall()]
