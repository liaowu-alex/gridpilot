"""All six local workspaces share a hostname but no authority or mutable data."""

import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from flask import Flask

import run
from app import create_app, store

if __package__:
    from . import test_api as api
else:
    import test_api as api


class EnvironmentTest(unittest.TestCase):
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    node = api.WorkspaceTest.node
    worker = api.WorkspaceTest.worker

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.object(Flask, "auto_find_instance_path", return_value=str(self.root))
        )

    def start(self, environment, demo=False):
        self.app = create_app(
            {"TESTING": True, "ENVIRONMENT": environment, "DEMO": demo}
        )
        self.client = self.app.test_client()
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn(f'data-environment="{environment}"', page)
        guest = self.state()
        self.assertTrue(guest["login"])
        self.assertEqual(guest["setup"], not demo)
        if demo:
            name = self.app.config["WORKSPACE_NAME"]
            path = self.root / (name + "-accounts.txt")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            password = path.read_text().splitlines()[1].split("\t")[2]
            self.post("auth/login", {"username": "ops_admin", "password": password})
        else:
            self.post("auth/setup", api.account(environment))
        current = self.state()
        self.assertEqual(current["environment"], environment)
        self.assertEqual(
            [entry["port"] for entry in current["environments"]],
            [7314, 7311, 7315] if demo else [7312, 7313, 7310],
        )
        return self.client

    def test_distinct_stores_accounts_sessions_and_demo_passwords(self):
        databases, secrets, cookies, passwords = set(), set(), set(), set()
        for demo in (False, True):
            for environment in ("dev", "test", "prod"):
                self.start(environment, demo)
                databases.add(Path(self.app.config["DATABASE"]).stem)
                secrets.add(self.app.secret_key)
                cookies.add(self.app.config["SESSION_COOKIE_NAME"])
        for path in self.root.glob("*-accounts.txt"):
            passwords.update(
                line.split("\t")[2] for line in path.read_text().splitlines()[1:]
            )
        self.assertEqual(
            databases, {"dev", "test", "live", "demo-dev", "demo", "demo-prod"}
        )
        self.assertEqual((len(secrets), len(cookies), len(passwords)), (6, 6, 12))

    def test_foreign_cookie_csrf_and_cross_port_origin_are_refused(self):
        dev = self.start("dev")
        dev_app = self.app
        cookie = dev.get_cookie(self.app.config["SESSION_COOKIE_NAME"])
        prod = self.start("prod")
        with (
            patch.dict(dev_app.config, DATABASE=self.app.config["DATABASE"]),
            self.assertRaisesRegex(RuntimeError, "跨环境"),
        ):
            dev.get("/api/state")
        foreign = self.app.test_client()
        foreign.set_cookie(self.app.config["SESSION_COOKIE_NAME"], cookie.value)
        self.assertTrue(self.state(foreign)["login"])
        self.post("auth/login", api.account("dev"), 403, client=foreign)
        self.act("task.create", {}, 403, csrf=self.state(dev)["csrf"])
        for port, expected in ((7312, 403), (7310, 200)):
            res = prod.post(
                "/api/action/task.create",
                json={"name": "投递", "key": "txt2img"},
                base_url="http://localhost:7310",
                headers={
                    "Origin": f"http://localhost:{port}",
                    "X-CSRF-Token": self.state(prod)["csrf"],
                },
            )
            self.assertEqual(res.status_code, expected)
        self.assertEqual(len(self.state(prod)["tasks"]), 1)
        self.assertEqual(self.state(dev)["tasks"], [])

    def test_credentials_jobs_and_audit_belong_to_one_live_environment(self):
        workspaces = {}
        for env in ("dev", "test", "prod"):
            self.start(env)
            self.act("task.create", {"name": env, "key": "txt2img"})
            node, key = self.node()
            workspaces[env] = (self.app, self.client, node, key)
        for env, (self.app, self.client, node, key) in workspaces.items():
            for other, (_, _, _, token) in workspaces.items():
                self.worker(node, token, "heartbeat", 200 if env == other else 403)
            self.assertEqual(self.worker(node, key, "claim")["name"], env)
            state = self.state()
            self.assertEqual([t["name"] for t in state["tasks"]], [env])
            self.assertEqual([u["username"] for u in state["users"]], [env])
            records = self.client.get("/api/audit").json["result"]["items"]
            self.assertEqual({r["actor"] for r in records}, {env})

    def test_old_db_can_only_be_upgraded_by_its_original_environment(self):
        for mode, default in (("live", "prod"), ("demo", "test")):
            path = self.root / (mode + ".sqlite3")
            with closing(sqlite3.connect(path)) as con, con:
                con.executescript(store.SCHEMA)
                con.executemany(
                    "INSERT INTO config VALUES(?,?)",
                    [("mode", mode), ("secret", "stable")],
                )
                con.execute(
                    "INSERT INTO workspace VALUES(1,?)", (store.encode({"keep": 1}),)
                )
            config = {"DATABASE": str(path), "DEMO": mode == "demo"}
            with self.assertRaises(RuntimeError):
                create_app(config | {"ENVIRONMENT": "dev"})
            app = create_app({"DEMO": mode == "demo"})
            self.assertEqual(app.config["ENVIRONMENT"], default)
            self.assertEqual(app.secret_key, "stable")
            with app.app_context(), store.transaction() as (_, state):
                self.assertEqual(state, {"keep": 1})
            with self.assertRaises(RuntimeError):
                create_app(config | {"ENVIRONMENT": "dev"})
            with self.assertRaises(RuntimeError):
                create_app(config | {"DEMO": mode == "live"})
        with self.assertRaises(ValueError):
            create_app({"ENVIRONMENT": "../live"})

    def test_legacy_demo_upgrades_samples_once_and_preserves_local_work(self):
        self.start("test", True)
        task = self.act("task.create", {"name": "保留", "key": "txt2img", "held": True})
        handout = self.root / "demo-accounts.txt"
        before = handout.read_bytes()
        with self.app.app_context(), store.transaction() as (con, state):
            con.execute("DELETE FROM config WHERE key='environment'")
            state.pop("scheduler")
            state.pop("groups")
            for row in state["tasks"]:
                for key in ("product", "priority_card", "queued_at", "parent_id"):
                    row.pop(key, None)
            local = state["tasks"][0].copy()
            self.assertEqual(local["id"], task["id"])
        for _ in range(2):
            app = create_app({"DEMO": True})
            self.assertEqual(app.secret_key, self.app.secret_key)
            self.assertEqual(handout.read_bytes(), before)
            with app.app_context(), store.transaction() as (con, state):
                self.assertEqual(state["tasks"][0], local)
                groups = state["groups"]
                self.assertTrue(groups and state["scheduler"])
                self.assertEqual(len(groups), len({g["id"] for g in groups}))
                self.assertEqual(
                    con.execute(
                        "SELECT count(*) FROM audit_log WHERE action='task.create'"
                    ).fetchone()[0],
                    1,
                )

    def test_group_and_child_lookup_obey_permissions_and_demo_simulation(self):
        client = self.start("test", True)
        group = self.act(
            "task.create",
            {
                "name": "新主任务",
                "key": "txt2img",
                "held": True,
                "input": {"prompt": "内部参数"},
                "children": [{"name": "甲"}, {"name": "乙"}],
            },
        )
        path = "/api/tasks/" + group["id"]
        self.assertEqual(client.get(path).json["result"], group)
        self.assertEqual(client.get("/api/tasks/G-missing").status_code, 404)
        guest = self.app.test_client()
        self.assertEqual(guest.get(path).status_code, 401)
        api.demo_login(guest, self.app.config["DATABASE"], "林溪")
        self.assertEqual(guest.get(path).status_code, 403)
        limited = self.app.test_client()
        member = api.account("readtasks")
        self.act("member.create", member | {"permissions": ["tasks.read"]})
        self.post("auth/login", member, client=limited)
        self.assertEqual(limited.get(path).json["result"], group)
        for child in group["child_ids"]:
            url = "/api/tasks/" + child
            task = client.get(url).json["result"]
            self.assertEqual(task["parent_id"], group["id"])
            self.assertTrue(task["_virtual"] and task["simulated"])
            self.assertEqual(guest.get(url).status_code, 403)
            row = limited.get(url).json["result"]
            self.assertFalse({"input", "output", "template"} & row.keys())
            self.assertIsNone(row["server"])


