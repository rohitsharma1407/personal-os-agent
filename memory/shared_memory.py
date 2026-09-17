"""
Shared memory backed by SQLite.

Schema
------
devices      (device_id TEXT PK, state_json TEXT, updated_at TEXT)
tasks        (id INTEGER PK, timestamp TEXT, device TEXT,
              instruction TEXT, success INT, verified INT,
              message TEXT, action TEXT, verification_json TEXT)
conversations (id INTEGER PK, session_id TEXT, role TEXT,
               content TEXT, timestamp TEXT)

Migration
---------
If shared_memory.json exists alongside this file it is imported once
into SQLite and then renamed to shared_memory.json.migrated.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from threading import RLock

_DIR = os.path.dirname(__file__)
DB_FILE = os.path.join(_DIR, "shared_memory.db")
_JSON_FILE = os.path.join(_DIR, "shared_memory.json")
_LOCK = RLock()

_TASK_LIMIT = 200
_HISTORY_LIMIT = 200  # max turns kept per session
TASK_STATUSES = {
    "pending",
    "running",
    "waiting_for_permission",
    "failed",
    "completed",
    "verification_failed",
}


# ── connection helper ─────────────────────────────────────────────────────────

@contextmanager
def _conn():
    con = sqlite3.connect(DB_FILE, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout=10000")
        con.execute("PRAGMA journal_mode=WAL")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# ── schema ────────────────────────────────────────────────────────────────────

def _init_db():
    with _LOCK:
        try:
            with _conn() as con:
                con.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                device_id  TEXT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp         TEXT NOT NULL,
                device            TEXT NOT NULL,
                instruction       TEXT NOT NULL,
                success           INTEGER NOT NULL DEFAULT 0,
                verified          INTEGER NOT NULL DEFAULT 0,
                status            TEXT NOT NULL DEFAULT 'failed',
                message           TEXT NOT NULL DEFAULT '',
                action            TEXT,
                verification_json TEXT
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                timestamp  TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_conv_session
                ON conversations (session_id, id);
                """)
                columns = {
                    row[1] for row in con.execute("PRAGMA table_info(tasks)")
                }
                if "status" not in columns:
                    con.execute(
                        "ALTER TABLE tasks ADD COLUMN status TEXT NOT NULL DEFAULT 'failed'"
                    )
                _validate_schema(con)
        except sqlite3.DatabaseError as error:
            if not _is_corruption(error):
                raise RuntimeError("SQLite initialization failed safely.") from error
            _quarantine_corrupt_database()
            with _conn() as con:
                con.executescript(_SCHEMA_SQL)
                _validate_schema(con)


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    device TEXT NOT NULL,
    instruction TEXT NOT NULL,
    success INTEGER NOT NULL DEFAULT 0,
    verified INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'failed',
    message TEXT NOT NULL DEFAULT '',
    action TEXT,
    verification_json TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    timestamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_session ON conversations (session_id, id);
"""


def _validate_schema(con):
    required = {
        "devices": {"device_id", "state_json", "updated_at"},
        "tasks": {"id", "timestamp", "device", "instruction", "success",
                  "verified", "status", "message", "action", "verification_json"},
        "conversations": {"id", "session_id", "role", "content", "timestamp"},
    }
    for table, columns in required.items():
        actual = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if not columns.issubset(actual):
            raise sqlite3.DatabaseError(f"schema for {table} is incomplete")


def _is_corruption(error):
    message = str(error).lower()
    return any(token in message for token in (
        "malformed", "not a database", "schema is malformed",
    ))


def _quarantine_corrupt_database():
    if not os.path.exists(DB_FILE):
        return
    quarantine = f"{DB_FILE}.corrupt-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    os.replace(DB_FILE, quarantine)
    for suffix in ("-wal", "-shm"):
        sidecar = DB_FILE + suffix
        if os.path.exists(sidecar):
            os.replace(sidecar, quarantine + suffix)


def _status_for_result(result):
    requested = result.get("status")
    if requested in TASK_STATUSES:
        return requested
    if result.get("success") and result.get("verified"):
        return "completed"
    if result.get("success"):
        return "verification_failed"
    return "failed"


# ── JSON migration ────────────────────────────────────────────────────────────

def _migrate_json():
    if not os.path.exists(_JSON_FILE):
        return
    migrated = _JSON_FILE + ".migrated"
    if os.path.exists(migrated):
        return
    try:
        with open(_JSON_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return

        with _conn() as con:
            for device_id, state in data.get("devices", {}).items():
                con.execute(
                    "INSERT OR REPLACE INTO devices (device_id, state_json, updated_at) VALUES (?,?,?)",
                    (device_id, json.dumps(state), datetime.now().isoformat()),
                )
            for task in data.get("tasks", []):
                con.execute(
                    """INSERT INTO tasks
                              (timestamp, device, instruction, success, verified, status,
                                message, action, verification_json)
                              VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        task.get("timestamp", datetime.now().isoformat()),
                        task.get("device", ""),
                        task.get("instruction", ""),
                        int(bool(task.get("success", False))),
                        int(bool(task.get("verified", False))),
                        _status_for_result(task),
                        task.get("message", ""),
                        task.get("action"),
                        json.dumps(task["verification"]) if "verification" in task else None,
                    ),
                )

        os.rename(_JSON_FILE, migrated)
    except Exception:
        pass


