"""One transactional snapshot for a small team's control plane."""

import contextlib
import json
import secrets
import sqlite3
import time
from pathlib import Path

from flask import current_app

from . import tools

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace (
  id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 email TEXT UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL,
 role TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1,
 version INTEGER NOT NULL DEFAULT 1,
 created INTEGER NOT NULL,
 last_login INTEGER,
 permissions TEXT
);
CREATE TABLE IF NOT EXISTS login_failures (
 bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, last INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS workers (
 server TEXT PRIMARY KEY, digest TEXT NOT NULL, issued INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Stable seed numbers are independent of mutable account fields and database IDs.
_DEMO_MEMBERS = (
    (1, "林溪", "linxi@example.com", "designer"),
    (2, "陈果", "chenguo@example.com", "tester"),
    (3, "周屿", "zhouyu@example.com", "ops"),
)


def _demo_database(con):
    return (
        con.execute("SELECT 1 FROM config WHERE key='mode' AND value='demo'").fetchone()
        is not None
    )


def seed_demo_members(con, now):
    """Insert missing examples in the caller's transaction. Never adopt collisions."""
    if not _demo_database(con):
        return
    for seed_id, username, email, role in _DEMO_MEMBERS:
        con.execute(
            "INSERT INTO accounts(demo_seed,username,email,role,created,password_hash) "
            "SELECT ?,?,?,?,?,'' WHERE NOT EXISTS ("
            "SELECT 1 FROM accounts WHERE demo_seed=? OR username=? OR email=?)",
            (seed_id, username, email, role, now, seed_id, username, email),
        )


def demo_members(con):
    """Return only seed metadata for local account management."""
    if not _demo_database(con):
        return []
    return [
        dict(row)
        for row in con.execute(
            "SELECT id,username,role,active FROM accounts "
            "WHERE demo_seed IS NOT NULL ORDER BY demo_seed"
        )
    ]


def _open():
    con = sqlite3.connect(current_app.config["DATABASE"], timeout=8)
    con.row_factory = sqlite3.Row
    return con


def _check_workspace(con, *, initialize=False):
    """A 2.4 store without an environment already belongs to its original slot."""
    from . import DEFAULT_ENVIRONMENTS

    mode = "demo" if current_app.config["DEMO"] else "live"
    environment = current_app.config["ENVIRONMENT"]
    stored = dict(
        con.execute("SELECT key,value FROM config WHERE key IN ('mode','environment')")
    )
    if initialize:
        if not stored and not con.execute("SELECT 1 FROM workspace").fetchone():
            con.executemany(
                "INSERT INTO config VALUES(?,?)",
                (("mode", mode), ("environment", environment)),
            )
            return
        if stored == {"mode": mode} and environment == DEFAULT_ENVIRONMENTS[mode]:
            con.execute("INSERT INTO config VALUES('environment',?)", (environment,))
            return
    if stored.get("mode") != mode:
        raise RuntimeError("禁止将测试模式数据库与正式库混用")
    if stored.get("environment") != environment:
        raise RuntimeError("数据库与当前环境不匹配，禁止跨环境使用")


def connect():
    # Recheck each new connection in case a file changed after startup.
    con = _open()
    try:
        _check_workspace(con)
    except Exception:
        con.close()
        raise
    return con


def bootstrap():
    from . import assets, demo_views, seed

    path = Path(current_app.config["DATABASE"])
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    demo = current_app.config["DEMO"]
    now = int(time.time())
    with contextlib.closing(_open()) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        _check_workspace(con, initialize=True)
        con.execute(
            "INSERT OR IGNORE INTO config VALUES('secret',?)", (secrets.token_hex(32),)
        )
        # Existing accounts retain their id, hash, role, version and login state.
        columns = {r["name"] for r in con.execute("PRAGMA table_info(accounts)")}
        if "permissions" not in columns:
            con.execute("ALTER TABLE accounts ADD COLUMN permissions TEXT")
        if demo and "demo_seed" not in columns:
            con.execute("ALTER TABLE accounts ADD COLUMN demo_seed INTEGER")
            con.execute("CREATE UNIQUE INDEX demo_seed_number ON accounts(demo_seed)")
        existing = con.execute("SELECT data FROM workspace WHERE id=1").fetchone()
        if not existing:
            state = seed.demo(now) if demo else seed.empty()
            if demo:
                con.execute(
                    "INSERT INTO accounts (username,email,password_hash,role,created,last_login) VALUES (?,?,?,?,?,?)",
                    (
                        seed.TEST_ADMIN,
                        f"{seed.TEST_ADMIN}@example.com",
                        "",
                        "admin",
                        now,
                        now,
                    ),
                )
                state["_demo_tick"] = now
            con.execute("INSERT INTO workspace VALUES(1,?)", (encode(state),))
        else:
            state = json.loads(existing["data"])
            changed = demo and seed.upgrade_demo(state)
            # Preserve opaque legacy snapshots without an application workspace.
            if "tools" not in state and ("templates" in state or "servers" in state):
                tools.initialize(state, demo=demo)
                changed = True
            if demo and "assets" not in state and "tasks" in state:
                assets.initialize_demo(state)
                changed = True
            if changed:
                con.execute("UPDATE workspace SET data=? WHERE id=1", (encode(state),))
        if demo:
            seed_demo_members(con, now)
            workspace = current_app.config["WORKSPACE_NAME"]
            demo_views.provision_passwords(
                con, path.parent / f"{workspace}-accounts.txt"
            )
        con.commit()
        return con.execute("SELECT value FROM config WHERE key='secret'").fetchone()[0]


def encode(state):
    return json.dumps(state, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@contextlib.contextmanager
def transaction():
    from . import audit

    # Serialize claim, report, maintenance, member changes and event log updates.
    # A validation error anywhere, including inside a batch, rolls back the whole request.
    with contextlib.closing(connect()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        prev = con.execute("SELECT data FROM workspace WHERE id=1").fetchone()[0]
        state = json.loads(prev)
        pending = audit.begin(con, state)
        yield con, state
        audit_id = audit.finish(con, state, pending)
        payload = encode(state)
        if payload != prev:
            con.execute("UPDATE workspace SET data=? WHERE id=1", (payload,))
    audit.committed(audit_id)


def import_legacy(folder):
    from legacy import import_folder

    if current_app.config["DEMO"]:
        raise ValueError("不支持导入测试模式数据库")
    state = import_folder(folder, int(time.time()))
    with transaction() as (_, existing):
        if any(
            existing.get(k)
            for k in ("tasks", "templates", "tools", "assets", "servers", "events", "metrics")
        ):
            raise ValueError("导入已停止。请使用新的空工作区，不会覆盖已有数据。")
        existing.update(state)
        tools.initialize(existing)
    print(
        "已导入，节点保持离线。",
        {k: len(state[k]) for k in ("servers", "tasks", "templates")},
    )
