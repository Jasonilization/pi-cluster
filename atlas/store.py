"""Private SQLite state for telemetry, jobs, sessions, and bounded actions."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    token_hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    username TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY,
    node TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS samples_node_id ON samples(node, id);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    runtime TEXT NOT NULL,
    script TEXT NOT NULL,
    memory_mb INTEGER NOT NULL,
    timeout_seconds INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    worker TEXT,
    log TEXT NOT NULL DEFAULT '',
    result TEXT,
    plan_id TEXT
);
CREATE TABLE IF NOT EXISTS work_plans (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    ask TEXT NOT NULL,
    summary TEXT NOT NULL,
    source TEXT NOT NULL,
    steps TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    queued_at TEXT
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id TEXT PRIMARY KEY,
    node TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS actions_node_status ON actions(node, status, created_at);
"""

MAX_SAMPLES_PER_NODE = 20_160
MAX_ACTIVITY = 5_000
MAX_ACTIONS = 1_000
MAX_WORK_PLANS = 100
ADMIN_SESSION_SECONDS = 12 * 60 * 60


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()


def _private_write(path: Path, value: str) -> None:
    """Replace a credential without following a pre-existing symlink."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(value)
        temporary.replace(path)
        path.chmod(0o600)
    finally:
        temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "atlas.db"
        self.admin_file = root / "admin.password"
        self.agent_dir = root / "agents"
        # Kept as a settings/migration label. Legacy shared tokens are not valid.
        self.agent_file = root / "agent.token"

    def agent_token_file(self, node: str) -> Path:
        if node not in {item["name"] for item in _node_specs()}:
            raise ValueError("Unknown node")
        return self.agent_dir / f"{node}.token"

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # Callers use `with self.connect() as conn:`; close in finally so the
        # database file is never left locked (Windows refuses to unlink open files).
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        self.agent_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.agent_dir.chmod(0o700)
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(tokens)")}
            if "expires_at" not in columns:
                conn.execute("ALTER TABLE tokens ADD COLUMN expires_at TEXT")
            job_columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
            if "plan_id" not in job_columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN plan_id TEXT")
            # A token valid for every machine cannot be safely scoped after the
            # upgrade, so operators must install the new per-node credentials.
            conn.execute("DELETE FROM tokens WHERE kind='agent' AND username IS NULL")
            # First-setup only: the installer may preset the admin name/password
            # via the environment. An existing admin account is never replaced,
            # and a preset password is never written back to disk in plain text
            # beyond the same private admin.password record used for generated ones.
            admin_username = os.environ.get("ATLAS_ADMIN_USERNAME", "jason").strip() or "jason"
            row = conn.execute("SELECT username FROM users WHERE username = ?", (admin_username,)).fetchone()
            existing_admin = conn.execute("SELECT username FROM users LIMIT 1").fetchone()
            if row is None and existing_admin is None:
                preset = os.environ.get("ATLAS_ADMIN_PASSWORD", "").strip()
                password = preset if len(preset) >= 8 else secrets.token_urlsafe(18)
                salt = secrets.token_hex(16)
                conn.execute(
                    "INSERT INTO users (username, salt, password_hash) VALUES (?, ?, ?)",
                    (admin_username, salt, hash_password(password, salt)),
                )
                _private_write(self.admin_file, password + "\n")
            elif self.admin_file.is_file() and not self.admin_file.is_symlink():
                self.admin_file.chmod(0o600)
            for spec in _node_specs():
                token_path = self.agent_token_file(spec["name"])
                token = None
                if token_path.is_file() and not token_path.is_symlink():
                    candidate = token_path.read_text(encoding="utf-8").strip()
                    if 20 <= len(candidate) <= 512:
                        owner = conn.execute(
                            "SELECT username FROM tokens WHERE token_hash=? AND kind='agent'", (hash_token(candidate),)
                        ).fetchone()
                        if owner is None or owner["username"] == spec["name"]:
                            # Re-register a valid private file if the DB was restored
                            # independently; never make one token valid for two nodes.
                            token = candidate
                    token_path.chmod(0o600)
                if token is None:
                    token = secrets.token_urlsafe(24)
                conn.execute("DELETE FROM tokens WHERE kind='agent' AND username=?", (spec["name"],))
                conn.execute(
                    "INSERT INTO tokens (token_hash, kind, username, created_at, expires_at) VALUES (?, 'agent', ?, ?, NULL)",
                    (hash_token(token), spec["name"], utcnow()),
                )
                _private_write(token_path, token + "\n")
            # Sessions created before expiry support are deliberately revoked.
            conn.execute("DELETE FROM tokens WHERE kind='admin' AND expires_at IS NULL")
            conn.execute("DELETE FROM tokens WHERE kind='admin' AND expires_at <= ?", (utcnow(),))
            conn.commit()
        self.path.chmod(0o600)
        for suffix in ("-wal", "-shm"):
            candidate = Path(str(self.path) + suffix)
            if candidate.exists():
                candidate.chmod(0o600)

    def admin_username(self) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT username FROM users ORDER BY username LIMIT 1").fetchone()
        return row["username"] if row else None

    def check_password(self, username: str, password: str) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT salt, password_hash FROM users WHERE username = ?", (username,)).fetchone()
        if row is None:
            # Perform comparable work instead of revealing valid usernames by timing.
            hash_password(password, "0" * 32)
            return False
        return secrets.compare_digest(hash_password(password, row["salt"]), row["password_hash"])

    def issue_admin_token(self, username: str) -> str:
        token = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(seconds=ADMIN_SESSION_SECONDS)).isoformat(timespec="seconds")
        with self.connect() as conn:
            conn.execute("DELETE FROM tokens WHERE kind='admin' AND expires_at IS NOT NULL AND expires_at <= ?", (utcnow(),))
            conn.execute(
                "INSERT INTO tokens (token_hash, kind, username, created_at, expires_at) VALUES (?, 'admin', ?, ?, ?)",
                (hash_token(token), username, utcnow(), expires),
            )
            conn.commit()
        return token

    def token_kind(self, token: str) -> sqlite3.Row | None:
        if not token or len(token) > 512:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT kind, username, created_at, expires_at FROM tokens WHERE token_hash = ?",
                (hash_token(token),),
            ).fetchone()
            if row is not None and row["expires_at"] is not None and row["expires_at"] <= utcnow():
                conn.execute("DELETE FROM tokens WHERE token_hash=?", (hash_token(token),))
                conn.commit()
                return None
            return row

    def revoke(self, token: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM tokens WHERE token_hash = ?", (hash_token(token),))
            conn.commit()

    def add_sample(self, node: str, payload: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO samples (node, taken_at, payload) VALUES (?, ?, ?)",
                (node, utcnow(), json.dumps(payload, sort_keys=True, allow_nan=False)),
            )
            conn.execute(
                "DELETE FROM samples WHERE node=? AND id NOT IN (SELECT id FROM samples WHERE node=? ORDER BY id DESC LIMIT ?)",
                (node, node, MAX_SAMPLES_PER_NODE),
            )
            conn.commit()

    def samples(self, node: str, limit: int = 30) -> list[dict]:
        limit = max(1, min(int(limit), 500))
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT taken_at, payload FROM samples WHERE node = ? ORDER BY id DESC LIMIT ?",
                (node, limit),
            ).fetchall()
        return [_payload(row) for row in reversed(rows)]

    def latest(self) -> dict[str, dict]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT s.node, s.taken_at, s.payload FROM samples s
                JOIN (SELECT node, MAX(id) AS id FROM samples GROUP BY node) newest ON newest.id = s.id
                """
            ).fetchall()
        return {row["node"]: _payload(row) for row in rows}

    def add_job(self, job: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (id, name, owner, runtime, script, memory_mb, timeout_seconds,
                    status, created_at, updated_at, worker, log, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '', NULL)
                """,
                (
                    job["id"], job["name"], job["owner"], job["runtime"], job["script"],
                    job["memory_mb"], job["timeout_seconds"], job["status"],
                    job["created_at"], job["updated_at"],
                ),
            )
            conn.commit()

    def add_work_plan(self, plan: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO work_plans
                   (id, owner, ask, summary, source, steps, status, created_at, queued_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, NULL)""",
                (
                    plan["id"], plan["owner"], plan["ask"], plan["summary"], plan["source"],
                    json.dumps(plan["steps"], sort_keys=True), plan["created_at"],
                ),
            )
            conn.execute(
                "DELETE FROM work_plans WHERE id NOT IN (SELECT id FROM work_plans ORDER BY created_at DESC LIMIT ?)",
                (MAX_WORK_PLANS,),
            )
            conn.commit()

    def work_plan(self, plan_id: str, owner: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM work_plans WHERE id=? AND owner=?", (plan_id, owner)).fetchone()
        if row is None:
            return None
        plan = dict(row)
        plan["steps"] = json.loads(plan["steps"])
        return plan

    def queue_work_plan(self, plan_id: str, owner: str) -> list[dict] | None:
        """Queue every reviewed step atomically; never claim or execute it here."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM work_plans WHERE id=? AND owner=?", (plan_id, owner)).fetchone()
            if row is None:
                return None
            if row["status"] != "draft":
                raise ValueError("This work plan has already been queued")
            created = datetime.fromisoformat(row["created_at"])
            if created.tzinfo is None or datetime.now(timezone.utc) - created > timedelta(minutes=30):
                raise ValueError("This work plan expired; generate a new plan")
            steps = json.loads(row["steps"])
            now = utcnow()
            jobs = []
            for step in steps:
                job_id = secrets.token_hex(6)
                jobs.append({
                    "id": job_id, "name": step["name"], "owner": owner, "runtime": "python",
                    "script": step["script"], "memory_mb": step["memory_mb"],
                    "timeout_seconds": step["timeout_seconds"], "status": "queued",
                    "created_at": now, "updated_at": now, "plan_id": plan_id,
                })
            conn.executemany(
                """INSERT INTO jobs
                   (id, name, owner, runtime, script, memory_mb, timeout_seconds, status,
                    created_at, updated_at, worker, log, result, plan_id)
                   VALUES (:id, :name, :owner, :runtime, :script, :memory_mb, :timeout_seconds,
                    :status, :created_at, :updated_at, NULL, '', NULL, :plan_id)""",
                jobs,
            )
            conn.execute("UPDATE work_plans SET status='queued', queued_at=? WHERE id=?", (now, plan_id))
            conn.commit()
        return [_job(job) for job in jobs]

    def jobs(self) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT 500").fetchall()
        return [_job(row) for row in rows]

    def job(self, job_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job(row) if row else None

    def cancel_queued_job(self, job_id: str) -> bool:
        """Cancel atomically only before a worker claims the job."""
        with self.connect() as conn:
            changed = conn.execute(
                "UPDATE jobs SET status='cancelled', updated_at=? WHERE id=? AND status='queued'",
                (utcnow(), job_id),
            )
            conn.commit()
        return changed.rowcount == 1

    def claim_job(self, worker: str) -> dict | None:
        """Atomically assign one queued job; source is visible only to this worker."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if row is None:
                conn.commit()
                return None
            changed = conn.execute(
                "UPDATE jobs SET status='running', worker=?, updated_at=? WHERE id=? AND status='queued'",
                (worker, utcnow(), row["id"]),
            )
            if changed.rowcount != 1:
                conn.rollback()
                return None
            conn.commit()
        claimed = dict(row)
        claimed.update(status="running", worker=worker, updated_at=utcnow())
        return claimed

    def finish_job(self, job_id: str, worker: str, status: str, log: str, result: str | None) -> dict | None:
        with self.connect() as conn:
            changed = conn.execute(
                """UPDATE jobs SET status=?, log=?, result=?, updated_at=?
                   WHERE id=? AND worker=? AND status='running'""",
                (status, log[:65_536], result[:16_000] if result else None, utcnow(), job_id, worker),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id=? AND worker=?", (job_id, worker)).fetchone()
            if changed.rowcount != 1:
                # A retry after a lost HTTP response is safe. A cancelled job
                # stays cancelled even if its worker later posts a result.
                if row is None or row["status"] not in {"completed", "failed", "cancelled"}:
                    return None
            conn.commit()
        return _job(row) if row is not None else None

    def add_activity(self, actor: str, action: str, detail: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO activity (at, actor, action, detail) VALUES (?, ?, ?, ?)",
                (utcnow(), actor[:80], action[:80], detail[:500]),
            )
            conn.execute(
                "DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT ?)",
                (MAX_ACTIVITY,),
            )
            conn.commit()

    def activity(self, limit: int = 40) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT at, actor, action, detail FROM activity ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def add_action(self, action: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO actions (id, node, kind, payload, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'queued', ?, ?)""",
                (
                    action["id"], action["node"], action["kind"],
                    json.dumps(action.get("payload") or {}, sort_keys=True), utcnow(), utcnow(),
                ),
            )
            conn.execute(
                "DELETE FROM actions WHERE id NOT IN (SELECT id FROM actions ORDER BY created_at DESC LIMIT ?)",
                (MAX_ACTIONS,),
            )
            conn.commit()

    def pending_actions(self, node: str) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, kind, payload FROM actions WHERE node=? AND status='queued' ORDER BY created_at LIMIT 4",
                (node,),
            ).fetchall()
            ids = [row["id"] for row in rows]
            if ids:
                conn.execute(
                    f"UPDATE actions SET status='delivered', updated_at=? WHERE id IN ({','.join('?' for _ in ids)})",
                    (utcnow(), *ids),
                )
            conn.commit()
        return [
            {"id": row["id"], "kind": row["kind"], "payload": json.loads(row["payload"])}
            for row in rows
        ]

    def complete_action(self, node: str, action_id: str, ok: bool, error: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE actions SET status=?, error=?, updated_at=? WHERE id=? AND node=? AND status='delivered'",
                ("completed" if ok else "failed", (error or "")[:300] or None, utcnow(), action_id, node),
            )
            conn.commit()

    def action(self, action_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, node, kind, status, created_at, updated_at, error FROM actions WHERE id=?", (action_id,)
            ).fetchone()
        return dict(row) if row else None


def _payload(row: sqlite3.Row) -> dict:
    payload = json.loads(row["payload"])
    payload["taken_at"] = row["taken_at"]
    return payload


def _job(row: sqlite3.Row) -> dict:
    item = dict(row)
    item.pop("script", None)
    return item


def _node_specs() -> list[dict]:
    # Local import avoids a catalog/store import cycle.
    from atlas.catalog import NODES

    return NODES