_init_db()
_migrate_json()


# ── device state ──────────────────────────────────────────────────────────────

def update_device_state(device_id: str, state: dict) -> None:
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id must be a non-empty string")
    if not isinstance(state, dict):
        raise ValueError("device state must be an object")
    with _LOCK:
        with _conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO devices (device_id, state_json, updated_at) VALUES (?,?,?)",
                (device_id, json.dumps(state), datetime.now().isoformat()),
            )


def get_device_state(device_id: str):
    with _LOCK:
        with _conn() as con:
            row = con.execute(
                "SELECT state_json FROM devices WHERE device_id=?", (device_id,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["state_json"])


# ── task history ──────────────────────────────────────────────────────────────

def record_task(device_id: str, instruction: str, result: dict,
                verification=None, action=None) -> dict:
    if not isinstance(result, dict):
        raise ValueError("task result must be an object")
    status = _status_for_result(result)
    with _LOCK:
        ts = datetime.now().isoformat()
        with _conn() as con:
            con.execute(
                """INSERT INTO tasks
                   (timestamp, device, instruction, success, verified, status,
                    message, action, verification_json)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    ts, device_id, instruction,
                    int(bool(result.get("success", False))),
                    int(bool(result.get("verified", False))),
                    status,
                    result.get("message", ""),
                    action,
                    json.dumps(verification) if verification is not None else None,
                ),
            )
            con.execute(
                "DELETE FROM tasks WHERE id NOT IN (SELECT id FROM tasks ORDER BY id DESC LIMIT ?)",
                (_TASK_LIMIT,),
            )

        task = {
            "timestamp": ts,
            "device": device_id,
            "instruction": instruction,
            "success": bool(result.get("success", False)),
            "verified": bool(result.get("verified", False)),
                "status": status,
            "message": result.get("message", ""),
        }
        if action is not None:
            task["action"] = action
        if verification is not None:
            task["verification"] = deepcopy(verification)
        return task


def get_recent_tasks(limit: int = 10) -> list:
    if not isinstance(limit, int) or limit < 0:
        raise ValueError("limit must be a non-negative integer")
    if limit == 0:
        return []
    with _LOCK:
        with _conn() as con:
            rows = con.execute(
                "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        tasks = []
        for row in reversed(rows):
            task = {
                "timestamp": row["timestamp"],
                "device": row["device"],
                "instruction": row["instruction"],
                "success": bool(row["success"]),
                "verified": bool(row["verified"]),
                "status": row["status"],
                "message": row["message"],
            }
            if row["action"] is not None:
                task["action"] = row["action"]
            if row["verification_json"] is not None:
                task["verification"] = json.loads(row["verification_json"])
            tasks.append(task)
        return tasks


# ── conversation history ──────────────────────────────────────────────────────

def save_conversation_turn(session_id: str, role: str, content: str) -> None:
    """Persist a single conversation turn (role + content) for a session."""
    if role not in ("system", "user", "assistant", "tool"):
        raise ValueError(f"Invalid role: {role!r}")
    with _LOCK:
        with _conn() as con:
            con.execute(
                "INSERT INTO conversations (session_id, role, content, timestamp) VALUES (?,?,?,?)",
                (session_id, role, content, datetime.now().isoformat()),
            )
            con.execute(
                """DELETE FROM conversations WHERE session_id=? AND id NOT IN
                   (SELECT id FROM conversations WHERE session_id=? ORDER BY id DESC LIMIT ?)""",
                (session_id, session_id, _HISTORY_LIMIT),
            )


def load_conversation_history(session_id: str) -> list:
    """Return all persisted turns for a session as a list of {role, content} dicts."""
    with _LOCK:
        with _conn() as con:
            rows = con.execute(
                "SELECT role, content FROM conversations WHERE session_id=? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]


def clear_conversation_history(session_id: str) -> None:
    with _LOCK:
        with _conn() as con:
            con.execute("DELETE FROM conversations WHERE session_id=?", (session_id,))


# ── full reset ────────────────────────────────────────────────────────────────

def clear_memory() -> None:
    with _LOCK:
        with _conn() as con:
            con.execute("DELETE FROM devices")
            con.execute("DELETE FROM tasks")
            con.execute("DELETE FROM conversations")
