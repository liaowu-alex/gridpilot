"""Demo identities belong to seeded rows, never to a matching name or email."""

import secrets
import sqlite3
import stat
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app, store

if __package__:
    from . import test_api as api
else:
    import test_api as api


class DemoSeedTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.config = {
            "DATABASE": str(Path(root) / "workspace.db"),
            "TESTING": True,
            "DEMO": True,
        }

        self.handout = Path(root) / "demo-accounts.txt"

    def test_fresh_passwords_and_private_initial_file(self):
        app = create_app(self.config)
        with app.app_context(), store.transaction() as (con, _):
            users = store.demo_members(con)
            self.assertEqual(
                [(m["username"], m["role"]) for m in users],
                [("林溪", "designer"), ("陈果", "tester"), ("周屿", "ops")],
            )
            for member in users:
                self.assertEqual(set(member), {"id", "username", "role", "active"})
                self.assertEqual(member["active"], 1)
            self.assertEqual(stat.S_IMODE(self.handout.stat().st_mode), 0o600)
            credentials = api.demo_credentials(self.config["DATABASE"])
            self.assertEqual(set(credentials), {"ops_admin", "林溪", "陈果", "周屿"})
            self.assertEqual(credentials["ops_admin"][0], "ops_admin@example.com")
            passwords = {p for _, p in credentials.values()}
            self.assertEqual(len(passwords), 4)
            self.assertTrue(all(len(p) >= 18 for p in passwords))
            for row in con.execute("SELECT username,email,password_hash FROM accounts"):
                email, password = credentials[row["username"]]
                self.assertEqual(email, row["email"])
                self.assertTrue(check_password_hash(row["password_hash"], password))
            store.seed_demo_members(con, 17)
            self.assertEqual(store.demo_members(con), users)
            self.assertTrue(con.in_transaction)

        other = self.handout.parent / "other" / "demo.db"
        create_app(self.config | {"DATABASE": str(other)})
        self.assertTrue(
            passwords.isdisjoint(p for _, p in api.demo_credentials(other).values())
        )

    def test_migration_preserves_individual_grants_and_existing_passwords(self):
        existing = secrets.token_urlsafe(18)
        with closing(sqlite3.connect(self.config["DATABASE"])) as con, con:
            con.executescript(store.SCHEMA)
            con.execute("ALTER TABLE accounts ADD COLUMN demo_seed INTEGER")
            con.execute("INSERT INTO config VALUES('mode','demo')")
            con.execute(
                "INSERT INTO workspace VALUES(1,?)", (store.encode({"keep": 1}),)
            )
            con.executemany(
                "INSERT INTO accounts(username,email,password_hash,role,created,demo_seed,permissions) VALUES(?,?,?,?,1,?,?)",
                [
                    ("legacy_admin", "legacy@example.com", "", "admin", None, None),
                    (
                        "林溪",
                        "linxi@example.com",
                        "",
                        "designer",
                        1,
                        '["templates.write","servers.read"]',
                    ),
                    (
                        "陈果",
                        "chenguo@example.com",
                        generate_password_hash(existing),
                        "tester",
                        2,
                        None,
                    ),
                    ("周屿", "zhouyu@example.com", "", "ops", 3, None),
                ],
            )
        app = create_app(self.config)
        self.assertEqual(
            set(api.demo_credentials(self.config["DATABASE"])),
            {"legacy_admin", "林溪", "周屿"},
        )
        with app.app_context(), store.transaction() as (con, state):
            self.assertEqual(state, {"keep": 1})
            member = con.execute("SELECT * FROM accounts WHERE id=2").fetchone()
            self.assertIn("servers.read", member["permissions"])
            self.assertEqual(member["role"], "designer")
            self.assertTrue(
                check_password_hash(
                    con.execute(
                        "SELECT password_hash FROM accounts WHERE id=3"
                    ).fetchone()[0],
                    existing,
                )
            )

    def test_removing_the_initial_file_does_not_regenerate_or_reset_passwords(self):
        app = create_app(self.config)
        with app.app_context(), store.transaction() as (con, _):
            before = list(con.execute("SELECT * FROM accounts ORDER BY id"))
        self.handout.unlink()
        with create_app(self.config).app_context(), store.transaction() as (con, _):
            self.assertTrue(
                list(con.execute("SELECT * FROM accounts ORDER BY id")) == before
            )
        self.assertFalse(self.handout.exists())

    def test_reopening_preserves_identity_custom_role_and_disabled_state(self):
        with create_app(self.config).app_context(), store.transaction() as (con, _):
            users = store.demo_members(con)
            member = users[0]
            con.execute(
                "UPDATE accounts SET username=?,email=?,role=?,active=0,permissions=?,version=7 WHERE id=?",
                (
                    "林溪已改名",
                    "edited@example.com",
                    "viewer",
                    '["lab.read"]',
                    member["id"],
                ),
            )
            before = list(con.execute("SELECT * FROM accounts ORDER BY id"))
        with create_app(self.config).app_context(), store.transaction() as (con, _):
            self.assertTrue(
                list(con.execute("SELECT * FROM accounts ORDER BY id")) == before
            )
            self.assertEqual(
                store.demo_members(con),
                [
                    member | {"username": "林溪已改名", "role": "viewer", "active": 0},
                    *users[1:],
                ],
            )

    def test_old_demo_conflicts_never_adopt_existing_accounts(self):
        with closing(sqlite3.connect(self.config["DATABASE"])) as con, con:
            con.executescript(store.SCHEMA)
            con.execute("ALTER TABLE accounts DROP COLUMN permissions")
            con.execute("INSERT INTO config VALUES('mode','demo')")
            con.execute(
                "INSERT INTO workspace VALUES(1,?)", (store.encode({"keep": "原数据"}),)
            )
            con.executemany(
                "INSERT INTO accounts(username,email,password_hash,role,created) VALUES(?,?,'','admin',1)",
                [
                    ("ops_admin", "ops_admin@example.com"),
                    ("林溪", "other@example.com"),
                    ("同邮箱", "CHENGUO@example.com"),
                ],
            )
        for _ in range(2):
            with (
                create_app(self.config).app_context(),
                store.transaction() as (con, state),
            ):
                self.assertEqual(state, {"keep": "原数据"})
                members = store.demo_members(con)
                self.assertEqual([m["username"] for m in members], ["周屿"])
                self.assertEqual(
                    [
                        tuple(r)
                        for r in con.execute(
                            "SELECT username,role FROM accounts ORDER BY id"
                        )
                    ],
                    [
                        ("ops_admin", "admin"),
                        ("林溪", "admin"),
                        ("同邮箱", "admin"),
                        ("周屿", "ops"),
                    ],
                )

    def test_live_workspace_has_no_demo_members(self):
        with (
            create_app(self.config | {"DEMO": False}).app_context(),
            store.transaction() as (con, _),
        ):
            store.seed_demo_members(con, 10)
            self.assertEqual(store.demo_members(con), [])
            self.assertFalse(self.handout.exists())
            self.assertEqual(
                con.execute("SELECT count(*) FROM accounts").fetchone()[0], 0
            )
            self.assertNotIn(
                "demo_seed",
                {r["name"] for r in con.execute("PRAGMA table_info(accounts)")},
            )