class LauncherTest(unittest.TestCase):
    def test_cli_defaults_overrides_and_invalid_combinations(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        for args, mode, env, port in (
            ([], "live", "prod", 7310),
            (["--mode", "demo"], "demo", "test", 7311),
            (["--mode", "test"], "demo", "test", 7311),
            (["--mode", "test", "--env", "dev"], "demo", "dev", 7314),
            (["--env", "dev"], "live", "dev", 7312),
            (["--environment", "test", "--port", "9000"], "live", "test", 9000),
        ):
            with patch("sys.argv", ["run.py", *args]), patch("run.workspace") as make:
                run.main()
                make.assert_called_once_with(mode, env, port)
                make.return_value.run.assert_called_once_with(
                    host="127.0.0.1", port=port, debug=False, use_reloader=False
                )
        with (
            patch("sys.argv", ["run.py", "--mode", "test", "--all"]),
            patch("run.serve_all") as serve,
        ):
            run.main()
            serve.assert_called_once_with("demo")
        for flags in (["--env", "prod"], ["--port", "7312"], ["--import-dir", "."]):
            with (
                patch("sys.argv", ["run.py", "--all", *flags]),
                self.assertRaises(SystemExit),
            ):
                run.main()

    def test_busy_port_aborts_before_migrations_and_releases_other_ports(self):
        first = MagicMock()
        with (
            patch("run.socket.create_server", side_effect=[first, OSError("busy")]),
            patch("run.workspace") as make,
            self.assertRaisesRegex(SystemExit, "7313"),
        ):
            run.serve_all("live")
        first.__exit__.assert_called_once()
        make.assert_not_called()
