"""Check every page with both empty and populated workspaces."""

import codecs
import csv
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from app import access, dispatch, lab, ops, quality, seed


@unittest.skipUnless(shutil.which("node"), "Node.js is optional for markup tests")
class RenderTests(unittest.TestCase):
    def verify_markup(self, demo):
        now = 1789506420
        data = seed.demo(now) if demo else seed.empty()
        me = {
            "username": "ops_admin",
            "role": "admin",
            "id": 1,
            "active": 1,
            "email": "ops_admin@example.com",
        }
        quality.initialize(data, demo, now)
        data.setdefault("acks", {})
        me.update(permissions=access.ROLES["admin"], custom=False)
        data.update(
            policy=access.POLICY, me=me, users=[me], workers={}, now=now, demo=demo
        )
        data.update(dispatch.projected(data, me["permissions"], now))
        data["example"] = dict(lab.evaluate(), id="example", source="preview")
        # Rerun with the actual sparse server projections as well as the full
        # set. This covers designer/tester workspaces and single-scope grants.
        settings = (
            list(access.ROLES.items())
            + [("viewer", access.expand(key)) for key in sorted(access.SCOPES)]
            + [("viewer", [])]
        )
        data["sparse"] = [
            dict(
                access.snapshot(data, rights, now),
                me=dict(
                    me,
                    role=role,
                    permissions=rights,
                    custom=rights != access.ROLES[role],
                ),
                users=[me] if role == "admin" else [],
                workers={},
                now=now,
                demo=demo,
                policy=access.POLICY if role == "admin" else None,
            )
            for role, rights in settings
        ]
        runner = Path(__file__).with_name("render.cjs")
        result = subprocess.run(
            ["node", str(runner)],
            check=False,
            text=True,
            input=json.dumps(data),
            capture_output=True,
            timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_demo_views(self):
        self.verify_markup(True)

    def test_empty_views(self):
        self.verify_markup(False)

    def test_T012_AC1302_csv_file_round_trip(self):
        # T-012-06. The fixture never touches a workspace database or the Downloads folder.
        now = 1789506420
        runner = Path(__file__).with_name("export_csv.cjs")
        for title in ("封底", '封底,"海风"', '=封底,"海风"'):
            with self.subTest(title=title), tempfile.TemporaryDirectory() as root:
                data = seed.empty()
                common = {"key": "txt2img", "held": True}
                group = ops.apply(
                    data,
                    "task.create",
                    dict(
                        common,
                        name="海边画册",
                        children=[{"name": "封面"}, {"name": "插图"}],
                    ),
                    "ops_admin",
                    now,
                )
                child = ops.apply(
                    data,
                    "task.create",
                    dict(common, name=title, key="text.count", parent_id=group["id"]),
                    "ops_admin",
                    now,
                )
                self.assertEqual((group["id"], child["id"]), ("G-10001", "T-10003"))
                rights = access.ROLES["admin"]
                data.update(dispatch.projected(data, rights, now))
                data.update(now=now, me={"role": "admin", "permissions": rights})
                self.assertEqual(data["groups"][0]["counts"]["held"], 3)
                exported = subprocess.run(
                    ["node", str(runner)],
                    check=False,
                    input=json.dumps(data).encode(),
                    capture_output=True,
                    timeout=12,
                )
                self.assertEqual(exported.returncode, 0, exported.stderr.decode())
                path = Path(root) / "tasks.csv"
                path.write_bytes(exported.stdout)
                raw = path.read_bytes()
                self.assertTrue(raw.startswith(codecs.BOM_UTF8))
                self.assertEqual(raw.count(b"\r\n"), 1)
                if '"' in title:
                    self.assertIn('""海风""'.encode(), raw)
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    header, values = csv.reader(stream, strict=True)
                self.assertEqual(len(header), len(set(header)))
                self.assertEqual(len(header), len(values))
                row = dict(zip(header, values, strict=True))
                self.assertEqual(row["任务 ID"], "T-10003")
                self.assertEqual(row["任务 Key"], "text.count")
                self.assertEqual(
                    row["任务名称"], "'" + title if title.startswith("=") else title
                )
                self.assertEqual(row["主任务 ID"], "G-10001")
                self.assertEqual(row["主任务名称"], "海边画册")
                self.assertEqual(row["状态"], "已暂停")
